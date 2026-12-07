from __future__ import annotations

from pathlib import Path

from amane.mappings.dmm_identity_store import AventertainmentsTagMappingStore, DmmIdentityMappingStore


def test_aventertainments_tag_mapping_uses_independent_files(tmp_path: Path) -> None:
    dmm = DmmIdentityMappingStore(tmp_path)
    aventertainments = AventertainmentsTagMappingStore(tmp_path)

    dmm.save("tags", "中文标签", ["5005"])
    aventertainments.save("tags", "中文标签", ["202"])

    assert dmm.list_entries("tags")["items"] == [{"name": "中文标签", "ids": ["5005"]}]
    assert aventertainments.list_entries("tags")["items"] == [{"name": "中文标签", "ids": ["202"]}]
    assert (tmp_path / "mappings" / "dmm_uncollected_mappings.json").is_file()
    assert (tmp_path / "mappings" / "aventertainments_uncollected_mappings.json").is_file()
    assert (
        tmp_path / "mappings" / "aventertainments_uncollected_tags_exceptions.json"
    ).is_file()



def test_aventertainments_tag_mapping_lookup_returns_exact_ids(tmp_path: Path) -> None:
    store = AventertainmentsTagMappingStore(tmp_path)
    store.save("tags", "中文标签", ["202", "203"])

    assert store.get_tag_ids("中文标签") == ["202", "203"]
    assert store.get_tag_ids(" 不存在的标签 ") == []
