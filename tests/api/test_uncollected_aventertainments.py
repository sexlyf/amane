from __future__ import annotations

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
