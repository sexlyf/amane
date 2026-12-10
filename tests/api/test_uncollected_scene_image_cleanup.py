import hashlib

import pytest

from amane.db.models import FacetKind, Metadata, Resource
from amane.handlers import CleanupHandler, CleanupPayload
from amane.media.resource_store import RESOURCE_URL_PREFIX

PNG_DATA = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\x0f"
    b"\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
)


async def _seed_resource(store, url: str):
    path = store._compute_path(url)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(PNG_DATA)
    record = Resource(
        url=url,
        file_path=store._relative_path(path),
        content_hash=hashlib.sha256(PNG_DATA).hexdigest(),
        size=len(PNG_DATA),
        mime_type="image/png",
    )
    async with store._session() as session:
        session.add(record)
        await session.commit()
    return path


async def _add_uncollected(repo, uuid: str, image_url: str) -> None:
    await repo.add_uncollected_scene(
        theporndb_uuid=uuid,
        title="Scene",
        date="2026-12-01",
        studio="Studio",
        performers=[],
        image_url=image_url,
    )


@pytest.mark.asyncio(loop_scope="function")
async def test_uncollected_cover_cache_lives_until_last_record_is_deleted(client, app, repo):
    url = "https://cdn.example/uncollected-cover.jpg"
    store = app.state.runtime.resource_store
    path = await _seed_resource(store, url)
    await _add_uncollected(repo, "scene-one", url)
    await _add_uncollected(repo, "scene-two", url)

    cleanup = await CleanupHandler(repo, store).handle(
        CleanupPayload(remove_missing_files=False, remove_unreferenced_resources=True)
    )
    assert cleanup.success
    assert await store.get_by_url(url) is not None
    assert path.exists()

    first = await client.delete("uncollected-scenes/scene-one")
    assert first.status_code == 200
    assert first.json() == {"deleted": True}
    assert await store.get_by_url(url) is not None
    assert path.exists()

    second = await client.delete("uncollected-scenes/scene-two")
    assert second.status_code == 200
    assert second.json() == {"deleted": True}
    assert await store.get_by_url(url) is None
    assert not path.exists()


@pytest.mark.asyncio(loop_scope="function")
async def test_refresh_removes_collected_uncollected_record_and_releases_its_cover(client, app, repo):
    uuid = "scene-collected"
    url = "https://cdn.example/collected-cover.jpg"
    store = app.state.runtime.resource_store
    path = await _seed_resource(store, url)
    await _add_uncollected(repo, uuid, url)

    async with repo._session() as session:
        session.add(Metadata(number="SCENE-COLLECTED", theporndb_uuid=uuid))
        await session.commit()

    response = await client.post("uncollected-scenes/refresh")

    assert response.status_code == 200
    assert response.json() == {"deleted": 1}
    assert await store.get_by_url(url) is None
    assert not path.exists()


@pytest.mark.asyncio(loop_scope="function")
async def test_uncollected_delete_keeps_cover_shared_with_metadata(client, app, repo):
    uuid = "scene-shared"
    url = "https://cdn.example/shared-cover.jpg"
    store = app.state.runtime.resource_store
    path = await _seed_resource(store, url)
    await _add_uncollected(repo, uuid, url)

    async with repo._session() as session:
        session.add(
            Metadata(
                number="SCENE-SHARED",
                theporndb_uuid=uuid,
                cover_urls=[f"{RESOURCE_URL_PREFIX}/{store.url_hash(url)}"],
                original_cover_urls=[url],
            )
        )
        await session.commit()

    response = await client.delete(f"uncollected-scenes/{uuid}")

    assert response.status_code == 200
    assert response.json() == {"deleted": True}
    assert await store.get_by_url(url) is not None
    assert path.exists()


@pytest.mark.asyncio(loop_scope="function")
async def test_repository_prunes_scene_when_formal_metadata_is_added(repo):
    uuid = "scene-auto-pruned"
    url = "https://cdn.example/auto-pruned-cover.jpg"
    await _add_uncollected(repo, uuid, url)

    async with repo._session() as session:
        session.add(Metadata(number="SCENE-AUTO-PRUNED", theporndb_uuid=uuid))
        await session.commit()

    removed_image_url = await repo.prune_collected_uncollected_scene(uuid)

    assert removed_image_url == url
    assert await repo.list_uncollected_scene_image_urls() == []


@pytest.mark.asyncio(loop_scope="function")
async def test_deleting_uncollected_scene_never_deletes_linked_local_actor(client, repo):
    """演员详情跳转只使用动态 actor_id; 删除未收录档案不得级联删除本地演员."""
    actor_name = "Shared Performer"
    await repo.upsert_metadata(number="ACTOR-OWNER-1", actors=[actor_name])
    actors, _ = await repo.list_facets(FacetKind.ACTOR)
    actor_id = next(actor.id for actor in actors if actor.name == actor_name)
    assert actor_id is not None

    actor = await repo.get_actor(actor_id)
    assert actor is not None
    actor.overview = "本地演员档案必须保留"
    actor.image_urls = ["https://img.example/actor-avatar.jpg"]
    await repo.save_actor(actor)

    uuid = "scene-with-linked-actor"
    await repo.add_uncollected_scene(
        theporndb_uuid=uuid,
        title="Scene",
        date="2026-12-01",
        studio="Studio",
        performers=[{"name": actor_name, "official_gender": None}],
        image_url=None,
    )

    listing = await client.get("uncollected-scenes")
    assert listing.status_code == 200
    performer = listing.json()["items"][0]["performers"][0]
    assert performer["name"] == actor_name
    assert performer["actor_id"] == actor_id

    deleted = await client.delete(f"uncollected-scenes/{uuid}")
    assert deleted.status_code == 200
    assert deleted.json() == {"deleted": True}

    retained_actor = await repo.get_actor(actor_id)
    assert retained_actor is not None
    assert retained_actor.name == actor_name
    assert retained_actor.overview == "本地演员档案必须保留"
    assert retained_actor.image_urls == ["https://img.example/actor-avatar.jpg"]
    metadata, _ = await repo.list_metadata(offset=0, limit=100)
    assert any(actor_name in (item.actors or []) for item in metadata)


@pytest.mark.asyncio(loop_scope="function")
async def test_rebuilding_uncollected_scene_replaces_stale_cover_url(client, app, repo, monkeypatch):
    from amane.api.routes import theporndb_scenes

    uuid = "scene-cover-refresh"
    old_url = "https://cdn-image.gtflixtv.com/old-cover.jpg"
    new_url = "https://images.theporndb.net/original-cover.jpg"
    store = app.state.runtime.resource_store
    old_path = await _seed_resource(store, old_url)
    await _add_uncollected(repo, uuid, old_url)

    async def search(*_args, **_kwargs):
        return (
            {
                "items": [
                    {
                        "id": uuid,
                        "title": "Scene",
                        "date": "2026-12-01",
                        "studio": "Studio",
                        "performers": [],
                        "tags": [],
                        "image": new_url,
                    }
                ]
            },
            None,
        )

    monkeypatch.setattr(theporndb_scenes, "_search_uncollected_scenes", search)

    response = await client.post("theporndb-scenes/build-uncollected", json={"studio": "Studio", "build_mode": "full"})

    assert response.status_code == 200
    assert response.json() == {
        "matched": 1,
        "added": 0,
        "updated": 1,
        "already_in_list": 1,
        "already_collected": 0,
        "unavailable": 0,
        "build_mode": "full",
    }
    image_urls = await repo.list_uncollected_scene_image_urls()
    assert image_urls == [new_url]
    assert await store.get_by_url(old_url) is None
    assert not old_path.exists()
