"""LitePan STRM 播放 URL 中的 115 原生文件 ID 解析。"""

from __future__ import annotations

import base64
import binascii
import re
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from .threads import in_thread

DEFAULT_LITEPAN_STRM_PATH_TEMPLATE = "/api/strm/play/{account_id}/{file_id}"


def compile_litepan_path_template(template: str) -> re.Pattern[str]:
    """编译模板前缀；file_id 捕获一个路径段，之后的路径内容不参与匹配。"""
    if not isinstance(template, str) or not template.startswith("/") or "?" in template or "#" in template:
        raise ValueError("LitePan STRM 路径模板必须是以 / 开头的纯路径")
    placeholders = re.findall(r"\{([^{}]+)\}", template)
    if placeholders.count("file_id") != 1:
        raise ValueError("LitePan STRM 路径模板必须且只能包含一个 {file_id}")
    if any(not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", item) for item in placeholders):
        raise ValueError("LitePan STRM 路径模板包含无效占位符名称")
    # 只编译到 {file_id} 为止；其后的斜杠及路径内容均不属于身份标识。
    prefix = template.split("{file_id}", 1)[0]
    escaped = re.escape(prefix)
    escaped = re.sub(
        r"\\\{([A-Za-z_][A-Za-z0-9_]*)\\\}",
        r"[^/]+",
        escaped,
    )
    return re.compile(f"^{escaped}(?P<file_id>[^/]+)")


def _decode_file_id(value: str) -> str | None:
    """接受纯数字 ID 或 LitePan 使用的 Base64URL 编码 ID。"""
    if value.isascii() and value.isdigit():
        return value
    try:
        decoded = base64.b64decode(
            value + "=" * (-len(value) % 4),
            altchars=b"-_",
            validate=True,
        ).decode("ascii")
    except binascii.Error, UnicodeDecodeError, ValueError:
        return None
    return decoded if decoded.isascii() and decoded.isdigit() else None


def parse_litepan_115_file_id(
    content: str,
    path_template: str = DEFAULT_LITEPAN_STRM_PATH_TEMPLATE,
) -> str | None:
    """按配置的新版 LitePan 路径模板提取 115 文件 ID。

    {file_id} 路径段可为纯数字 ID 或 Base64URL 编码的 115 ID。
    不回退旧版路径，也不会把 {account_id} 当成文件身份。
    """
    try:
        matcher = compile_litepan_path_template(path_template)
    except TypeError, ValueError, re.error:
        return None

    for line in content.splitlines():
        value = line.strip()
        if not value:
            continue
        try:
            path = unquote(urlsplit(value).path)
        except ValueError:
            continue
        match = matcher.match(path)
        if match is None:
            continue
        file_id = _decode_file_id(match.group("file_id"))
        if file_id is not None:
            return file_id
    return None


@in_thread
def read_litepan_115_file_id(
    path: Path,
    path_template: str = DEFAULT_LITEPAN_STRM_PATH_TEMPLATE,
) -> str | None:
    """读取 STRM 文本并提取 LitePan 的 115 文件 ID；不可读时忽略。"""
    if path.suffix.casefold() != ".strm":
        return None
    try:
        return parse_litepan_115_file_id(path.read_text(encoding="utf-8-sig"), path_template)
    except OSError, UnicodeError:
        return None


def parse_litepan_duration_seconds(content: str) -> int | None:
    """从 LitePan STRM URL Fragment 读取可选的 amane_duration=HH:MM:SS."""
    for line in content.splitlines():
        value = line.strip()
        if not value:
            continue
        try:
            fragment = urlsplit(value).fragment
        except ValueError:
            continue
        values = parse_qs(fragment, keep_blank_values=True).get("amane_duration")
        if values is None or len(values) != 1:
            continue
        match = re.fullmatch(r"(\d{2,}):([0-5]\d):([0-5]\d)", values[0])
        if match is None:
            continue
        hours, minutes, seconds = (int(part) for part in match.groups())
        if hours > 99:
            continue
        duration = hours * 3600 + minutes * 60 + seconds
        if duration <= 0:
            continue
        return duration
    return None


@in_thread
def read_litepan_strm_duration_seconds(path: Path) -> int | None:
    """读取 STRM 中可选的 LitePan 时长; 不存在或格式错误时返回 None."""
    if path.suffix.casefold() != ".strm":
        return None
    try:
        return parse_litepan_duration_seconds(path.read_text(encoding="utf-8-sig"))
    except OSError, UnicodeError:
        return None
