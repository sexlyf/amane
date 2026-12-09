from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast
from urllib.parse import parse_qs, urlparse

import pytest

from amane.api.routes.uncollected_aventertainments import (
    _actors_from_product_title,
    _product_cards,
    _total_pages,
)
from amane.parsing.number_mapping import NumberMappingRule, serialize_prefix_mapping_rule


def test_product_card_extracts_number_actors_and_original_poster_url() -> None:
    html = """
    <div class="single-slider-product grid-view-product">
      <div class="single-slider-product__image">
        <a href="/dvd/detail?pro=87393&amp;lang=2&amp;cat=29">
          <img src="https://imgs02.aventertainments.com/archive/jacket_images/dvd1hey-222.webp">
        </a>
      </div>
      <a class="product-title" href="/dvd/detail?pro=87393&amp;lang=2&amp;cat=29">
        Example title : 天音りん, 臼井さと美, 咲乃柑菜, 総勢12名 総勢12名
      </a>
      <a href="/cart/add?item_no=DVD1HEY-222">Add</a>
    </div>
    """

    results = _product_cards(
        html,
        "https://www.aventertainments.com/dvd/idoldetail?lang=2&cat=29&idol=test",
    )

    assert list(results) == ["HEY-222"]
    assert results["HEY-222"]["performers"] == ["天音りん", "臼井さと美", "咲乃柑菜"]
    assert (
        results["HEY-222"]["poster_url"] == "https://imgs02.aventertainments.com/archive/jacket_images/dvd1hey-222.webp"
    )


@pytest.mark.asyncio
async def test_result_page_applies_existing_number_mapping_rules_once() -> None:
    from amane.api.routes.uncollected_aventertainments import _fetch_result_pages

    html = """
    <div class="single-slider-product">
      <div class="single-slider-product__image"><img src="/new/jacket_images/dvd1hey-222.webp"></div>
      <a class="product-title">Example title : 天音りん</a>
      <a href="/cart/add?item_no=DVD1HEY-222">Add</a>
    </div>
    """

    class FakeWebClient:
        async def request(self, method, url, **kwargs):
            assert method == "GET"
            return type("Response", (), {"text": html})()

    runtime = SimpleNamespace(
        web_client=FakeWebClient(),
        config=SimpleNamespace(
            hot=SimpleNamespace(
                scraping=SimpleNamespace(
                    uncollected_number_mapping_rules=[
                        serialize_prefix_mapping_rule(
                            NumberMappingRule(local_prefix="HEYZO-", source_prefix="HEY-", number_width=3)
                        )
                    ]
                )
            )
        ),
    )

    results = await _fetch_result_pages(
        cast(Any, runtime),
        {"_path": "/dvd/dept", "lang": "2", "cat": "29", "subcat": "202"},
    )

    assert list(results) == ["HEYZO-222"]


def test_product_title_ignores_repeated_cast_count_placeholders() -> None:
    assert _actors_from_product_title("Title : 総勢12名 総勢12名") == []
    assert _actors_from_product_title("Title：天音りん、総勢12名") == ["天音りん"]


def test_result_page_parser_reads_actual_last_page() -> None:
    html = """
    <div class="pagination-rev">
      <ul class="pagination">
        <li class="active"><a href="#">1</a></li>
        <li><a href="dept?page=2">2</a></li>
        <li>...</li>
        <li><a href="dept?page=17">17</a></li>
      </ul>
    </div>
    <script>
      function JumpPage(TextValue) {
        if (parseInt(TextValue.value) > 17) return false;
      }
    </script>
    """

    assert _total_pages(html) == 17


