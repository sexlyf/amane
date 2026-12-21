from __future__ import annotations

import json
from typing import Any, cast

from amane.api.routes.uncollected_streaming import (
    _normalize_caribbeancom_rows,
    _normalize_delivery_date,
    _normalize_heyzo_movie,
    _normalize_streaming_rows,
    _parse_caribbeancom_cards,
    _parse_heyzo_page,
    _row_poster,
)


def test_delivery_date_normalization_preserves_date_only_values():
    assert _normalize_delivery_date("2025-05-06T00:00:00.000Z") == "2025-05-06"
    assert _normalize_delivery_date("2022-05-05") == "2022-05-05"
    assert _normalize_delivery_date("$D2025-05-06T00:00:00.000Z") == "2025-05-06"
    assert _normalize_delivery_date("not-a-date") == "not-a-date"


def test_streaming_scene_parser_keeps_site_and_distribution_date():
    row = {
        "MovieID": "123456_01",
        "Release": "2025-05-06T00:00:00.000Z",
        "Actor": "Actor A",
        "ActressesList": {"8130": "Actor A"},
        "ThumbHigh": "https://cdn.example.test/cover.jpg",
    }

    scenes = _normalize_streaming_rows("10musume", [row])

    assert len(scenes) == 1
    assert scenes[0]["source"] == "10musume"
    assert scenes[0]["number"] == "123456_01"
    assert scenes[0]["delivery_date"] == "2025-05-06"
    assert scenes[0]["performers"] == ["Actor A"]
    assert scenes[0]["actor_identities"] == [{"id": "8130", "name": "Actor A"}]
    assert scenes[0]["poster_url"] == "https://www.10musume.com/moviepages/123456_01/images/str.jpg"


def test_streaming_scene_parser_does_not_merge_site_namespaces():
    row = {
        "MovieID": "123456_001",
        "Release": "2022-05-05",
        "ActressesJa": ["Actor B"],
        "MovieThumb": ["//images.example.test/cover.webp"],
    }

    pondo = _normalize_streaming_rows("1pondo", [row])
    paco = _normalize_streaming_rows("pacopacomama", [row])

    assert pondo[0]["delivery_date"] == "2022-05-05"
    assert paco[0]["delivery_date"] == "2022-05-05"
    assert pondo[0]["source"] == "1pondo"
    assert paco[0]["source"] == "pacopacomama"
    assert pondo[0]["number"] == paco[0]["number"] == "123456_001"
    assert pondo[0]["poster_url"] == "https://www.1pondo.tv/moviepages/123456_001/images/str.jpg"
    assert paco[0]["poster_url"] == "https://www.pacopacomama.com/moviepages/123456_001/images/l_hd.jpg"


def test_relative_poster_url_is_resolved_against_its_own_site():
    assert (
        _row_poster({"MovieID": "123456_001", "ThumbHigh": "/images/cover.jpg"}, "pacopacomama")
        == "https://www.pacopacomama.com/moviepages/123456_001/images/l_hd.jpg"
    )


class _FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload


class _FakeWebClient:
    def __init__(self, payloads):
        self.payloads = iter(payloads)
        self.calls = []

    async def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        return _FakeResponse(next(self.payloads))


def test_actor_works_endpoint_is_shared_by_all_streaming_sources():
    import asyncio
    from types import SimpleNamespace

    from amane.api.routes.uncollected_streaming import _fetch_actor_rows

    bases = {
        "10musume": "https://www.10musume.com",
        "1pondo": "https://www.1pondo.tv",
        "pacopacomama": "https://www.pacopacomama.com",
    }
    for source, base in bases.items():
        client = _FakeWebClient([{"TotalRows": 2, "SplitSize": 50, "Rows": [{"MovieID": "123456_001"}]}])
        runtime = SimpleNamespace(web_client=client)

        rows = asyncio.run(_fetch_actor_rows(cast(Any, runtime), source, "9041"))

        assert rows == [{"MovieID": "123456_001"}]
        assert client.calls == [
            (
                "GET",
                f"{base}/dyn/phpauto/movie_lists/actresses/list_9041_0.json",
                {
                    "headers": {"Accept": "application/json", "Referer": f"{base}/"},
                    "source": source,
                },
            )
        ]


def test_actor_works_endpoint_uses_page_index_and_split_size():
    import asyncio
    from types import SimpleNamespace

    from amane.api.routes.uncollected_streaming import _fetch_actor_rows

    first_page = [{"MovieID": f"123456_{index:03d}"} for index in range(50)]
    second_page = [{"MovieID": "654321_001"}]
    client = _FakeWebClient(
        [
            {"TotalRows": 51, "SplitSize": 50, "Rows": first_page},
            {"TotalRows": 51, "SplitSize": 50, "Rows": second_page},
        ]
    )
    runtime = SimpleNamespace(web_client=client)

    rows = asyncio.run(_fetch_actor_rows(cast(Any, runtime), "10musume", "4591"))

    assert len(rows) == 51
    assert [call[1] for call in client.calls] == [
        "https://www.10musume.com/dyn/phpauto/movie_lists/actresses/list_4591_0.json",
        "https://www.10musume.com/dyn/phpauto/movie_lists/actresses/list_4591_1.json",
    ]


