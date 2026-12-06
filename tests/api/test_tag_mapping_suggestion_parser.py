"""中文映射模型输出格式适配测试。"""

import json

import pytest

from amane.tags.mapping_suggestions import parse_mapping_suggestions


@pytest.mark.parametrize(
    "raw_text",
    [
        '{"Fisting": "拳交", "Airtight": "密不透风"}',
        '{"suggestions": {"Fisting": "拳交", "Airtight": "密不透风"}}',
        '[{"original": "Fisting", "translation": "拳交"}, {"original": "Airtight", "translation": "密不透风"}]',
        '[{"source": "Fisting", "translated": "拳交"}, {"source": "Airtight", "translated": "密不透风"}]',
        '[{"name": " Fisting ", "result": " 拳交 "}, {"name": "Airtight", "result": "密不透风"}]',
        '[{"word": "Fisting", "meaning": "拳交"}, {"word": "Airtight", "meaning": "密不透风"}]',
        '{"Fisting": {"translation": "拳交"}, "Airtight": {"zh_cn": "密不透风"}}',
        '{"拳交": "Fisting", "密不透风": "Airtight"}',
        '[["Fisting", "拳交"], ["Airtight", "密不透风"]]',
        '模型输出如下：\n```json\n{"Fisting": "拳交", "Airtight": "密不透风"}\n```\n翻译完成。',
        json.dumps(
            {"result": json.dumps({"Fisting": "拳交", "Airtight": "密不透风"}, ensure_ascii=False)},
            ensure_ascii=False,
        ),
    ],
)
def test_parse_mapping_suggestions_normalizes_supported_formats(raw_text: str) -> None:
    assert parse_mapping_suggestions(raw_text, ["Fisting", "Airtight"]) == {
        "Fisting": "拳交",
        "Airtight": "密不透风",
    }


def test_parse_mapping_suggestions_keeps_only_exact_requested_originals() -> None:
    assert parse_mapping_suggestions(
        '{"Fisting": "拳交", "Unrequested": "不应返回"}',
        ["Fisting"],
    ) == {"Fisting": "拳交"}


def test_parse_mapping_suggestions_does_not_infer_reverse_pairs_when_direct_keys_exist() -> None:
    assert parse_mapping_suggestions('{"Fisting": "拳交"}', ["Fisting", "拳交"]) == {
        "Fisting": "拳交"
    }


def test_parse_mapping_suggestions_keeps_partial_results() -> None:
    assert parse_mapping_suggestions('{"Fisting": "拳交"}', ["Fisting", "Airtight"]) == {
        "Fisting": "拳交"
    }


def test_parse_mapping_suggestions_rejects_translated_keys_without_originals() -> None:
    with pytest.raises(ValueError, match="没有与本次请求原文匹配"):
        parse_mapping_suggestions('{"拳交": "Fisting"}', ["Unmatched"])


def test_parse_mapping_suggestions_rejects_unknown_unassociated_values() -> None:
    with pytest.raises(ValueError, match="没有与本次请求原文匹配"):
        parse_mapping_suggestions('{"result": "拳交"}', ["Fisting"])


def test_parse_mapping_suggestions_rejects_conflicting_nested_values() -> None:
    with pytest.raises(ValueError, match="互相冲突"):
        parse_mapping_suggestions(
            '{"Fisting": "拳交", "suggestions": {"Fisting": "其他译名"}}',
            ["Fisting"],
        )


@pytest.mark.parametrize("raw_text", ["", "   "])
def test_parse_mapping_suggestions_rejects_empty_response(raw_text: str) -> None:
    with pytest.raises(ValueError, match="返回内容为空"):
        parse_mapping_suggestions(raw_text, ["Fisting"])
