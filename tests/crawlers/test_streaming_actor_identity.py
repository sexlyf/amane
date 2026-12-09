from __future__ import annotations

import pytest

from amane.crawlers.models import MediaMetadata
from amane.crawlers.streaming import actor_identities_from_json


@pytest.mark.parametrize(
    ("actor", "actor_ids", "expected"),
    [
        ("椎名ゆい", [6526], [{"name": "椎名ゆい", "id": "6526"}]),
        (
            "碧しの,佐々木ゆき,橋本りん,夏目なな",
            [1868, 4503, 4569, 4670],
            [
                {"name": "碧しの", "id": "1868"},
                {"name": "佐々木ゆき", "id": "4503"},
                {"name": "橋本りん", "id": "4569"},
                {"name": "夏目なな", "id": "4670"},
            ],
        ),
        (
            "碧しの, 佐々木ゆき",
            ["1868", "4503"],
            [
                {"name": "碧しの", "id": "1868"},
                {"name": "佐々木ゆき", "id": "4503"},
            ],
        ),
    ],
)
def test_actor_identities_pair_actor_names_with_ids_in_order(actor, actor_ids, expected):
    assert actor_identities_from_json(actor, actor_ids) == expected


@pytest.mark.parametrize(
    ("actor", "actor_ids"),
    [
        ("碧しの,佐々木ゆき", [1868]),
        ("碧しの", [1868, 4503]),
        ("碧しの,,佐々木ゆき", [1868, 4503, 4569]),
        ("碧しの,佐々木ゆき", [1868, "invalid"]),
        ("碧しの", "1868"),
        (["碧しの"], [1868]),
    ],
)
def test_actor_identities_reject_incomplete_or_malformed_pairs(actor, actor_ids):
    assert actor_identities_from_json(actor, actor_ids) == []


def test_actor_ids_are_not_part_of_media_metadata_or_raw_snapshots() -> None:
    metadata = MediaMetadata.model_validate(
        {
            "number": "TEST-001",
            "actor_identities": [{"name": "Actress", "id": "123"}],
        }
    )

    assert "actor_identities" not in metadata.model_dump()


@pytest.mark.asyncio
async def test_factory_injects_shared_streaming_and_isolated_caribbeancom_actor_stores(tmp_path):
    from amane.crawlers.factory import CrawlerFactory

    class FakeHttpClient:
        def for_source(self, name, config=None):
            return object()

    factory = CrawlerFactory(FakeHttpClient(), data_dir=tmp_path)  # type: ignore[arg-type]
    tenmusume = await factory.get("10musume")
    pondo = await factory.get("1pondo")
    pacopacomama = await factory.get("pacopacomama")
    caribbeancom = await factory.get("caribbeancom")
    heyzo = await factory.get("heyzo")
    dmm = await factory.get("dmm")

    assert tenmusume is not None
    assert pondo is not None
    assert pacopacomama is not None
    assert caribbeancom is not None
    assert heyzo is not None
    assert dmm is not None
    shared = getattr(tenmusume, "_actor_identity_mappings", None)
    assert shared is not None
    assert (
        shared
        is getattr(pondo, "_actor_identity_mappings", None)
        is getattr(pacopacomama, "_actor_identity_mappings", None)
    )
    assert shared.file.name == "streaming_uncollected_mappings.json"
    isolated = getattr(caribbeancom, "_actor_identity_mappings", None)
    assert isolated is not None
    assert isolated is not shared
    assert isolated.file.name == "caribbeancom_actor_mappings.json"
    heyzo_store = getattr(heyzo, "_actor_identity_mappings", None)
    assert heyzo_store is not None
    assert heyzo_store is not isolated
    assert heyzo_store is not shared
    assert heyzo_store.file.name == "heyzo_uncollected_mappings.json"
    dmm_store = getattr(dmm, "_uncollected_mappings", None)
    assert dmm_store is not None
    assert dmm_store.file.name == "dmm_uncollected_mappings.json"
    assert dmm_store.file not in {shared.file, isolated.file, heyzo_store.file}
