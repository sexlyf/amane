import pytest

from amane.utils.runtime import minutes_to_runtime, normalize_runtime, runtime_to_minutes, seconds_to_runtime


@pytest.mark.parametrize(
    ("minutes", "expected"),
    [
        (240, "04:00:00"),
        (95, "01:35:00"),
        (1, "00:01:00"),
        (0, None),
        (-1, None),
        (None, None),
    ],
)
def test_minutes_to_runtime(minutes: int | None, expected: str | None) -> None:
    assert minutes_to_runtime(minutes) == expected


def test_seconds_to_runtime_preserves_seconds() -> None:
    assert seconds_to_runtime(15510) == "04:18:30"
    assert seconds_to_runtime(3672) == "01:01:12"


def test_normalize_runtime_keeps_complete_clock_value() -> None:
    assert normalize_runtime("04:18:32") == "04:18:32"
    assert normalize_runtime("4:18:32") == "04:18:32"
    assert normalize_runtime("00:45:00") == "00:45:00"
    assert normalize_runtime("01:60:00") is None
    assert normalize_runtime("not-a-clock") is None


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("04:00:00", 240),
        ("01:35:00", 95),
        ("01:35:29", 95),
        ("01:35:30", 96),
        ("00:00:00", None),
        ("bad", None),
    ],
)
def test_runtime_to_minutes_uses_half_up_rounding(value: str, expected: int | None) -> None:
    assert runtime_to_minutes(value) == expected
