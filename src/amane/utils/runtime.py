"""Metadata runtime conversions. Internal values use HH:MM:SS; NFO is the minutes-only boundary."""

from __future__ import annotations

import math
import re

_CLOCK_RE = re.compile(r"^(?P<hours>\d+):(?P<minutes>\d{1,2}):(?P<seconds>\d{1,2})$")


def seconds_to_runtime(seconds: int | float | None) -> str | None:
    """Convert a source duration in seconds to canonical HH:MM:SS."""
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or not math.isfinite(seconds):
        return None
    total_seconds = math.floor(seconds + 0.5)
    if total_seconds <= 0:
        return None
    hours, remainder = divmod(total_seconds, 3600)
    minutes, seconds_part = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds_part:02d}"


def minutes_to_runtime(minutes: int | float | None) -> str | None:
    """Convert a source duration in minutes to canonical HH:MM:SS."""
    if isinstance(minutes, bool) or not isinstance(minutes, (int, float)) or not math.isfinite(minutes):
        return None
    return seconds_to_runtime(minutes * 60)


def normalize_runtime(value: str | None) -> str | None:
    """Normalize a full clock string without converting it through minutes."""
    if not isinstance(value, str):
        return None
    match = _CLOCK_RE.fullmatch(value.strip())
    if match is None:
        return None
    hours = int(match.group("hours"))
    minutes = int(match.group("minutes"))
    seconds = int(match.group("seconds"))
    if minutes > 59 or seconds > 59 or hours * 3600 + minutes * 60 + seconds <= 0:
        return None
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def runtime_to_minutes(value: str | None) -> int | None:
    """Convert HH:MM:SS to whole minutes using half-up rounding for NFO."""
    normalized = normalize_runtime(value)
    if normalized is None:
        return None
    hours, minutes, seconds = (int(part) for part in normalized.split(":"))
    total_seconds = hours * 3600 + minutes * 60 + seconds
    return (total_seconds + 30) // 60
