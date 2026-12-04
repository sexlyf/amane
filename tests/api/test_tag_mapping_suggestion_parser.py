"""中文映射 LLM 建议响应解析测试。"""

import pytest

from amane.api.routes.tag_mappings import parse_mapping_suggestions


@pytest.mark.parametrize(
    "raw_text",
    [
        '{"Fisting": "拳交", "Airtight": "密不透风"}',
        '{"JSON": "{\\"结果\\": {\\"Fisting\\": \\"拳交\\", \\"Airtight\\": \\"密不透风\\"}}"}',
        '{"结果": "{\\"Fisting\\": \\"拳交\\", \\"Airtight\\": \\"密不透风\\"}"}',
        '```json\n{"Fisting": "拳交", "Airtight": "密不透风"}\n```',
    ],
)
def test_parse_mapping_suggestions_accepts_supported_json_wrappers(raw_text: str) -> None:
    assert parse_mapping_suggestions(raw_text, ["Fisting", "Airtight"]) == {
        "Fisting": "拳交",
        "Airtight": "密不透风",
    }


def test_parse_mapping_suggestions_keeps_only_exact_requested_originals() -> None:
    assert parse_mapping_suggestions(
        '{"Fisting": "拳交", "Unrequested": "不应返回"}',
        ["Fisting"],
    ) == {"Fisting": "拳交"}


def test_parse_mapping_suggestions_rejects_translated_keys_without_originals() -> None:
    with pytest.raises(ValueError, match="没有与本次请求原文匹配"):
        parse_mapping_suggestions('{"JSON": "{\\"拳交\\": \\"拳交\\"}"}', ["Fisting"])


def test_parse_mapping_suggestions_rejects_conflicting_nested_values() -> None:
    with pytest.raises(ValueError, match="互相冲突"):
        parse_mapping_suggestions(
            '{"Fisting": "拳交", "JSON": "{\\"Fisting\\": \\"其他译名\\"}"}',
            ["Fisting"],
        )


@pytest.mark.parametrize("raw_text", ["", "   "])
def test_parse_mapping_suggestions_rejects_empty_response(raw_text: str) -> None:
    with pytest.raises(ValueError, match="返回内容为空"):
        parse_mapping_suggestions(raw_text, ["Fisting"])
