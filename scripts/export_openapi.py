#!/usr/bin/env python3
"""从 FastAPI 应用导出 OpenAPI schema, 供前端 SDK 生成 (无需启动服务器).

用法: uv run python scripts/export_openapi.py
输出: web/openapi.json
"""

from __future__ import annotations

import json
from pathlib import Path

from amane.api.app import create_app


def _normalize_integral_floats(value):
    """把整数值浮点数统一写成 JSON 整数, 避免不同环境导出 .0 / 整数的无意义 diff."""
    if isinstance(value, dict):
        return {key: _normalize_integral_floats(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_normalize_integral_floats(item) for item in value]
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    out = root / "web" / "openapi.json"
    app = create_app()
    # newline="\n" 固定 LF: Windows 上 Path.write_text 默认会做 \n → \r\n 转写,
    # 导致 regen 后的 openapi.json 与仓库内 LF 版产生整文件 diff, 误报 check-openapi.
    out.write_text(
        json.dumps(_normalize_integral_floats(app.openapi()), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
