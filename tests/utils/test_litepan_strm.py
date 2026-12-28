"""LitePan STRM 中 115 文件身份的解析测试。"""

import base64
from pathlib import Path

import pytest

from amane.utils.litepan_strm import (
    compile_litepan_path_template,
    parse_litepan_115_file_id,
    parse_litepan_duration_seconds,
    read_litepan_115_file_id,
    read_litepan_strm_duration_seconds,
)


def _encoded(value: str) -> str:
    return base64.urlsafe_b64encode(value.encode()).decode().rstrip("=")


def test_parse_litepan_new_path_with_account_id_and_encoded_file_id():
    file_id = "3500105553135273569"
    url = f"https://nas.example/api/strm/play/1/{_encoded(file_id)}"
    assert parse_litepan_115_file_id(url) == file_id


def test_parse_litepan_path_only_sample_from_settings():
    file_id = "3390693382814696798"
    path = "/api/strm/play/1/MzM5MDY5MzM4MjgxNDY5Njc5OA"
    assert parse_litepan_115_file_id(path) == file_id
    assert parse_litepan_115_file_id(f"https://nas.example{path}") == file_id


def test_parse_litepan_new_path_accepts_plain_numeric_file_id():
    file_id = "3500105553135273569"
    url = f"https://nas.example/api/strm/play/1/{file_id}"
    assert parse_litepan_115_file_id(url) == file_id


def test_parse_litepan_new_path_does_not_treat_account_id_as_file_id():
    account_id = "1"
    url = f"https://nas.example/api/strm/play/{account_id}"
    assert parse_litepan_115_file_id(url) is None


def test_parse_litepan_does_not_fall_back_to_legacy_single_segment_path():
    file_id = "3500105553135273569"
    url = f"https://nas.example/api/strm/play/{_encoded(file_id)}"
    assert parse_litepan_115_file_id(url) is None


def test_parse_litepan_ignores_path_after_file_id():
    file_id = "3500105553135273569"
    url = f"https://nas.example/api/strm/play/1/{_encoded(file_id)}/t/lpk_strm_token/n/sample.mp4"
    path = f"/api/strm/play/1/{_encoded(file_id)}/t/lpk_strm_token/n/sample.mp4"
    assert parse_litepan_115_file_id(url) == file_id
    assert parse_litepan_115_file_id(path) == file_id


def test_parse_litepan_uses_custom_path_template():
    file_id = "3500105553135273569"
    url = f"https://nas.example/custom/play/account/{_encoded(file_id)}"
    template = "/custom/play/{account_id}/{file_id}"
    assert parse_litepan_115_file_id(url, template) == file_id


def test_reject_invalid_path_template():
    with pytest.raises(ValueError, match="必须且只能包含一个"):
        compile_litepan_path_template("/api/strm/play/{account_id}")


def test_custom_template_supports_additional_dynamic_path_segments():
    file_id = "3500105553135273569"
    url = f"https://nas.example/api/strm/play/1/{_encoded(file_id)}/t/token/n/sample.mp4"
    template = "/api/strm/play/{account_id}/{file_id}/t/{token}/n/{name}"
    assert parse_litepan_115_file_id(url, template) == file_id


def test_reject_invalid_path_template_placeholder_name():
    with pytest.raises(ValueError, match="无效占位符"):
        compile_litepan_path_template("/api/strm/play/{bad-name}/{file_id}")


def test_reject_non_litepan_strm_urls_and_invalid_file_ids():
    assert parse_litepan_115_file_id("https://example.com/t/3500105553135273569") is None
    assert parse_litepan_115_file_id("https://example.com/api/strm/play/1/not-base64!") is None
    assert parse_litepan_115_file_id("https://example.com/api/strm/play/1/MTIz") == "123"


def test_read_strm_file(tmp_path: Path):
    file_id = "3500105553135273569"
    path = tmp_path / "sample.strm"
    path.write_text(f"https://example.com/api/strm/play/1/{_encoded(file_id)}\n", encoding="utf-8")
    assert read_litepan_115_file_id.sync(path) == file_id


def test_non_strm_file_is_ignored(tmp_path: Path):
    path = tmp_path / "sample.mp4"
    path.write_text("https://example.com/api/strm/play/1/MTIz", encoding="utf-8")
    assert read_litepan_115_file_id.sync(path) is None


def test_parse_litepan_duration_from_url_fragment():
    assert parse_litepan_duration_seconds(
        "https://nas.example/api/strm/play/1/MTIz#amane_duration=01:23:45"
    ) == 5025


def test_parse_litepan_duration_rejects_invalid_or_missing_values():
    assert parse_litepan_duration_seconds("https://nas.example/video#other=value") is None
    assert parse_litepan_duration_seconds("https://nas.example/video#amane_duration=1:23:45") is None
    assert parse_litepan_duration_seconds("https://nas.example/video#amane_duration=01:60:45") is None
    assert parse_litepan_duration_seconds("https://nas.example/video#amane_duration=100:00:00") is None
    assert parse_litepan_duration_seconds("https://nas.example/video#amane_duration=00:00:00") is None
    assert parse_litepan_duration_seconds(
        "https://nas.example/video#amane_duration=00:30:00&amane_duration=01:30:00"
    ) is None


def test_read_litepan_strm_duration(tmp_path: Path):
    path = tmp_path / "sample.strm"
    path.write_text("https://nas.example/play#amane_duration=00:45:30\n", encoding="utf-8")
    assert read_litepan_strm_duration_seconds.sync(path) == 2730

