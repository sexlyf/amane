from __future__ import annotations

from pathlib import Path

from amane.mappings.dmm_identity_store import DmmIdentityMappingStore


def test_aventertainments_tag_mapping_uses_independent_files(tmp_path: Path) -> None:
    dmm = DmmIdentityMappingStore(tmp_path)
    aventertainments = DmmIdentityMappingStore(
        tmp_path,
        file_stem="aventertainments_uncollected",
    )

    dmm.save("tags", "中文标签", ["5005"])
    aventertainments.save("tags", "中文标签", ["202"])

    assert dmm.get_tag_ids("中文标签") == ["5005"]
    assert aventertainments.get_tag_ids("中文标签") == ["202"]
    assert (tmp_path / "mappings" / "dmm_uncollected_mappings.json").is_file()
    assert (tmp_path / "mappings" / "aventertainments_uncollected_mappings.json").is_file()
    assert (
        tmp_path / "mappings" / "aventertainments_uncollected_tags_exceptions.json"
    ).is_file()
