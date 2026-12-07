from __future__ import annotations

from amane.api.routes.uncollected_streaming import _normalize_streaming_rows, _row_poster


def test_streaming_scene_parser_keeps_site_and_distribution_date():
    row = {
        "MovieID": "123456_01",
        "Release": "2026-12-01",
        "Actor": "Actor A",
        "ActressesList": {"8130": "Actor A"},
        "ThumbHigh": "https://cdn.example.test/cover.jpg",
    }

    scenes = _normalize_streaming_rows("10musume", [row])

    assert len(scenes) == 1
    assert scenes[0]["source"] == "10musume"
    assert scenes[0]["number"] == "123456_01"
    assert scenes[0]["delivery_date"] == "2026-12-01"
    assert scenes[0]["performers"] == ["Actor A"]
    assert scenes[0]["actor_identities"] == [{"id": "8130", "name": "Actor A"}]
    assert scenes[0]["poster_url"] == "https://cdn.example.test/cover.jpg"


def test_streaming_scene_parser_does_not_merge_site_namespaces():
    row = {
        "MovieID": "123456_001",
        "Release": "2026-11-30",
        "ActressesJa": ["Actor B"],
        "MovieThumb": ["//images.example.test/cover.webp"],
    }

    pondo = _normalize_streaming_rows("1pondo", [row])
    paco = _normalize_streaming_rows("pacopacomama", [row])

    assert pondo[0]["source"] == "1pondo"
    assert paco[0]["source"] == "pacopacomama"
    assert pondo[0]["number"] == paco[0]["number"] == "123456_001"
    assert pondo[0]["poster_url"] == "https://images.example.test/cover.webp"
    assert paco[0]["poster_url"] == "https://images.example.test/cover.webp"


def test_relative_poster_url_is_resolved_against_its_own_site():
    assert (
        _row_poster({"ThumbHigh": "/images/cover.jpg"}, "pacopacomama")
        == "https://www.pacopacomama.com/images/cover.jpg"
    )