def test_caribbeancom_date_normalization_handles_iso_datetime():
    scenes = _normalize_caribbeancom_rows(
        [
            {
                "MovieID": "112826-001",
                "Release": "2025-05-06T00:00:00.000Z",
                "ActressesJa": ["演员甲"],
            }
        ]
    )
    assert scenes[0]["delivery_date"] == "2025-05-06"


def test_caribbeancom_actor_and_tag_cards_share_number_date_actor_and_poster_parser():
    html = """
    <div class="entry" itemscope itemtype="http://schema.org/VideoObject">
      <div class="tag-channel is-carib"></div>
      <div class="media-thum">
        <a href="/moviepages/112826-001/index.html">
          <img src="https://tarimages.caribbeancom.com/images/flash256x144/227445.jpg">
        </a>
      </div>
      <div class="entry-meta">
        <div class="meta-data">2026-11-28</div>
        <div class="meta-title"><a href="/moviepages/112826-001/index.html">Sample title</a></div>
        <div class="meta-data">
          <a itemprop="actor" href="/search_act/8837/1.html"><span itemprop="name">田中莉乃</span></a>
        </div>
      </div>
    </div><!-- /.entry -->
    """
    rows = _parse_caribbeancom_cards(html)
    assert rows == [
        {
            "MovieID": "112826-001",
            "Release": "2026-11-28",
            "ActressesJa": ["田中莉乃"],
            "Poster": "https://www.caribbeancom.com/moviepages/112826-001/images/l_l.jpg",
        }
    ]
    scenes = _normalize_caribbeancom_rows(rows)
    assert scenes[0]["source"] == "caribbeancom"
    assert scenes[0]["number"] == "112826-001"
    assert scenes[0]["delivery_date"] == "2026-11-28"
    assert scenes[0]["performers"] == ["田中莉乃"]
    assert scenes[0]["poster_url"] == "https://www.caribbeancom.com/moviepages/112826-001/images/l_l.jpg"


def test_heyzo_flight_parser_extracts_movie_fields_and_real_pagination():
    payload = {
        "pageNumber": 1,
        "totalCount": 79,
        "perPage": 30,
        "movies": [
            {
                "movie_id": "003851",
                "monthly_start_date": "2026-12-01",
                "actors": [{"actor_name": "演员甲"}, {"actor_name": "演员乙"}],
                "categories": [{"category_name": "TAG甲"}],
            }
        ],
    }
    flight_data = json.dumps(payload, ensure_ascii=False)
    html = f"<script>self.__next_f.push([1,{json.dumps(flight_data, ensure_ascii=False)}])</script>"

    movies, total, per_page, page_number = _parse_heyzo_page(html)
    scene = _normalize_heyzo_movie(movies[0])

    assert (total, per_page, page_number) == (79, 30, 1)
    assert scene == {
        "source": "heyzo",
        "number": "HEYZO-3851",
        "delivery_date": "2026-12-01",
        "performers": ["演员甲", "演员乙"],
        "poster_url": "https://www.heyzo.com/contents/3000/3851/images/player_thumbnail.jpg",
    }


def test_heyzo_movie_normalizer_preserves_four_digit_number_and_strips_react_date_prefix():
    scene = _normalize_heyzo_movie(
        {
            "movie_id": "000119",
            "monthly_start_date": "$D2026-11-19T00:00:00.000Z",
            "actors": [{"actor_name": "演员甲"}],
        }
    )

    assert scene is not None
    assert scene["number"] == "HEYZO-0119"
    assert scene["delivery_date"] == "2026-11-19"
    assert scene["poster_url"] == "https://www.heyzo.com/contents/3000/0119/images/player_thumbnail.jpg"


def test_heyzo_fetch_uses_total_count_and_per_page_for_pagination():
    import asyncio
    from types import SimpleNamespace

    from amane.api.routes.uncollected_streaming import _fetch_heyzo_pages

    def page_html(page, movie_id):
        payload = {
            "pageNumber": page,
            "totalCount": 31,
            "perPage": 30,
            "movies": [
                {
                    "movie_id": str(movie_id),
                    "monthly_start_date": "2026-12-01",
                    "actors": [{"actor_name": "演员甲"}],
                }
            ],
        }
        flight_data = json.dumps(payload, ensure_ascii=False)
        return f"<script>self.__next_f.push([1,{json.dumps(flight_data, ensure_ascii=False)}])</script>"

    class _TextResponse:
        def __init__(self, html):
            self.text = html

    class _TextClient:
        def __init__(self):
            self.calls = []

        async def request(self, method, url, **kwargs):
            self.calls.append((method, url, kwargs))
            page = 1 if url.endswith("_1") else 2
            return _TextResponse(page_html(page, 3850 + page))

    client = _TextClient()
    runtime = SimpleNamespace(web_client=client)

    rows = asyncio.run(_fetch_heyzo_pages(cast(Any, runtime), "actor", "1351"))

    assert [row["movie_id"] for row in rows] == ["3851", "3852"]
    assert [call[1] for call in client.calls] == [
        "https://www.heyzo.com/listpages/actor_1351_1",
        "https://www.heyzo.com/listpages/actor_1351_2",
    ]
    assert all(call[2]["headers"]["Accept"] == "text/html" for call in client.calls)
