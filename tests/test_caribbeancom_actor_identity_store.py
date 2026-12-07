from __future__ import annotations

from amane.mappings.dmm_identity_store import IdentityMappingStore


def _store(tmp_path):
    return IdentityMappingStore(tmp_path, file_stem="caribbeancom_actor")


def test_caribbeancom_actor_identity_updates_are_incremental_and_idempotent(tmp_path):
    store = _store(tmp_path)

    store.remember_actor_identities(
        [
            {"name": "村上ことの", "id": "8532"},
            {"name": "村上ことの", "id": "8532"},
            {"name": "白咲雪乃", "id": "8919"},
        ]
    )
    store.remember_actor_identities(
        [
            {"name": "村上ことの", "id": "8532"},
            {"name": "白咲雪乃", "id": "8919"},
        ]
    )

    assert store.file.name == "caribbeancom_actor_mappings.json"
    assert store._read()["actors"] == {"村上ことの": "8532", "白咲雪乃": "8919"}
    assert store.list_conflicts("actors") == []
    admin_store = _store(tmp_path)
    assert admin_store.list_entries("actors")["total"] == 2


def test_caribbeancom_actor_identity_name_conflict_is_quarantined_not_overwritten(tmp_path):
    store = _store(tmp_path)
    store.remember_actor_identities([{"name": "村上ことの", "id": "8532"}])

    store.remember_actor_identities([{"name": "村上ことの", "id": "9999"}])

    assert "村上ことの" not in store._read()["actors"]
    conflicts = store.list_conflicts("actors")
    assert len(conflicts) == 1
    assert conflicts[0]["reason"] == "name"
    assert conflicts[0]["old"] == {"name": "村上ことの", "id": "8532"}
    assert conflicts[0]["new"] == {"name": "村上ことの", "id": "9999"}


def test_caribbeancom_actor_identity_id_conflict_is_quarantined_not_duplicated(tmp_path):
    store = _store(tmp_path)
    store.remember_actor_identities([{"name": "村上ことの", "id": "8532"}])

    store.remember_actor_identities([{"name": "別名", "id": "8532"}])

    assert store._read()["actors"] == {}
    conflicts = store.list_conflicts("actors")
    assert len(conflicts) == 1
    assert conflicts[0]["reason"] == "id"
    assert conflicts[0]["old"] == {"name": "村上ことの", "id": "8532"}
    assert conflicts[0]["new"] == {"name": "別名", "id": "8532"}


def test_caribbeancom_actor_identity_skips_invalid_and_already_quarantined_rows(tmp_path):
    store = _store(tmp_path)
    store.remember_actor_identities(
        [
            {"name": "村上ことの", "id": "8532"},
            {"name": "", "id": "123"},
            {"name": "Bad ID", "id": "abc"},
            {"name": "Missing ID"},
        ]
    )
    store.remember_actor_identities([{"name": "村上ことの", "id": "9999"}])
    before = store.list_conflicts("actors")

    store.remember_actor_identities(
        [
            {"name": "村上ことの", "id": "9999"},
            {"name": "新演员", "id": "1234"},
        ]
    )

    assert store._read()["actors"] == {"新演员": "1234"}
    assert store.list_conflicts("actors") == before


def test_caribbeancom_actor_identity_checks_all_existing_names_for_an_id(tmp_path):
    store = _store(tmp_path)
    store.save("actors", "旧名称 A", ["8532"])
    store.save("actors", "旧名称 B", ["8532"])

    store.remember_actor_identities([{"name": "新名称", "id": "8532"}])

    assert store._read()["actors"] == {}
    conflicts = store.list_conflicts("actors")
    assert len(conflicts) == 2
    assert all(row["reason"] == "id" for row in conflicts)
