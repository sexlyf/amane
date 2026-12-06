from pathlib import Path

import pytest

from amane.mappings.dmm_uncollected_store import DmmUncollectedMappingStore


def test_tag_mapping_create_edit_and_delete(tmp_path: Path) -> None:
    store = DmmUncollectedMappingStore(tmp_path)
    store.save_tag("制服", ["5005", "4025"])

    assert store.get_tag_ids("制服") == ["5005", "4025"]

    store.save_tag("学生", ["5076"], original_name="制服")
    assert store.get_tag_ids("制服") is None
    assert store.get_tag_ids("学生") == ["5076"]

    assert store.delete_tag("学生") is True
    assert store.delete_tag("学生") is False


def test_tag_mapping_rejects_duplicate_names_and_non_numeric_ids(tmp_path: Path) -> None:
    store = DmmUncollectedMappingStore(tmp_path)
    store.save_tag("制服", ["4025"])

    with pytest.raises(ValueError, match="已存在"):
        store.save_tag("制服", ["5005"])
    with pytest.raises(ValueError, match="必须为数字"):
        store.save_tag("学生", ["abc"])


def test_actor_mapping_is_exact_and_ambiguous_names_are_rejected(tmp_path: Path) -> None:
    store = DmmUncollectedMappingStore(tmp_path)
    store.remember_actors([{"id": "1068671", "name": "北野 未奈"}])

    assert store.resolve_actor("北野未奈") == "1068671"
    assert store.resolve_actor("北野") is None

    store.remember_actors([{"id": "9999999", "name": "北野未奈"}])
    with pytest.raises(ValueError, match="多个同名演员身份"):
        store.resolve_actor("北野未奈")
