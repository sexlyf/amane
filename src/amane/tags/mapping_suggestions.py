"""中文映射模型输出适配：将常见响应结构规范化为原文到译名的字典。"""

import json
from json import JSONDecoder

_ORIGINAL_FIELDS = frozenset(
    {
        "original",
        "source",
        "input",
        "key",
        "raw",
        "originaltext",
        "originalname",
        "originalterm",
        "sourcetext",
        "sourceterm",
        "name",
        "term",
        "word",
        "原文",
        "原始名称",
        "原始词条",
    }
)
_TRANSLATION_FIELDS = frozenset(
    {
        "translation",
        "translated",
        "target",
        "value",
        "meaning",
        "chinese",
        "zh",
        "translationzh",
        "translatedtext",
        "translatedname",
        "translationtext",
        "chinesetranslation",
        "zhtranslation",
        "zhname",
        "zhcn",
        "result",
        "译文",
        "译名",
        "中文译名",
        "中文名称",
        "中文",
    }
)
_STRUCTURAL_FIELDS = (
    _ORIGINAL_FIELDS
    | _TRANSLATION_FIELDS
    | frozenset(
        {
            "suggestion",
            "suggestions",
            "translations",
            "result",
            "results",
            "data",
            "items",
            "output",
            "outputs",
            "mapping",
            "mappings",
            "response",
            "content",
            "answer",
        }
    )
)


def _field_value(payload: dict[object, object], names: frozenset[str]) -> object | None:
    for key, value in payload.items():
        if isinstance(key, str) and key.casefold().replace("_", "").replace("-", "") in names:
            return value
    return None


def _decode_payloads(raw_text: str) -> list[object]:
    """支持纯 JSON、代码围栏以及 JSON 前后附带说明文字的响应。"""
    decoder = JSONDecoder()
    try:
        return [json.loads(raw_text)]
    except json.JSONDecodeError:
        pass

    payloads: list[object] = []
    index = 0
    while index < len(raw_text):
        if raw_text[index] not in "{[":
            index += 1
            continue
        try:
            payload, end = decoder.raw_decode(raw_text, index)
        except json.JSONDecodeError:
            index += 1
            continue
        payloads.append(payload)
        index = end

    return payloads


def parse_mapping_suggestions(raw_text: str, originals: list[str]) -> dict[str, str]:
    """把模型常见 JSON 结构转换为内部标准格式，并严格核对原文对应关系。

    支持原文键值对象、嵌套包装对象、original/translation 对象数组、
    [原文, 译文] 二元数组、反向键值对象，以及 JSON 代码块/外围说明文字。
    无法可靠建立原文与译文对应关系时拒绝猜测。
    """
    if not raw_text or not raw_text.strip():
        raise ValueError("模型返回内容为空")

    requested = set(originals)
    if not requested:
        raise ValueError("没有可匹配的原始名称")

    payloads = _decode_payloads(raw_text.strip())
    if not payloads:
        raise ValueError("模型返回的 JSON 无法解析")

    candidates: dict[str, set[str]] = {}

    def add(original: object, translation: object) -> None:
        if (
            isinstance(original, str)
            and original.strip() in requested
            and isinstance(translation, str)
            and translation.strip()
        ):
            candidates.setdefault(original.strip(), set()).add(translation.strip())

    def collect(value: object, depth: int = 0) -> None:
        if depth > 8:
            return

        if isinstance(value, dict):
            original_field = _field_value(value, _ORIGINAL_FIELDS)
            translation_field = _field_value(value, _TRANSLATION_FIELDS)
            is_record = isinstance(original_field, str) and isinstance(translation_field, str)
            if is_record:
                add(original_field, translation_field)
            has_direct_mapping = any(
                isinstance(key, str) and key.strip() in requested and isinstance(item, str) and item.strip()
                for key, item in value.items()
            )

            for key, item in value.items():
                # 标准字典：原文作为键，译文作为值。
                if isinstance(key, str):
                    add(key, item)
                    if key.strip() in requested and isinstance(item, dict):
                        add(key, _field_value(item, _TRANSLATION_FIELDS))

                # 部分模型会把键和值颠倒；只在非结构字段上尝试反向识别。
                normalized_key = key.casefold().replace("_", "").replace("-", "") if isinstance(key, str) else ""
                if (
                    not is_record
                    and not has_direct_mapping
                    and isinstance(key, str)
                    and normalized_key not in _STRUCTURAL_FIELDS
                    and isinstance(item, str)
                    and item in requested
                ):
                    add(item, key)

                if isinstance(item, (dict, list)):
                    collect(item, depth + 1)
                elif isinstance(item, str):
                    nested = item.strip()
                    if nested.startswith(("{", "[")):
                        for nested_payload in _decode_payloads(nested):
                            collect(nested_payload, depth + 1)

        elif isinstance(value, list):
            # 兼容 [[原文, 译文], ...] 这种简单键值对数组。
            if len(value) == 2:
                add(value[0], value[1])
            for item in value:
                collect(item, depth + 1)

    for payload in payloads:
        collect(payload)

    conflicts = sorted(key for key, values in candidates.items() if len(values) > 1)
    if conflicts:
        raise ValueError(f"模型对以下原文返回了互相冲突的译名：{', '.join(conflicts)}")

    suggestions = {original: next(iter(candidates[original])) for original in originals if candidates.get(original)}
    if not suggestions:
        raise ValueError("模型返回的 JSON 中没有与本次请求原文匹配的译名")
    return suggestions