@pytest.mark.asyncio
async def test_result_page_fetches_all_pages_through_reported_last_page() -> None:
    from amane.api.routes.uncollected_aventertainments import _fetch_result_pages

    requested_pages: list[int] = []

    def page_html(number: str, links: str = "") -> str:
        return f"""
        <div class="single-slider-product">
          <div class="single-slider-product__image">
            <img src="https://imgs02.aventertainments.com/new/jacket_images/dvd1hey-{number}.webp">
          </div>
          <p class="product-title">Title : 演员{number}</p>
          <a href="/cart/addcart?item_no=DVD1HEY-{number}&amp;qty=1">Add</a>
        </div>
        <div class="pagination-rev"><ul class="pagination">{links}</ul></div>
        """

    pages = {
        1: page_html("101", '<a href="/dvd/dept?page=2">2</a><a href="/dvd/dept?page=4">4</a>'),
        2: page_html("102", '<a href="/dvd/dept?page=3">3</a>'),
        3: page_html("103"),
        4: page_html("104"),
    }

    class FakeWebClient:
        async def request(self, method, url, **kwargs):
            assert method == "GET"
            page = int(parse_qs(urlparse(url).query).get("page", ["1"])[0])
            requested_pages.append(page)
            return type("Response", (), {"text": pages[page]})()

    runtime = SimpleNamespace(
        web_client=FakeWebClient(),
        config=SimpleNamespace(hot=SimpleNamespace(scraping=SimpleNamespace(uncollected_number_mapping_rules=[]))),
    )

    results = await _fetch_result_pages(
        cast(Any, runtime),
        {"_path": "/dvd/dept", "lang": "2", "cat": "29", "subcat": "202"},
    )

    assert set(requested_pages) == {1, 2, 3, 4}
    assert set(results) == {"HEY-101", "HEY-102", "HEY-103", "HEY-104"}


@pytest.mark.asyncio
async def test_result_page_fetch_has_no_100_page_cap() -> None:
    from amane.api.routes.uncollected_aventertainments import _fetch_result_pages

    requested_pages: list[int] = []
    html = """
    <div class="pagination-rev"><ul class="pagination">
      <li><a href="/dvd/dept?page=101">101</a></li>
    </ul></div>
    <script>if (parseInt(TextValue.value) > 101) return false;</script>
    """

    class FakeWebClient:
        async def request(self, method, url, **kwargs):
            requested_pages.append(int(parse_qs(urlparse(url).query)["page"][0]))
            return type("Response", (), {"text": html})()

    runtime = SimpleNamespace(
        web_client=FakeWebClient(),
        config=SimpleNamespace(hot=SimpleNamespace(scraping=SimpleNamespace(number_mapping_rules=[]))),
    )

    await _fetch_result_pages(
        cast(Any, runtime),
        {"_path": "/dvd/dept", "lang": "2", "cat": "29", "subcat": "202"},
    )

    assert requested_pages == list(range(1, 102))


@pytest.mark.asyncio
async def test_build_incremental_reuses_existing_poster_without_downloading(monkeypatch, tmp_path) -> None:
    from amane.api.routes.uncollected_aventertainments import (
        AventertainmentsBuildRequest,
        build_aventertainments_uncollected_scenes,
    )

    poster_path = "uncollected-scenes/aventertainments/posters/existing.webp"
    poster_file = tmp_path / poster_path
    poster_file.parent.mkdir(parents=True)
    poster_file.write_bytes(b"existing poster")
    saved_scenes: list[dict] = []

    async def fake_search(request, runtime):
        return {
            "HEY-222": {
                "number": "HEY-222",
                "performers": ["天音りん"],
                "poster_url": "https://imgs02.aventertainments.com/new/jacket_images/hey-222.webp",
            }
        }

    class FakeWebClient:
        async def download(self, *args, **kwargs):
            pytest.fail("增量建档不应重新下载已有海报")

    class FakeRepo:
        async def list_uncollected_aventertainments_numbers(self):
            return {"HEY-222"}

        async def list_collected_aventertainments_numbers(self, numbers):
            return set()

        async def list_uncollected_aventertainments_scenes(self, **kwargs):
            return ([SimpleNamespace(number="HEY-222", poster_path=poster_path)], 1)

        async def record_uncollected_scene_actor_build(self, actor_name, mode):
            return None

        async def add_uncollected_aventertainments_scenes(self, scenes, *, full_update):
            saved_scenes.extend(scenes)
            assert full_update is False
            return 0, 0, 1, 0, []

    monkeypatch.setattr(
        "amane.api.routes.uncollected_aventertainments._search_aventertainments",
        fake_search,
    )
    runtime = SimpleNamespace(
        config=SimpleNamespace(cold=SimpleNamespace(data_dir=tmp_path)),
        web_client=FakeWebClient(),
    )

    result = await build_aventertainments_uncollected_scenes(
        AventertainmentsBuildRequest(performer="天音りん", build_mode="incremental"),
        cast(Any, runtime),
        cast(Any, FakeRepo()),
    )

    assert result == {
        "matched": 1,
        "added": 0,
        "updated": 0,
        "already_in_list": 1,
        "already_collected": 0,
        "unavailable": 0,
        "build_mode": "incremental",
    }
    assert saved_scenes[0]["poster_path"] == poster_path
    assert poster_file.read_bytes() == b"existing poster"


