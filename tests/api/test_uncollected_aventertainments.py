from __future__ import annotations

import pytest

from amane.api.routes.uncollected_aventertainments import (
    _actors_from_product_title,
    _page_numbers,
    _product_cards,
)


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
        [],
    )

    assert list(results) == ["HEY-222"]
    assert results["HEY-222"]["performers"] == ["天音りん", "臼井さと美", "咲乃柑菜"]
    assert (
        results["HEY-222"]["poster_url"]
        == "https://imgs02.aventertainments.com/archive/jacket_images/dvd1hey-222.webp"
    )


def test_product_card_applies_existing_number_mapping_rules_once() -> None:
    html = """
    <div class="single-slider-product">
      <div class="single-slider-product__image"><img src="/new/jacket_images/dvd1hey-222.webp"></div>
      <a class="product-title">Example title : 天音りん</a>
      <a href="/cart/add?item_no=DVD1HEY-222">Add</a>
    </div>
    """

    results = _product_cards(
        html,
        "https://www.aventertainments.com/dvd/dept?lang=2&cat=29&subcat=202",
        [r"HEY-(\d+)=>HEYZO-\1"],
    )

    assert list(results) == ["HEYZO-222"]


def test_product_title_ignores_repeated_cast_count_placeholders() -> None:
    assert _actors_from_product_title("Title : 総勢12名 総勢12名") == []
    assert _actors_from_product_title("Title：天音りん、総勢12名") == ["天音りん"]


def test_result_page_parser_discovers_linked_pages() -> None:
    html = """
    <div class="pagination">
      <a href="/dvd/dept?lang=2&amp;cat=29&amp;subcat=202&amp;page=2">2</a>
      <a onclick="JumpPage(3)">3</a>
    </div>
    """

    assert _page_numbers(html) == {1, 2, 3}



@pytest.mark.asyncio
async def test_result_page_fetch_follows_pagination_links_recursively() -> None:
    from urllib.parse import parse_qs, urlparse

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

    runtime = type(
        "Runtime",
        (),
        {
            "web_client": FakeWebClient(),
            "config": type(
                "Config",
                (),
                {"hot": type("Hot", (), {"scraping": type("Scraping", (), {"number_mapping_rules": []})()})()},
            )(),
        },
    )()

    results = await _fetch_result_pages(
        runtime,
        {"_path": "/dvd/dept", "lang": "2", "cat": "29", "subcat": "202"},
    )

    assert set(requested_pages) == {1, 2, 3, 4}
    assert set(results) == {"HEY-101", "HEY-102", "HEY-103", "HEY-104"}
