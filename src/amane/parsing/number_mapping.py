from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator

PREFIX_RULE_MARKER = "@amane-prefix-v1:"


class NumberMappingRule(BaseModel):
    """用户配置的本地番号与源站番号前缀变体."""

    model_config = {"extra": "forbid"}

    local_prefix: str = Field(min_length=1, max_length=128)
    source_prefix: str = Field(min_length=1, max_length=128)
    number_width: Literal[2, 3] = 3

    @field_validator("local_prefix", "source_prefix")
    @classmethod
    def _normalize_prefix(cls, value: str) -> str:
        normalized = value.strip().upper()
        if not normalized:
            raise ValueError("番号前缀不能为空")
        return normalized


def serialize_prefix_mapping_rule(rule: NumberMappingRule) -> str:
    """将结构化规则编码进现有字符串配置项, 保留旧正则规则的兼容性."""
    return PREFIX_RULE_MARKER + rule.model_dump_json()


def parse_prefix_mapping_rule(value: str) -> NumberMappingRule | None:
    """解析结构化前缀规则; 普通字符串仍按旧正则规则处理."""
    if not value.startswith(PREFIX_RULE_MARKER):
        return None
    try:
        return NumberMappingRule.model_validate_json(value[len(PREFIX_RULE_MARKER) :])
    except ValidationError as exc:
        raise ValueError(f"无效的前缀番号映射规则: {exc}") from exc


def _number_suffix(number: str, prefix: str, *, ignore_case: bool) -> str | None:
    if len(number) <= len(prefix):
        return None
    actual_prefix = number[: len(prefix)]
    if ignore_case:
        if actual_prefix.casefold() != prefix.casefold():
            return None
    elif actual_prefix != prefix:
        return None
    suffix = number[len(prefix) :]
    return suffix if re.fullmatch(r"[0-9]+", suffix) else None


def _map_legacy_number(number: str, rules: Sequence[str]) -> str:
    """兼容已保存的旧正则规则; 新规则优先于旧规则."""
    for rule in rules:
        if rule.startswith(PREFIX_RULE_MARKER) or "=>" not in rule:
            continue
        pattern, replacement = (part.strip() for part in rule.split("=>", 1))
        if re.fullmatch(pattern, number, flags=re.IGNORECASE):
            replacement = replacement.replace("\\\\", "\\")
            return re.sub(pattern, replacement, number, count=1, flags=re.IGNORECASE)
    return number


def map_search_number(number: str, rules: Sequence[str]) -> str:
    """将本地番号映射为源站检索番号; 本地前缀区分大小写, 数字不足时补前导零."""
    for raw_rule in rules:
        rule = parse_prefix_mapping_rule(raw_rule)
        if rule is None:
            continue
        digits = _number_suffix(number, rule.local_prefix, ignore_case=False)
        if digits is not None:
            return rule.source_prefix + digits.zfill(rule.number_width)
    return _map_legacy_number(number, rules)


def map_uncollected_number(number: str, rules: Sequence[str]) -> str:
    """将源站返回的番号映射为本地番号; 源站前缀忽略大小写, 数字不足时补前导零."""
    for raw_rule in rules:
        rule = parse_prefix_mapping_rule(raw_rule)
        if rule is None:
            continue
        digits = _number_suffix(number, rule.source_prefix, ignore_case=True)
        if digits is not None:
            return rule.local_prefix + digits.zfill(rule.number_width)
    return _map_legacy_number(number, rules)
