import asyncio
import os
from datetime import datetime
from pathlib import Path

import pytest

from amane.scheduler.strm_sync import StrmSyncError, StrmSyncService, parse_quiet_time


def test_parse_quiet_time() -> None:
    assert parse_quiet_time("30s") == 30
    assert parse_quiet_time("2m") == 120
    assert parse_quiet_time("1h") == 3600
    with pytest.raises(ValueError) as non_positive:
        parse_quiet_time("0s")
    assert isinstance(non_positive.value, StrmSyncError)
    assert non_positive.value.code == "quiet_time_non_positive"
    with pytest.raises(ValueError) as invalid:
        parse_quiet_time("30")
    assert isinstance(invalid.value, StrmSyncError)
    assert invalid.value.code == "quiet_time_invalid"


@pytest.mark.asyncio
async def test_manual_run_copies_only_top_level_strm_files(tmp_path: Path) -> None:
    source = tmp_path / "source"
    nested = source / "nested"
    target = tmp_path / "target"
    nested.mkdir(parents=True)
    target.mkdir()
    (source / "A.strm").write_text("A", encoding="utf-8")
    (nested / "B.strm").write_text("B", encoding="utf-8")
    (source / "ignore.txt").write_text("ignore", encoding="utf-8")

    service = StrmSyncService(tmp_path / "data")
    await service.start()
    try:
        task = await service.create_task(
            name="manual", source_paths=[str(source)], target_path=str(target), quiet_time="30s", mode="manual"
        )
        await service.run_now(task["id"])
        for _ in range(100):
            if (target / "A.strm").exists() and service._tasks[task["id"]]["status"] == "idle":
                break
            await asyncio.sleep(0.01)
        assert (target / "A.strm").read_text(encoding="utf-8") == "A"
        assert not (target / "B.strm").exists()
        assert not (target / "ignore.txt").exists()
        assert service._tasks[task["id"]]["last_file_timestamp"] is not None
    finally:
        await service.stop()


@pytest.mark.asyncio
async def test_watermark_advances_one_minute_and_uses_strict_timestamp_comparison(tmp_path: Path) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    first = source / "first.strm"
    first.write_text("first", encoding="utf-8")
    base = 1_800_000_000
    os.utime(first, (base + 5, base + 5))

    service = StrmSyncService(tmp_path / "data")
    await service.start()
    try:
        task = await service.create_task(
            name="timestamp watermark",
            source_paths=[str(source)],
            target_path=str(target),
            quiet_time="30s",
            mode="manual",
        )
        await service.run_now(task["id"])
        for _ in range(100):
            if service._tasks[task["id"]]["status"] == "idle" and (target / first.name).exists():
                break
            await asyncio.sleep(0.01)

        state = service._tasks[task["id"]]
        assert datetime.fromisoformat(state["last_file_timestamp"]).timestamp() == base + 60

        boundary = source / "boundary.strm"
        after_boundary = source / "after-boundary.strm"
        next_minute = source / "next-minute.strm"
        for path, timestamp in (
            (boundary, base + 60),
            (after_boundary, base + 61),
            (next_minute, base + 120),
        ):
            path.write_text(path.name, encoding="utf-8")
            os.utime(path, (timestamp, timestamp))

        await service.run_now(task["id"])
        for _ in range(100):
            if (
                service._tasks[task["id"]]["status"] == "idle"
                and (target / after_boundary.name).exists()
                and (target / next_minute.name).exists()
            ):
                break
            await asyncio.sleep(0.01)

        assert not (target / boundary.name).exists()
        assert (target / after_boundary.name).exists()
        assert (target / next_minute.name).exists()
        assert datetime.fromisoformat(state["last_file_timestamp"]).timestamp() == base + 180
    finally:
        await service.stop()


@pytest.mark.asyncio
async def test_failed_run_disables_automatic_mode_and_keeps_error(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / "A.strm").write_text("A", encoding="utf-8")
    service = StrmSyncService(tmp_path / "data")
    await service.start()
    try:
        task = await service.create_task(
            name="auto",
            source_paths=[str(source)],
            target_path=str(tmp_path / "missing-target"),
            quiet_time="30s",
            mode="auto",
        )
        await service.run_now(task["id"])
        for _ in range(100):
            if service._tasks[task["id"]]["status"] == "failed":
                break
            await asyncio.sleep(0.01)
        state = service._tasks[task["id"]]
        assert state["auto_enabled"] is False
        assert state["error"]
        assert state["error_code"] == "target_directory_unavailable"
        assert state["last_file_timestamp"] is None
    finally:
        await service.stop()


@pytest.mark.asyncio
async def test_files_are_grouped_by_full_minute_and_sorted_oldest_first(tmp_path: Path) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    same_minute_a = source / "A.strm"
    same_minute_b = source / "B.strm"
    next_minute = source / "C.strm"
    for path in (same_minute_a, same_minute_b, next_minute):
        path.write_text(path.name, encoding="utf-8")
    base = 1_800_000_000
    os.utime(same_minute_a, (base + 2, base + 2))
    os.utime(same_minute_b, (base + 55, base + 55))
    os.utime(next_minute, (base + 61, base + 61))

    service = StrmSyncService(tmp_path / "data")
    await service.start()
    try:
        task = await service.create_task(
            name="minute groups",
            source_paths=[str(source)],
            target_path=str(target),
            quiet_time="30s",
            mode="manual",
        )
        await service._enqueue_run(task["id"], [next_minute, same_minute_b, same_minute_a])
        assert len(service._queue) == 2
        assert service._queue[0]["minute"] < service._queue[1]["minute"]
        assert len(service._queue[0]["files"]) == 2
        assert len(service._queue[1]["files"]) == 1
    finally:
        await service.stop()


