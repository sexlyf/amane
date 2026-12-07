from pathlib import Path

from amane.mappings.dmm_identity_store import DmmIdentityMappingStore


def test_actor_merge_quarantines_same_name_even_when_id_matches(tmp_path: Path) -> None:
    store = DmmIdentityMappingStore(tmp_path)
    store.save("actors", "演员甲", ["12345"])

    result = store.import_rows("actors", [("演员甲", "12345"), ("演员乙", "67890")], "merge")

    assert result["added"] == ["演员乙"]
    assert len(result["conflicts"]) == 1
    assert store.list_entries("actors")["items"] == [{"name": "演员乙", "id": "67890"}]
    conflict = store.list_conflicts("actors")[0]
    assert conflict["old"] == {"name": "演员甲", "id": "12345"}
    assert conflict["new"] == {"name": "演员甲", "id": "12345"}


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
    assert conflicts[0]["old"] == {"name": "演员甲", "id": "12345"}
    assert conflicts[0]["new"] == {"name": "演员乙", "id": "12345"}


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
