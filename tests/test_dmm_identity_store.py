from pathlib import Path

from amane.mappings.dmm_identity_store import DmmIdentityMappingStore


def test_actor_merge_skips_exact_duplicate_pair_and_adds_new_names(tmp_path: Path) -> None:
    store = DmmIdentityMappingStore(tmp_path)
    store.save("actors", "演员甲", ["12345"])

    result = store.import_rows("actors", [("演员甲", "12345"), ("演员乙", "67890")], "merge")

    assert result["added"] == ["演员乙"]
    assert result["conflicts"] == []
    assert store.list_entries("actors")["items"] == [
        {"name": "演员乙", "id": "67890"},
        {"name": "演员甲", "id": "12345"},
    ]
    assert store.list_conflicts("actors") == []


def test_actor_replace_deduplicates_identical_rows(tmp_path: Path) -> None:
    store = DmmIdentityMappingStore(tmp_path)

    result = store.import_rows(
        "actors",
        [("演员甲", "12345"), ("演员甲", "12345"), ("演员甲", "12345")],
        "replace",
    )

    assert result == {"added": ["演员甲"], "conflicts": []}
    assert store.list_entries("actors")["items"] == [{"name": "演员甲", "id": "12345"}]
    assert store.list_conflicts("actors") == []


def test_incremental_actor_remember_is_idempotent_for_exact_pair(tmp_path: Path) -> None:
    store = DmmIdentityMappingStore(tmp_path)

    first = store.remember_actor_identities([{"name": "演员甲", "id": "12345"}])
    second = store.remember_actor_identities([{"name": "演员甲", "id": "12345"}])

    assert first == {"added": ["演员甲"], "conflicts": []}
    assert second == {"added": [], "conflicts": []}
    assert store.list_entries("actors")["items"] == [{"name": "演员甲", "id": "12345"}]


def test_actor_duplicate_name_with_different_ids_is_a_conflict(tmp_path: Path) -> None:
    store = DmmIdentityMappingStore(tmp_path)

    result = store.import_rows("actors", [("演员甲", "12345"), ("演员甲", "67890")], "replace")

    assert len(result["conflicts"]) == 1
    assert store.list_entries("actors")["total"] == 0


def test_tag_mapping_keeps_multiple_ids_and_duplicate_name_conflicts(tmp_path: Path) -> None:
    store = DmmIdentityMappingStore(tmp_path)
    store.save("tags", "制服", ["4025", "5005"])

    assert store.list_entries("tags")["items"] == [{"name": "制服", "ids": ["4025", "5005"]}]

    result = store.import_rows("tags", [("制服", ["4025", "5005"])], "merge")

    assert len(result["conflicts"]) == 1
    assert store.list_entries("tags")["total"] == 0


def test_replace_ignores_existing_names_but_checks_duplicates_in_file(tmp_path: Path) -> None:
    store = DmmIdentityMappingStore(tmp_path)
    store.save("tags", "旧 TAG", ["100"])

    result = store.import_rows(
        "tags",
        [("新 TAG", ["200"]), ("重复 TAG", ["300"]), ("重复 TAG", ["400"])],
        "replace",
    )

    assert result["added"] == ["新 TAG"]
    assert store.list_entries("tags")["items"] == [{"name": "新 TAG", "ids": ["200"]}]
    assert len(store.list_conflicts("tags")) == 1


def test_actor_mapping_rejects_reusing_an_id_for_another_name(tmp_path: Path) -> None:
    store = DmmIdentityMappingStore(tmp_path)
    store.save("actors", "演员甲", ["12345"])

    try:
        store.save("actors", "演员乙", ["12345"])
    except ValueError as exc:
        assert "演员 ID 已映射到其他名称" in str(exc)
    else:
        raise AssertionError("duplicate actor ID should be rejected")


def test_existing_actor_name_with_multiple_ids_is_migrated_to_conflicts(tmp_path: Path) -> None:
    store = DmmIdentityMappingStore(tmp_path)
    data = store._read()
    data["actors"] = {"演员甲": ["12345", "67890"]}
    store._write_file(store.file, data)

    migrated = DmmIdentityMappingStore(tmp_path)

    assert migrated.list_entries("actors")["items"] == []
    conflicts = migrated.list_conflicts("actors")
    assert len(conflicts) == 1
    assert conflicts[0]["reason"] == "name"
    assert conflicts[0]["old"] == {"name": "演员甲", "id": "12345"}
    assert conflicts[0]["new"] == {"name": "演员甲", "id": "67890"}


def test_existing_actor_mappings_with_duplicate_ids_are_migrated_to_conflicts(tmp_path: Path) -> None:
    store = DmmIdentityMappingStore(tmp_path)
    data = store._read()
    data["actors"] = {"演员甲": "12345", "演员乙": "12345"}
    store._write_file(store.file, data)

    migrated = DmmIdentityMappingStore(tmp_path)

    assert migrated.list_entries("actors")["items"] == []
    conflicts = migrated.list_conflicts("actors")
    assert len(conflicts) == 1
    assert conflicts[0]["reason"] == "id"
    assert {
        conflicts[0]["old"]["name"],
        conflicts[0]["new"]["name"],
    } == {"演员甲", "演员乙"}
    assert conflicts[0]["old"]["id"] == conflicts[0]["new"]["id"] == "12345"


def test_actor_import_quarantines_one_id_under_different_names(tmp_path: Path) -> None:
    store = DmmIdentityMappingStore(tmp_path)

    result = store.import_rows(
        "actors",
        [("演员甲", "12345"), ("演员乙", "12345")],
        "replace",
    )

    assert result["added"] == []
    assert len(result["conflicts"]) == 1
    assert result["conflicts"][0]["reason"] == "id"
    assert store.list_entries("actors")["items"] == []


def test_actor_conflict_save_rejects_id_still_in_another_conflict_group(tmp_path: Path) -> None:
    store = DmmIdentityMappingStore(tmp_path)
    store._write_conflicts(
        "actors",
        [
            {
                "reason": "id",
                "old": {"name": "演员甲", "id": "12345"},
                "new": {"name": "演员乙", "id": "12345"},
            },
            {
                "reason": "id",
                "old": {"name": "演员丙", "id": "12345"},
                "new": {"name": "演员丁", "id": "12345"},
            },
        ],
    )

    try:
        store.save_conflict("actors", 1, "old", {"name": "演员甲", "id": "12345"})
    except ValueError as exc:
        assert "其他映射冲突" in str(exc)
    else:
        raise AssertionError("an ID in another unresolved conflict must not be saved")


def test_actor_conflict_save_does_not_overwrite_an_existing_name_with_another_id(tmp_path: Path) -> None:
    store = DmmIdentityMappingStore(tmp_path)
    store.save("actors", "演员甲", ["11111"])
    store._write_conflicts(
        "actors",
        [
            {
                "reason": "name",
                "old": {"name": "演员甲", "id": "12345"},
                "new": {"name": "演员甲", "id": "67890"},
            }
        ],
    )

    try:
        store.save_conflict("actors", 1, "old", {"name": "演员甲", "id": "12345"})
    except ValueError as exc:
        assert "已映射到其他 ID" in str(exc)
    else:
        raise AssertionError("conflict resolution must not overwrite an existing name mapping")

