import asyncio
from pathlib import Path

import pytest

from amane.scheduler.strm_sync import StrmSyncService, parse_quiet_time


def test_parse_quiet_time() -> None:
    assert parse_quiet_time("30s") == 30
    assert parse_quiet_time("2m") == 120
    assert parse_quiet_time("1h") == 3600
    with pytest.raises(ValueError):
        parse_quiet_time("0s")
    with pytest.raises(ValueError):
        parse_quiet_time("30")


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
        assert state["last_file_timestamp"] is None
    finally:
        await service.stop()
