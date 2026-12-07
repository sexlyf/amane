from __future__ import annotations

from pathlib import Path

import pytest
from httpx2 import AsyncClient

from amane.db.repository import Repository

_SHARED_SCENES = [
    {
        "source": "10musume",
        "number": "123456_01",
        "delivery_date": "2026-12-01",
        "performers": ["演员甲"],
        "poster_url": "https://images.example/10musume.webp",
    },
    {
        "source": "1pondo",
        "number": "123456_001",
        "delivery_date": "2026-12-02",
        "performers": ["演员甲"],
        "poster_url": "https://images.example/1pondo.webp",
    },
    {
        "source": "pacopacomama",
        "number": "654321_001",
        "delivery_date": "2026-12-03",
        "performers": ["演员甲"],
        "poster_url": "https://images.example/pacopacomama.webp",
    },
]


async def _seed_shared_scenes(
    repo: Repository,
    data_dir: Path,
    *,
    suffix: str,
) -> dict[tuple[str, str], tuple[str, Path]]:
    existing: dict[tuple[str, str], tuple[str, Path]] = {}
    rows = []
    for scene in _SHARED_SCENES:
        filename = f"existing-{scene['source']}{suffix}"
        relative_path = (
            Path("uncollected-scenes")
            / "streaming"
            / scene["source"]
            / "posters"
            / filename
        )
        path = data_dir / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(f"old poster: {scene['source']}".encode())
        existing[(scene["source"], scene["number"])] = (relative_path.as_posix(), path)
        rows.append({**scene, "poster_path": relative_path.as_posix()})

    added = await repo.add_uncollected_streaming_scenes(rows)
    assert added == (3, 0, 0, 0, [])
    return existing


def _install_shared_search(monkeypatch) -> list[str]:
    from amane.api.routes import uncollected_streaming

    searched: list[str] = []

    async def fake_search(_runtime, source: str, performer: str, tag: str):
        assert performer == "演员甲"
        assert tag == ""
        searched.append(source)
        return [
            {**scene, "source": source}
            for scene in _SHARED_SCENES
            if scene["source"] == source
        ]

    monkeypatch.setattr(uncollected_streaming, "_search_streaming_source", fake_search)
    return searched


@pytest.mark.asyncio(loop_scope="function")
async def test_shared_streaming_incremental_build_preserves_existing_posters(
    client: AsyncClient,
    app,
    repo: Repository,
    monkeypatch,
) -> None:
    data_dir = app.state.runtime.config.cold.data_dir
    existing = await _seed_shared_scenes(repo, data_dir, suffix=".jpg")
    searched = _install_shared_search(monkeypatch)

    async def unexpected_download(*_args, **_kwargs):
        pytest.fail("三站共用增量建档不应重新下载已有海报")

    monkeypatch.setattr(app.state.runtime.web_client, "download", unexpected_download)

    response = await client.post(
        "uncollected-streaming/build",
        json={
            "performer": "演员甲",
            "source": "10mu+1pon+paco",
            "build_mode": "incremental",
        },
    )

    assert response.status_code == 200
    assert response.json() == {
        "matched": 3,
        "added": 0,
        "updated": 0,
        "already_in_list": 3,
        "already_collected": 0,
    }
    assert set(searched) == {"10musume", "1pondo", "pacopacomama"}

    items, total = await repo.list_uncollected_streaming_scenes(
        offset=0,
        limit=30,
    )
    assert total == 3
    saved = {(item.source, item.number): item for item in items}
    assert set(saved) == set(existing)
    for key, (relative_path, path) in existing.items():
        assert saved[key].poster_path == relative_path
        assert path.is_file()
        assert path.read_bytes() == f"old poster: {key[0]}".encode()


@pytest.mark.asyncio(loop_scope="function")
async def test_shared_streaming_full_build_replaces_posters_and_cleans_old_files(
    client: AsyncClient,
    app,
    repo: Repository,
    monkeypatch,
) -> None:
    data_dir = app.state.runtime.config.cold.data_dir
    existing = await _seed_shared_scenes(repo, data_dir, suffix=".jpg")
    searched = _install_shared_search(monkeypatch)
    downloaded_urls: list[str] = []
    webp_bytes = b"RIFF0000WEBPnew poster"

    async def fake_download(url: str, destination: Path, **_kwargs) -> bool:
        downloaded_urls.append(url)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(webp_bytes)
        return True

    monkeypatch.setattr(app.state.runtime.web_client, "download", fake_download)

    response = await client.post(
        "uncollected-streaming/build",
        json={
            "performer": "演员甲",
            "source": "10mu+1pon+paco",
            "build_mode": "full",
        },
    )

    assert response.status_code == 200
    assert response.json() == {
        "matched": 3,
        "added": 0,
        "updated": 3,
        "already_in_list": 0,
        "already_collected": 0,
    }
    assert set(searched) == {"10musume", "1pondo", "pacopacomama"}
    assert set(downloaded_urls) == {
        scene["poster_url"] for scene in _SHARED_SCENES
    }

    items, total = await repo.list_uncollected_streaming_scenes(
        offset=0,
        limit=30,
    )
    assert total == 3
    saved = {(item.source, item.number): item for item in items}
    assert set(saved) == set(existing)
    for key, (_old_relative_path, old_path) in existing.items():
        new_relative_path = saved[key].poster_path
        assert new_relative_path is not None
        assert new_relative_path.endswith(".webp")
        new_path = data_dir / new_relative_path
        assert new_path.is_file()
        assert new_path.read_bytes() == webp_bytes
        assert not old_path.exists()
        assert new_relative_path != _old_relative_path
