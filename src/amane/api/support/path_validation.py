"""路径校验: 拒绝 UNC / 网络共享路径, 并保留本地盘符及 POSIX 路径."""

import os
from pathlib import Path

from fastapi import HTTPException, status

from ...utils.path import is_any_descendant, is_unc_path
from ...utils.threads import in_thread


class PathValidationError(ValueError):
    """路径校验失败; 子类各自携带对外的状态码."""

    status_code = status.HTTP_400_BAD_REQUEST


class SafeDirsMissing(PathValidationError):
    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR


class OutsideSafeDirs(PathValidationError):
    status_code = status.HTTP_403_FORBIDDEN


class PathMissing(PathValidationError):
    status_code = status.HTTP_404_NOT_FOUND


def _resolve_under_safe_dirs(raw_path: str, safe_dirs: list[Path] | None) -> Path:
    """``safe_dirs is None`` 表示无限制; 空列表表示未配置可用根, 无法校验."""
    if not raw_path or not raw_path.strip():
        raise PathValidationError("路径不能为空")
    if is_unc_path(raw_path):
        raise PathValidationError("不支持 UNC 网络路径，请使用本地盘符路径或 POSIX 路径")

    p = Path(raw_path.strip()).expanduser()
    # Keep the submitted absolute path (especially Windows drive letters); resolve only for boundary checks.
    absolute = Path(os.path.abspath(os.fspath(p)))  # noqa: PTH100
    try:
        resolved = absolute.resolve()
    except OSError as e:
        raise PathValidationError(f"路径解析失败: {e}") from e

    # Compare real locations so mapped drives and their safe roots are checked against the same target.
    if safe_dirs is not None:
        if not safe_dirs:
            raise SafeDirsMissing("尚未配置安全目录, 无法校验路径")
        if not is_any_descendant(resolved, *safe_dirs):
            raise OutsideSafeDirs(f"路径 {raw_path} 不在允许的安全目录内")

    # Preserve Windows drive-letter paths; retain the previous resolved-path behavior elsewhere.
    result = absolute if os.name == "nt" and len(absolute.drive) == 2 and absolute.drive[1] == ":" else resolved
    if not result.exists():
        raise PathMissing(f"路径不存在: {raw_path}")

    return result


@in_thread
def check_directory_path(raw_path: str, safe_dirs: list[Path] | None) -> Path:
    """失败抛 ``ValueError``."""
    resolved = _resolve_under_safe_dirs(raw_path, safe_dirs)
    if not resolved.is_dir():
        raise PathValidationError(f"不是目录: {raw_path}")
    return resolved


@in_thread
def check_plugin_install_path(raw_path: str, safe_dirs: list[Path] | None) -> Path:
    resolved = _resolve_under_safe_dirs(raw_path, safe_dirs)
    if resolved.is_dir():
        return resolved
    if resolved.is_file() and resolved.suffix.casefold() == ".zip":
        return resolved
    raise ValueError("只接受插件目录或 zip 文件")


def _http_from_path_error(exc: ValueError) -> HTTPException:
    code = exc.status_code if isinstance(exc, PathValidationError) else status.HTTP_400_BAD_REQUEST
    return HTTPException(status_code=code, detail=str(exc))


async def validate_directory_path(raw_path: str, safe_dirs: list[Path] | None) -> Path:
    try:
        return await check_directory_path(raw_path, safe_dirs)
    except ValueError as exc:
        raise _http_from_path_error(exc) from exc


async def validate_plugin_install_path(raw_path: str, safe_dirs: list[Path] | None) -> Path:
    try:
        return await check_plugin_install_path(raw_path, safe_dirs)
    except ValueError as exc:
        raise _http_from_path_error(exc) from exc