@pytest.mark.asyncio
async def test_failed_batch_skips_remaining_batches_but_keeps_other_tasks_running(tmp_path: Path) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    first = source / "A-first.strm"
    second = source / "A-second.strm"
    other = source / "B-other.strm"
    for path in (first, second, other):
        path.write_text(path.name, encoding="utf-8")
    base = 1_800_000_000
    os.utime(first, (base, base))
    os.utime(second, (base + 120, base + 120))
    os.utime(other, (base + 60, base + 60))

    service = StrmSyncService(tmp_path / "data")
    await service.start()
    calls: list[str] = []

    async def fake_copy(task: dict, files: list[str]) -> None:
        name = Path(files[0]).name
        calls.append(name)
        if name == first.name:
            raise RuntimeError("expected batch failure")

    service._copy_batch = fake_copy
    try:
        failed_task = await service.create_task(
            name="will fail",
            source_paths=[str(source)],
            target_path=str(target),
            quiet_time="30s",
            mode="manual",
        )
        other_task = await service.create_task(
            name="other task",
            source_paths=[str(source)],
            target_path=str(target),
            quiet_time="30s",
            mode="manual",
        )
        await service._enqueue_run(failed_task["id"], [first, second])
        await service._enqueue_run(other_task["id"], [other])
        for _ in range(100):
            if (
                service._tasks[failed_task["id"]]["status"] == "failed"
                and service._tasks[other_task["id"]]["status"] == "idle"
            ):
                break
            await asyncio.sleep(0.01)
        assert calls == [first.name, other.name]
        assert service._tasks[failed_task["id"]]["last_file_timestamp"] is None
        assert service._tasks[failed_task["id"]]["error"] == "expected batch failure"
        assert service._tasks[failed_task["id"]]["error_code"] == "unexpected_failure"
    finally:
        await service.stop()


@pytest.mark.asyncio
async def test_manual_run_is_allowed_with_a_persisted_error_and_clears_it_on_success(tmp_path: Path) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "A.strm").write_text("A", encoding="utf-8")

    service = StrmSyncService(tmp_path / "data")
    await service.start()
    try:
        task = await service.create_task(
            name="retry after error",
            source_paths=[str(source)],
            target_path=str(target),
            quiet_time="30s",
            mode="manual",
        )
        state = service._tasks[task["id"]]
        state["error"] = "previous failure"
        state["error_code"] = "unexpected_failure"
        state["status"] = "failed"

        await service.run_now(task["id"])
        for _ in range(100):
            if state["status"] == "idle":
                break
            await asyncio.sleep(0.01)

        assert (target / "A.strm").read_text(encoding="utf-8") == "A"
        assert state["error"] is None
        assert state["error_code"] is None
        assert state["last_file_timestamp"] is not None
    finally:
        await service.stop()


@pytest.mark.asyncio
async def test_auto_mode_can_be_reenabled_while_a_persisted_error_is_shown(tmp_path: Path) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()

    service = StrmSyncService(tmp_path / "data")
    await service.start()
    watch_calls: list[str] = []
    service._watch_task = lambda task: watch_calls.append(task["id"])
    try:
        task = await service.create_task(
            name="reenable after error",
            source_paths=[str(source)],
            target_path=str(target),
            quiet_time="30s",
            mode="auto",
        )
        state = service._tasks[task["id"]]
        state["auto_enabled"] = False
        state["error"] = "previous failure"
        state["error_code"] = "unexpected_failure"
        state["status"] = "failed"
        watch_calls.clear()

        result = await service.set_auto_enabled(task["id"], True)

        assert result["auto_enabled"] is True
        assert result["error"] == "previous failure"
        assert result["error_code"] == "unexpected_failure"
        assert watch_calls == [task["id"]]
    finally:
        await service.stop()


@pytest.mark.asyncio
async def test_empty_run_does_not_clear_a_persisted_error(tmp_path: Path) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    service = StrmSyncService(tmp_path / "data")
    await service.start()
    try:
        task = await service.create_task(
            name="empty", source_paths=[str(source)], target_path=str(target), quiet_time="30s", mode="manual"
        )
        service._tasks[task["id"]]["error"] = "previous failure"
        service._tasks[task["id"]]["error_code"] = "unexpected_failure"
        service._tasks[task["id"]]["status"] = "failed"
        await service._enqueue_run(task["id"], [])
        assert service._tasks[task["id"]]["error"] == "previous failure"
        assert service._tasks[task["id"]]["error_code"] == "unexpected_failure"
        assert service._tasks[task["id"]]["status"] == "failed"
    finally:
        await service.stop()
