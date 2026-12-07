from __future__ import annotations

import json

from amane.mappings.dmm_identity_store import IdentityMappingStore
from amane.mappings.streaming_identity_store import StreamingIdentityMappingStore


def test_streaming_sources_share_one_actor_and_tag_namespace(tmp_path):
    tenmusume = StreamingIdentityMappingStore(tmp_path, "10musume")
    pondo = StreamingIdentityMappingStore(tmp_path, "1pondo")
    pacopacomama = StreamingIdentityMappingStore(tmp_path, "pacopacomama")

    tenmusume.remember_actors([{"name": "Actor A", "id": "8130"}])
    pondo.remember_tags(["熟女"], "50")

    assert pondo.get_actor_ids("Actor A") == ["8130"]
    assert pacopacomama.get_actor_ids("Actor A") == ["8130"]
    assert tenmusume.get_tag_ids("熟女") == ["50"]
    assert pondo.file == pacopacomama.file == tenmusume.file


def test_streaming_actor_mapping_updates_are_incremental_and_idempotent(tmp_path):
    store = StreamingIdentityMappingStore(tmp_path)

    store.remember_actors([{"name": "Actor A", "id": "8130"}])
    store.remember_actors([{"name": "Actor A", "id": "8130"}])

    assert store.get_actor_ids("Actor A") == ["8130"]
    assert store.list_conflicts("actors") == []


def test_streaming_actor_id_used_by_another_name_is_quarantined(tmp_path):
    store = StreamingIdentityMappingStore(tmp_path)
    store.remember_actors([{"name": "Actor A", "id": "8130"}])

    store.remember_actors([{"name": "Actor B", "id": "8130"}])

    assert store.get_actor_ids("Actor A") == []
    assert store.get_actor_ids("Actor B") == []
    conflicts = store.list_conflicts("actors")
    assert len(conflicts) == 1
    assert conflicts[0]["reason"] == "id"
    assert conflicts[0]["old"] == {"name": "Actor A", "id": "8130"}
    assert conflicts[0]["new"] == {"name": "Actor B", "id": "8130"}


def test_streaming_actor_id_conflict_is_not_overwritten(tmp_path):
    store = StreamingIdentityMappingStore(tmp_path)

    store.remember_actors([{"name": "Actor A", "id": "8130"}])
    store.remember_actors([{"name": "Actor A", "id": "8131"}])

    assert store.get_actor_ids("Actor A") == []
    conflicts = store.list_conflicts("actors")
    assert len(conflicts) == 1
    assert conflicts[0]["old"] == {"name": "Actor A", "id": "8130"}
    assert conflicts[0]["new"] == {"name": "Actor A", "id": "8131"}


def test_streaming_tag_mapping_accumulates_ids_in_shared_namespace(tmp_path):
    store = StreamingIdentityMappingStore(tmp_path, "pacopacomama")

    store.remember_tags(["熟女"], "50")
    store.remember_tags(["熟女"], "51")

    assert store.get_tag_ids("熟女") == ["50", "51"]


def test_legacy_site_mappings_are_migrated_to_shared_files(tmp_path):
    directory = tmp_path / "mappings"
    directory.mkdir()
    (directory / "10musume_uncollected_mappings.json").write_text(
        json.dumps({"actors": {"Actor A": "8130"}, "tags": {"熟女": ["50"]}}),
        encoding="utf-8",
    )
    (directory / "1pondo_uncollected_mappings.json").write_text(
        json.dumps({"actors": {"Actor A": "8130"}, "tags": {"熟女": ["50", "51"]}}),
        encoding="utf-8",
    )
    (directory / "pacopacomama_uncollected_mappings.json").write_text(
        json.dumps({"actors": {"Actor B": "50"}, "tags": {"人妻": "60"}}),
        encoding="utf-8",
    )

    store = StreamingIdentityMappingStore(tmp_path)

    assert store.get_actor_ids("Actor A") == ["8130"]
    assert store.get_actor_ids("Actor B") == ["50"]
    assert store.get_tag_ids("熟女") == ["50", "51"]
    assert store.get_tag_ids("人妻") == ["60"]
    assert (directory / "streaming_shared_mapping_migration.json").exists()


