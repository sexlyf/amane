from __future__ import annotations

from amane.mappings.streaming_identity_store import StreamingIdentityMappingStore


def test_streaming_identity_namespaces_are_independent(tmp_path):
    tenmusume = StreamingIdentityMappingStore(tmp_path, "10musume")
    pondo = StreamingIdentityMappingStore(tmp_path, "1pondo")
    pacopacomama = StreamingIdentityMappingStore(tmp_path, "pacopacomama")

    tenmusume.remember_actors([{"name": "Actor A", "id": "8130"}])
    pondo.remember_actors([{"name": "Actor A", "id": "5418"}])
    pacopacomama.remember_actors([{"name": "Actor A", "id": "50"}])

    assert tenmusume.get_actor_ids("Actor A") == ["8130"]
    assert pondo.get_actor_ids("Actor A") == ["5418"]
    assert pacopacomama.get_actor_ids("Actor A") == ["50"]


def test_streaming_actor_id_conflict_is_not_overwritten(tmp_path):
    store = StreamingIdentityMappingStore(tmp_path, "10musume")

    store.remember_actors([{"name": "Actor A", "id": "8130"}])
    store.remember_actors([{"name": "Actor A", "id": "8131"}])

    assert store.get_actor_ids("Actor A") == []
    conflicts = store.list_conflicts("actors")
    assert len(conflicts) == 1
    assert conflicts[0]["old"] == {"name": "Actor A", "id": "8130"}
    assert conflicts[0]["new"] == {"name": "Actor A", "id": "8131"}


def test_streaming_tag_mapping_accumulates_multiple_ids_per_site(tmp_path):
    store = StreamingIdentityMappingStore(tmp_path, "pacopacomama")

    store.remember_tags(["熟女"], "50")
    store.remember_tags(["熟女"], "51")

    assert store.get_tag_ids("熟女") == ["50", "51"]


def test_same_numeric_tag_id_stays_in_each_site_namespace(tmp_path):
    tenmusume = StreamingIdentityMappingStore(tmp_path, "10musume")
    pondo = StreamingIdentityMappingStore(tmp_path, "1pondo")

    tenmusume.remember_tags(["熟女"], "50")
    pondo.remember_tags(["熟女"], "50")

    assert tenmusume.get_tag_ids("熟女") == ["50"]
    assert pondo.get_tag_ids("熟女") == ["50"]
    assert tenmusume.file != pondo.file
