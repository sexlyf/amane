import hashlib
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from amane.api.routes import theporndb_scenes
from amane.net.egress import EgressPolicy

PNG_DATA = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\x0f"
    b"\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
)


@pytest.mark.asyncio(loop_scope="function")
async def test_manual_scene_search_downloads_images_to_local_cache_and_replaces_previous(client, app, monkeypatch):
    scene = {
        "id": "scene-uuid-1",
        "title": "Example scene",
        "date": "2026-12-01",
        "duration": 3600,
        "studio": "Example Studio",
        "performers": [],
        "tags": [],
        "image": "https://cdn-image.gtflixtv.com/old/image.jpg",
    }
    search = AsyncMock(return_value={"items": [scene.copy()]})
    monkeypatch.setattr(theporndb_scenes, "_search_manual_scenes", search)

    async def download(url: str, dest: Path, *, source: str, egress: EgressPolicy, max_bytes: int) -> bool:
        assert url == scene["image"]
        assert source == "theporndb"
        assert max_bytes > 0
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(PNG_DATA)
        return True

    monkeypatch.setattr(app.state.runtime.web_client, "download", download)

    first = await client.post("theporndb-scenes/search", json={"query": "Example"})
    assert first.status_code == 200
    first_item = first.json()["items"][0]
    image_key = hashlib.sha256(scene["id"].encode("utf-8")).hexdigest()
    assert first_item["image"] == f"/api/resources/theporndb-search/{image_key}"
    assert "gtflixtv.com" not in first_item["image"]

    image_response = await client.get(f"resources/theporndb-search/{image_key}")
    assert image_response.status_code == 200
    assert image_response.content == PNG_DATA

    search.return_value = {"items": []}
    second = await client.post("theporndb-scenes/search", json={"query": "No results"})
    assert second.status_code == 200
    assert second.json()["items"] == []
    expired = await client.get(f"resources/theporndb-search/{image_key}")
    assert expired.status_code == 404


@pytest.mark.asyncio(loop_scope="function")
async def test_manual_scene_search_clears_cache_even_when_search_fails(client, app, monkeypatch):
    scene_id = "scene-uuid-2"
    image_key = hashlib.sha256(scene_id.encode("utf-8")).hexdigest()
    await app.state.runtime.theporndb_search_images.begin_search()
    image_path = app.state.runtime.theporndb_search_images._active_dir / f"{image_key}.png"
    image_path.write_bytes(PNG_DATA)

    search = AsyncMock(side_effect=HTTPException(status_code=502, detail="search failed"))
    monkeypatch.setattr(theporndb_scenes, "_search_manual_scenes", search)

    response = await client.post("theporndb-scenes/search", json={"query": "Failed search"})

    assert response.status_code == 502
    assert app.state.runtime.theporndb_search_images.get(image_key) is None
