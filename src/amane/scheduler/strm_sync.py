from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import uuid
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Any

import structlog
from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer
from watchdog.observers.polling import PollingObserver

if os.name == "nt":
    from .watcher_win import WindowsObserver

logger = structlog.get_logger()


class StrmSyncError(ValueError):
    """Stable, translatable error raised by the STRM sync service."""

    def __init__(self, code: str, **params: str):
        self.code = code
        self.params = params
        super().__init__(code)


_TIME_PATTERN = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([smh])\s*$", re.IGNORECASE)


def parse_quiet_time(value: str) -> float:
    match = _TIME_PATTERN.fullmatch(value)
    if match is None:
        raise StrmSyncError("quiet_time_invalid")
    amount = float(match.group(1))
    if amount <= 0:
        raise StrmSyncError("quiet_time_non_positive")
    return amount * {"s": 1, "m": 60, "h": 3600}[match.group(2).casefold()]


def _minute_key(path: Path) -> int:
    return int(path.stat().st_mtime // 60)


def _minute_iso(timestamp_minute: int) -> str:
    return (
        datetime.fromtimestamp(timestamp_minute * 60)
        .astimezone()
        .replace(second=0, microsecond=0)
        .isoformat(timespec="minutes")
    )


def _minute_label(path: Path) -> int:
    return _minute_key(path)


class _SyncHandler(FileSystemEventHandler):
    def __init__(self, service: StrmSyncService, task_id: str):
        super().__init__()
        self._service = service
        self._task_id = task_id

    def _notify(self, path: str | bytes, is_directory: bool) -> None:
        path = os.fsdecode(path)
        if is_directory or Path(path).suffix.casefold() != ".strm":
            return
        self._service.notify_file(self._task_id, path)

    def on_created(self, event: FileSystemEvent) -> None:
        self._notify(event.src_path, event.is_directory)

    def on_modified(self, event: FileSystemEvent) -> None:
        self._notify(event.src_path, event.is_directory)

    def on_moved(self, event: FileSystemEvent) -> None:
        self._notify(event.dest_path, event.is_directory)


class StrmSyncService:
    """独立 STRM 文件同步器：非递归监听、静默防抖、分钟分批、全局 FIFO 串行复制。"""

    def __init__(self, data_dir: Path, *, use_polling: bool = False):
        self._store_path = data_dir / "strm_sync_tasks.json"
        self._use_polling = use_polling
        self._tasks: dict[str, dict[str, Any]] = {}
        self._observer: Any | None = None
        self._watches: dict[str, list[Any]] = {}
        self._debounce: dict[str, asyncio.Task[None]] = {}
        self._pending: dict[str, set[str]] = {}
        self._queue: deque[dict[str, Any]] = deque()
        self._queue_event = asyncio.Event()
        self._worker: asyncio.Task[None] | None = None
        self._lock = asyncio.Lock()
        self._closing = False
        self._loop: asyncio.AbstractEventLoop | None = None

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._store_path.parent.mkdir(parents=True, exist_ok=True)
        if self._store_path.exists():
            try:
                raw = json.loads(self._store_path.read_text(encoding="utf-8"))
                for item in raw if isinstance(raw, list) else []:
                    if not isinstance(item, dict) or not isinstance(item.get("id"), str):
                        continue
                    item["status"] = "idle"
                    if item.get("error") and not item.get("error_code"):
                        item["error_code"] = "legacy_failure"
                        item["error_params"] = {}
                    self._tasks[item["id"]] = item
            except OSError, json.JSONDecodeError:
                logger.exception("failed to load STRM sync task store", path=str(self._store_path))
        self._worker = asyncio.create_task(self._worker_loop())
        for task in self._tasks.values():
            if self._is_auto_active(task):
                self._watch_task(task)

    async def stop(self) -> None:
        self._closing = True
        for task in self._debounce.values():
            task.cancel()
        if self._debounce:
            await asyncio.gather(*self._debounce.values(), return_exceptions=True)
        self._debounce.clear()
        observer, self._observer = self._observer, None
        if observer is not None:
            observer.stop()
            await asyncio.to_thread(observer.join)
        self._queue_event.set()
        if self._worker is not None:
            await self._worker
            self._worker = None
        self._loop = None

    def list_tasks(self) -> list[dict[str, Any]]:
        return [self._public_task(task) for task in self._tasks.values()]

    async def create_task(
        self,
        *,
        name: str,
        source_paths: list[str],
        target_path: str,
        quiet_time: str,
        mode: str,
    ) -> dict[str, Any]:
        parse_quiet_time(quiet_time)
        task_id = uuid.uuid4().hex
        task = {
            "id": task_id,
            "name": name.strip(),
            "source_paths": list(source_paths),
            "target_path": target_path,
            "quiet_time": quiet_time.strip(),
            "mode": mode,
            "auto_enabled": mode == "auto",
            "last_file_timestamp": None,
            "error": None,
            "error_code": None,
            "error_params": {},
            "status": "idle",
        }
        async with self._lock:
            self._tasks[task_id] = task
            self._persist()
            if self._is_auto_active(task):
                self._watch_task(task)
        return self._public_task(task)

    async def update_task(
        self,
        task_id: str,
        *,
        name: str,
        source_paths: list[str],
        target_path: str,
        quiet_time: str,
        mode: str,
    ) -> dict[str, Any]:
        parse_quiet_time(quiet_time)
        async with self._lock:
            task = self._tasks.get(task_id)
            if task is None:
                raise KeyError(task_id)
            self._cancel_pending(task_id)
            task.update(
                name=name.strip(),
                source_paths=list(source_paths),
                target_path=target_path,
                quiet_time=quiet_time.strip(),
                mode=mode,
                auto_enabled=bool(task["auto_enabled"]) and mode == "auto",
            )
            self._unwatch_task(task_id)
            if self._is_auto_active(task):
                self._watch_task(task)
            self._persist()
            return self._public_task(task)

    async def delete_task(self, task_id: str) -> None:
        async with self._lock:
            if task_id not in self._tasks:
                raise KeyError(task_id)
            self._unwatch_task(task_id)
            self._cancel_pending(task_id)
            self._queue = deque(job for job in self._queue if job["task_id"] != task_id)
            del self._tasks[task_id]
            self._persist()

    async def set_auto_enabled(self, task_id: str, enabled: bool) -> dict[str, Any]:
        async with self._lock:
            task = self._tasks.get(task_id)
            if task is None:
                raise KeyError(task_id)
            task["auto_enabled"] = bool(enabled) and task["mode"] == "auto"
            if not task["auto_enabled"]:
                self._cancel_pending(task_id)
            self._unwatch_task(task_id)
            if self._is_auto_active(task):
                self._watch_task(task)
            self._persist()
            return self._public_task(task)

    async def run_now(self, task_id: str) -> None:
        task = self._tasks.get(task_id)
        if task is None:
            raise KeyError(task_id)
        files: list[Path] = []
        last = task.get("last_file_timestamp")
        last_timestamp: float | None = None
        if last:
            try:
                last_timestamp = datetime.fromisoformat(last).timestamp()
            except ValueError:
                last_timestamp = None
        for root in task["source_paths"]:
            directory = Path(root)
            try:
                files.extend(
                    path
                    for path in directory.iterdir()
                    if path.is_file()
                    and path.suffix.casefold() == ".strm"
                    and (last_timestamp is None or path.stat().st_mtime > last_timestamp)
                )
            except OSError as exc:
                raise StrmSyncError("source_read_failed", path=root) from exc

        await self._enqueue_run(task_id, files)

    def notify_file(self, task_id: str, path: str) -> None:
        loop = self._loop
        if loop is not None and not loop.is_closed():
            loop.call_soon_threadsafe(self._notify_file_on_loop, task_id, path)

    def _notify_file_on_loop(self, task_id: str, path: str) -> None:
        task = self._tasks.get(task_id)
        if self._closing or task is None or not self._is_auto_active(task):
            return
        self._pending.setdefault(task_id, set()).add(path)
        previous = self._debounce.pop(task_id, None)
        if previous is not None:
            previous.cancel()
        self._debounce[task_id] = asyncio.create_task(self._debounce_task(task_id))

    async def _debounce_task(self, task_id: str) -> None:
        try:
            task = self._tasks.get(task_id)
            if task is None:
                return
            await asyncio.sleep(parse_quiet_time(task["quiet_time"]))
            if not self._is_auto_active(task):
                return
            paths = self._pending.pop(task_id, set())
            last = task.get("last_file_timestamp")
            try:
                last_timestamp = datetime.fromisoformat(last).timestamp() if last else None
            except ValueError:
                last_timestamp = None
            files: list[Path] = []
            for raw_path in paths:
                path = Path(raw_path)
                try:
                    if path.is_file() and (last_timestamp is None or path.stat().st_mtime > last_timestamp):
                        files.append(path)
                except OSError:
                    continue
            await self._enqueue_run(task_id, files)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("STRM sync debounce failed", task_id=task_id)
        finally:
            if self._debounce.get(task_id) is asyncio.current_task():
                self._debounce.pop(task_id, None)

    async def _enqueue_run(self, task_id: str, files: list[Path]) -> None:
        task = self._tasks.get(task_id)
        if task is None:
            return
        groups: dict[int, list[Path]] = {}
        for path in files:
            try:
                minute = _minute_label(path)
            except OSError:
                continue
            groups.setdefault(minute, []).append(path)
        run_id = uuid.uuid4().hex
        batches = [
            {"task_id": task_id, "run_id": run_id, "minute": minute, "files": sorted(map(str, group))}
            for minute, group in sorted(groups.items())
        ]
        if not batches:
            # 空扫描不算成功同步, 不清除历史错误, 也不改变最后文件时间。
            if task["status"] in {"queued", "running"}:
                return
            task["status"] = "failed" if task["error"] else "idle"
            self._persist()
            return
        self._queue.extend(batches)
        task["status"] = "queued"
        self._persist()
        self._queue_event.set()

    async def _worker_loop(self) -> None:
        while True:
            if not self._queue:
                if self._closing:
                    return
                self._queue_event.clear()
                await self._queue_event.wait()
                continue
            job = self._queue.popleft()
            task = self._tasks.get(job["task_id"])
            if task is None:
                continue
            task["status"] = "running"
            self._persist()
            try:
                await self._copy_batch(task, job["files"])
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                # 当前任务的后续批次全部取消；其它任务的队列顺序不变。
                self._queue = deque(queued for queued in self._queue if queued["task_id"] != job["task_id"])
                self._cancel_pending(job["task_id"])
                if isinstance(exc, StrmSyncError):
                    task["error_code"] = exc.code
                    task["error_params"] = exc.params
                else:
                    task["error_code"] = "unexpected_failure"
                    task["error_params"] = {}
                task["error"] = str(exc) or type(exc).__name__
                task["auto_enabled"] = False
                task["status"] = "failed"
                self._unwatch_task(job["task_id"])
                self._persist()
                logger.exception("STRM sync batch failed", task_id=job["task_id"], minute=job["minute"])
                continue

            remaining = any(
                queued["task_id"] == job["task_id"] and queued["run_id"] == job["run_id"] for queued in self._queue
            )
            if not remaining:
                task["last_file_timestamp"] = _minute_iso(job["minute"] + 1)
                task["error"] = None
                task["error_code"] = None
                task["error_params"] = {}
                task["status"] = (
                    "queued" if any(queued["task_id"] == job["task_id"] for queued in self._queue) else "idle"
                )
            self._persist()

    async def _copy_batch(self, task: dict[str, Any], files: list[str]) -> None:
        target = Path(task["target_path"])
        if not target.is_dir():
            raise StrmSyncError("target_directory_unavailable", path=str(target))
        destinations: dict[str, str] = {}
        sources: list[tuple[Path, Path]] = []
        for raw in files:
            source = Path(raw)
            if not source.is_file():
                raise StrmSyncError("source_file_missing", path=str(source))
            destination = target / source.name
            key = os.path.normcase(str(destination))
            previous = destinations.get(key)
            if previous is not None and previous != str(source):
                raise StrmSyncError("duplicate_destination", name=Path(previous).name)
            destinations[key] = str(source)
            sources.append((source, destination))

        semaphore = asyncio.Semaphore(16)

        async def copy_one(source: Path, destination: Path) -> None:
            async with semaphore:
                try:
                    await asyncio.to_thread(shutil.copy2, source, destination)
                except OSError as exc:
                    raise StrmSyncError("file_copy_failed", path=str(source)) from exc

        results = await asyncio.gather(
            *(copy_one(source, destination) for source, destination in sources), return_exceptions=True
        )
        failure = next((result for result in results if isinstance(result, BaseException)), None)
        if failure is not None:
            if isinstance(failure, StrmSyncError):
                raise failure
            raise StrmSyncError("unexpected_failure") from failure

    def _cancel_pending(self, task_id: str) -> None:
        debounce = self._debounce.pop(task_id, None)
        if debounce is not None:
            debounce.cancel()
        self._pending.pop(task_id, None)

    def _is_auto_active(self, task: dict[str, Any]) -> bool:
        return task.get("mode") == "auto" and bool(task.get("auto_enabled"))

    def _ensure_observer(self) -> Any:
        if self._observer is None:
            if self._use_polling:
                self._observer = PollingObserver()
            elif os.name == "nt":
                self._observer = WindowsObserver()
            else:
                self._observer = Observer()
            self._observer.start()
        return self._observer

    def _watch_task(self, task: dict[str, Any]) -> None:
        watches: list[Any] = []
        observer = None
        try:
            observer = self._ensure_observer()
            handler = _SyncHandler(self, task["id"])
            for root in task["source_paths"]:
                path = Path(root)
                if not path.is_dir():
                    raise StrmSyncError("source_directory_unavailable", path=root)
                watches.append(observer.schedule(handler, str(path), recursive=False))
            self._watches[task["id"]] = watches
        except Exception as exc:
            if observer is not None:
                for watch in watches:
                    try:
                        observer.unschedule(watch)
                    except Exception:
                        logger.debug("failed to roll back STRM sync watch", task_id=task["id"], exc_info=True)
            logger.exception("failed to watch STRM sync task", task_id=task["id"])
            if isinstance(exc, StrmSyncError):
                task["error_code"] = exc.code
                task["error_params"] = exc.params
            else:
                task["error_code"] = "watch_start_failed"
                task["error_params"] = {}
            task["error"] = str(exc) or type(exc).__name__
            task["auto_enabled"] = False
            task["status"] = "failed"
            self._persist()

    def _unwatch_task(self, task_id: str) -> None:
        if self._observer is None:
            return
        for watch in self._watches.pop(task_id, []):
            try:
                self._observer.unschedule(watch)
            except Exception:
                logger.debug("failed to remove STRM sync watch", task_id=task_id, exc_info=True)

    def _public_task(self, task: dict[str, Any]) -> dict[str, Any]:
        return {key: value for key, value in task.items() if key != "_internal"}

    def _persist(self) -> None:
        payload = [self._public_task(task) for task in self._tasks.values()]
        temporary = self._store_path.with_suffix(".tmp")
        temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(self._store_path)
