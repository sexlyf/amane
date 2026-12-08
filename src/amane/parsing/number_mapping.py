from __future__ import annotations

import re
from collections.abc import Sequence


def map_search_number(number: str, rules: Sequence[str]) -> str:
    """按用户配置顺序执行第一条完整匹配的番号映射; 不命中则保持原番号."""
    for rule in rules:
        pattern, replacement = (part.strip() for part in rule.split("=>", 1))
        if re.fullmatch(pattern, number, flags=re.IGNORECASE):
            # Mapping rules are commonly entered through JSON/config editors,
            # where capture references are stored with escaped backslashes.
            replacement = replacement.replace("\\\\", "\\")
            return re.sub(pattern, replacement, number, count=1, flags=re.IGNORECASE)
    return number


def map_uncollected_number(number: str, rules: Sequence[str]) -> str:
    """将源站返回的番号映射为未收录数据库使用的本地番号."""
    return map_search_number(number, rules)