def test_legacy_streaming_migration_quarantines_one_id_under_multiple_names(tmp_path):
    directory = tmp_path / "mappings"
    directory.mkdir()
    for source, actors in (
        ("10musume", {"Actor A": "8130"}),
        ("1pondo", {"Actor B": "8130"}),
        ("pacopacomama", {}),
    ):
        (directory / f"{source}_uncollected_mappings.json").write_text(
            json.dumps({"actors": actors, "tags": {}}),
            encoding="utf-8",
        )

    store = StreamingIdentityMappingStore(tmp_path)

    assert store.get_actor_ids("Actor A") == []
    assert store.get_actor_ids("Actor B") == []
    conflicts = store.list_conflicts("actors")
    assert len(conflicts) == 1
    assert conflicts[0]["reason"] == "id"
    assert conflicts[0]["old"] == {"name": "Actor A", "id": "8130"}
    assert conflicts[0]["new"] == {"name": "Actor B", "id": "8130"}


def test_legacy_streaming_conflicts_are_migrated_and_keep_names_quarantined(tmp_path):
    directory = tmp_path / "mappings"
    directory.mkdir()
    (directory / "10musume_uncollected_mappings.json").write_text(
        json.dumps({"actors": {"Actor A": "8130"}, "tags": {}}),
        encoding="utf-8",
    )
    (directory / "10musume_uncollected_actors_exceptions.json").write_text(
        json.dumps(
            [
                {
                    "reason": "name",
                    "old": {"name": "Actor A", "id": "8130"},
                    "new": {"name": "Actor A", "id": "5418"},
                }
            ]
        ),
        encoding="utf-8",
    )

    store = StreamingIdentityMappingStore(tmp_path)

    assert store.get_actor_ids("Actor A") == []
    conflicts = store.list_conflicts("actors")
    assert len(conflicts) == 1
    assert conflicts[0]["old"] == {"name": "Actor A", "id": "8130"}
    assert conflicts[0]["new"] == {"name": "Actor A", "id": "5418"}


def test_legacy_actor_id_disagreement_becomes_a_conflict(tmp_path):
    directory = tmp_path / "mappings"
    directory.mkdir()
    (directory / "10musume_uncollected_mappings.json").write_text(
        json.dumps({"actors": {"Actor A": "8130"}, "tags": {}}),
        encoding="utf-8",
    )
    (directory / "1pondo_uncollected_mappings.json").write_text(
        json.dumps({"actors": {"Actor A": "5418"}, "tags": {}}),
        encoding="utf-8",
    )
    (directory / "pacopacomama_uncollected_mappings.json").write_text(
        json.dumps({"actors": {"Actor A": "8130"}, "tags": {}}),
        encoding="utf-8",
    )

    store = StreamingIdentityMappingStore(tmp_path)

    assert store.get_actor_ids("Actor A") == []
    conflicts = store.list_conflicts("actors")
    assert len(conflicts) == 1
    assert {conflicts[0]["old"]["id"], conflicts[0]["new"]["id"]} == {"8130", "5418"}


def test_caribbeancom_actor_mapping_is_separate_from_three_source_shared_mapping(tmp_path):
    shared = StreamingIdentityMappingStore(tmp_path)
    caribbeancom = IdentityMappingStore(tmp_path, file_stem="caribbeancom_actor")

    shared.save("actors", "Actor A", ["8130"])
    caribbeancom.save("actors", "Actor A", ["7774"])

    assert shared.get_actor_ids("Actor A") == ["8130"]
    with caribbeancom._lock:
        assert caribbeancom._ids(caribbeancom._read()["actors"]["Actor A"]) == ["7774"]
    assert shared.file != caribbeancom.file
    assert caribbeancom.file.name == "caribbeancom_actor_mappings.json"
    dmm = IdentityMappingStore(tmp_path, file_stem="dmm_uncollected")
    dmm.remember_actor_identities([{"name": "Actor A", "id": "9999"}])
    assert dmm.list_conflicts("actors") == []
    assert dmm.file not in {shared.file, caribbeancom.file}