@pytest.mark.asyncio
async def test_build_full_update_downloads_replacement_poster_and_cleans_old_file(monkeypatch, tmp_path) -> None:
    from amane.api.routes.uncollected_aventertainments import (
        AventertainmentsBuildRequest,
        build_aventertainments_uncollected_scenes,
    )

    old_path = "uncollected-scenes/aventertainments/posters/old-poster.webp"
    old_file = tmp_path / old_path
    old_file.parent.mkdir(parents=True)
    old_file.write_bytes(b"old poster")
    saved_scenes: list[dict] = []
    downloads: list[str] = []

    async def fake_search(request, runtime):
        return {
            "HEY-223": {
                "number": "HEY-223",
                "performers": ["臼井さと美"],
                "poster_url": "https://imgs02.aventertainments.com/new/jacket_images/hey-223.webp",
            }
        }

    class FakeWebClient:
        async def download(self, url, destination, **kwargs):
            downloads.append(url)
            destination.write_bytes(b"RIFF0000WEBPnew poster")
            return True

    class FakeRepo:
        async def list_uncollected_aventertainments_numbers(self):
            return {"HEY-223"}

        async def list_collected_aventertainments_numbers(self, numbers):
            return set()

        async def list_uncollected_aventertainments_scenes(self, **kwargs):
            return ([SimpleNamespace(number="HEY-223", poster_path=old_path)], 1)

        async def record_uncollected_scene_actor_build(self, actor_name, mode):
            return None

        async def add_uncollected_aventertainments_scenes(self, scenes, *, full_update):
            saved_scenes.extend(scenes)
            assert full_update is True
            return 0, 1, 1, 0, [old_path]

    monkeypatch.setattr(
        "amane.api.routes.uncollected_aventertainments._search_aventertainments",
        fake_search,
    )
    runtime = SimpleNamespace(
        config=SimpleNamespace(cold=SimpleNamespace(data_dir=tmp_path)),
        web_client=FakeWebClient(),
    )

    result = await build_aventertainments_uncollected_scenes(
        AventertainmentsBuildRequest(performer="臼井さと美", build_mode="full"),
        cast(Any, runtime),
        cast(Any, FakeRepo()),
    )

    new_path = saved_scenes[0]["poster_path"]
    new_file = tmp_path / new_path
    assert result["added"] == 0
    assert result["updated"] == 1
    assert result["already_in_list"] == 1
    assert result["unavailable"] == 0
    assert downloads == ["https://imgs02.aventertainments.com/new/jacket_images/hey-223.webp"]
    assert new_file.is_file()
    assert new_file.read_bytes() == b"RIFF0000WEBPnew poster"
    assert not old_file.exists()
