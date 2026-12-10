from typing import cast

from amane.crawlers.sites.avsox import AvsoxCrawler, _pick_movie_id


def test_pick_movie_id_rejects_different_dash_layout() -> None:
    movies = [
        {"movieFanHao": "0712250-01", "movieId": "wrong"},
        {"movieFanHao": "071225-001", "movieId": "right"},
    ]
    assert _pick_movie_id(cast(list[object], movies), "071225-001") == "right"


def test_pick_movie_id_keeps_undashed_compatibility() -> None:
    movies = [{"movieFanHao": "ABF355", "movieId": "same"}]
    assert _pick_movie_id(cast(list[object], movies), "ABF-355") == "same"


def test_avsox_profile_uses_current_domain() -> None:
    assert AvsoxCrawler.profile().base_url == "https://avsox.shop"
