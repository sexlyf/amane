import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field

from ...utils.path import is_any_descendant, is_unc_path
from ...utils.threads import in_thread
from ..deps import RuntimeDep

router = APIRouter(prefix="/files", tags=["files"])

_MAX_ITEMS = 1000


def _default_browse_root() -> Path:
    """``ALLOW_ALL`` 时相对 path 的缺省根: Windows ``C:\\``, POSIX ``/``."""
    return Path("C:/") if os.name == "nt" else Path("/")


def _available_windows_roots() -> list[Path]:
    """枚举当前可访问的 Windows 盘符, 包括已连接的映射盘, 排除断开/失效盘符."""
    import ctypes
    import string

    windll = getattr(ctypes, "windll", None)
    if windll is None:
        return []
    mask = windll.kernel32.GetLogicalDrives()
    roots: list[Path] = []
    for index, letter in enumerate(string.ascii_uppercase):
        if not mask & (1 << index):
            continue
        root = Path(f"{letter}:/")
        try:
            if root.is_dir() and os.access(root, os.R_OK):
                # 访问目录本身, 排除仅残留盘符位但实际已断开的映射盘.
                with os.scandir(root):
                    pass
            else:
                continue
        except OSError:
            continue
        roots.append(root)
    return roots


class FileItem(BaseModel):
    name: str = Field(..., description="File or directory name.")
    path: str = Field(..., description="Absolute local path.")
    type: Literal["file", "directory"] = Field(..., description="Entry type.")
    size: int | None = Field(default=None, description="File size in bytes (omitted for directories).")
    last_modified: datetime | None = Field(default=None, description="Last modification time.")


class FileListResponse(BaseModel):
    path: str = Field(..., description="Canonical absolute local path of the listed directory.")
    items: list[FileItem] = Field(
        ..., description="Entries sorted directories-first, then by name (case-insensitive). Truncated to 1000."
    )
    total: int = Field(..., description="Total entry count before truncation.")


def _canonical_response_path(p: Path) -> str:
    """回传规范本地路径: as_posix 形态, 不生成 UNC / 网络设备路径."""
    s = str(p.as_posix())
    if s.casefold().startswith("//?/unc/"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="不支持 UNC 网络路径")
    # Windows 解析器可能为长路径返回扩展本地盘符前缀; 回传时统一还原为普通盘符形式.
    if len(s) >= 7 and s[:4] == "//?/" and s[4].isalpha() and s[5:7] == ":/":
        s = s[4:]
    if is_unc_path(s):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="不支持 UNC 网络路径")
    if s.startswith(("//?/", "//./")):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="不支持 Windows 设备路径")
    return s


@router.get("", summary="List files and directories at a server path")
async def list_files(
    path: Annotated[
        str,
        Query(description="Local server path to list. Relative paths resolve against `base` or the first safe dir."),
    ],
    runtime: RuntimeDep,
    base: Annotated[
        str | None,
        Query(description="Base directory (absolute local path) for relative `path`; defaults to the first safe dir."),
    ] = None,
    show_hidden: Annotated[bool, Query(description="Whether to include hidden files (dotfiles).")] = False,
) -> FileListResponse:
    """仅允许安全目录内的路径; ``safe_dirs is None`` 时不限制."""
    return await _list_files_sync(path, base, show_hidden, runtime.safe_dirs)


@in_thread
def _list_files_sync(path: str, base: str | None, show_hidden: bool, safe_dirs: list[Path] | None) -> FileListResponse:
    if safe_dirs is not None and not safe_dirs:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="尚未配置安全目录")

    # Emby 风格起始页: 只展示当前可访问的盘符; 已连接的网络映射盘仍可通过盘符使用.
    if path == "__roots__":
        roots: list[Path] = []
        if safe_dirs is not None:
            for root in safe_dirs:
                if is_unc_path(root):
                    continue
                try:
                    if root.is_dir() and os.access(root, os.R_OK):
                        with os.scandir(root):
                            pass
                        roots.append(root)
                except OSError:
                    continue
        elif os.name == "nt":
            roots = _available_windows_roots()
        else:
            roots = [Path("/")]
        items = [
            FileItem(name=root.name or root.anchor, path=_canonical_response_path(root), type="directory")
            for root in roots
        ]
        items.sort(key=lambda item: item.name.casefold())
        return FileListResponse(path="__roots__", items=items, total=len(items))

    if is_unc_path(path) or (base is not None and is_unc_path(base)):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="不支持 UNC 网络路径，请使用本地盘符路径或 POSIX 路径"
        )

    p = Path(path)
    try:
        # Build an absolute lexical path without resolving mapped drives to their UNC targets.
        if p.is_absolute():
            target_path = Path(os.path.abspath(os.fspath(p)))  # noqa: PTH100
        else:
            if base:
                base_dir = Path(os.path.abspath(base))  # noqa: PTH100
            elif safe_dirs:
                base_dir = safe_dirs[0]
            else:
                base_dir = _default_browse_root()
            target_path = Path(os.path.abspath(os.fspath(base_dir / p)))  # noqa: PTH100
        # Preserve Windows drive-letter paths; keep the established resolved form on other platforms.
        if not (os.name == "nt" and len(target_path.drive) == 2 and target_path.drive[1] == ":"):
            target_path = target_path.resolve()
    except OSError, ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="路径解析失败: 可能不存在, 或没有访问权限",
        )

    # is_any_descendant internally resolves both sides for security comparison,
    # while target_path itself remains in the user-visible drive-letter form.
    if safe_dirs is not None and not is_any_descendant(target_path, *safe_dirs):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="不允许访问该路径")

    if not target_path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"路径不存在: {path}")

    if not target_path.is_dir():
        target_path = target_path.parent

    items: list[FileItem] = []
    try:
        for entry in os.scandir(target_path):
            if not show_hidden and entry.name.startswith("."):
                continue
            entry_path = Path(entry.path)
            item_type: Literal["file", "directory"] = "directory" if entry_path.is_dir() else "file"
            item = FileItem(name=entry.name, path=_canonical_response_path(entry_path), type=item_type)
            try:
                stat_result = entry.stat()
                item.last_modified = datetime.fromtimestamp(stat_result.st_mtime, tz=UTC)
                if item_type == "file":
                    item.size = stat_result.st_size
            except OSError:
                pass
            items.append(item)
    except PermissionError:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="没有读取该目录的权限")
    except OSError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"无法读取目录: {exc.strerror or exc}"
        )

    items.sort(key=lambda x: (x.type != "directory", x.name.lower()))
    total = len(items)
    return FileListResponse(path=_canonical_response_path(target_path), items=items[:_MAX_ITEMS], total=total)
