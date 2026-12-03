"""Windows mapped-drive path helpers."""

import os
from pathlib import Path

from .path import is_unc_path


def preserve_drive_letter_path(original: str | Path, resolved: str | Path) -> Path:
    """Keep a caller's drive-letter path when realpath resolves it to a UNC target.

    Windows resolves mapped drives (for example, Y:\\media) to their underlying
    network share. Use the resolved target for security-boundary checks, but retain
    the absolute drive-letter spelling for filesystem operations and API responses.
    """
    source = Path(original)
    if len(source.drive) == 2 and source.drive[1] == ":" and is_unc_path(resolved):
        return Path(os.path.abspath(os.fspath(source)))  # noqa: PTH100
    return Path(resolved)
