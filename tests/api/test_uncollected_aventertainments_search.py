from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

import pytest
from fastapi import HTTPException

from amane.parsing.number_mapping import NumberMappingRule, serialize_prefix_mapping_rule

from amane.api.routes.uncollected_aventertainments import (
    AventertainmentsBuildRequest,
    _fetch_result_pages,
    _product_cards,
    _search_aventertainments,
)

from amane.parsing.number_mapping import NumberMappingRule, serialize_prefix_mapping_rule


@pytest.mark.asyncio
async def test_aventertainments_search_rejects_mixed_actor_and_tag() -> None:
    request = AventertainmentsBuildRequest(performer="椎名みゆ", tag="中文标签")

    with pytest.raises(HTTPException) as error:
        await _search_aventertainments(request, cast(Any, SimpleNamespace()))

    assert error.value.status_code == 422
    assert error.value.detail == "无码DVD模式下禁止演员和TAG混合检索，请选择任一一个建档。"


@pytest.mark.asyncio
async def test_aventertainments_actor_search_uses_actor_name_directly(monkeypatch) -> None:
    captured: list[dict[str, str]] = []

    async def fake_fetch(runtime, params):
        captured.append(params)
        return {"HEY-222": {"number": "HEY-222", "performers": ["椎名みゆ"], "poster_url": None}}

    monkeypatch.setattr(
        "amane.api.routes.uncollected_aventertainments._fetch_result_pages",
        fake_fetch,
    )
    results = await _search_aventertainments(
        AventertainmentsBuildRequest(performer="椎名みゆ"),
        cast(Any, SimpleNamespace()),
    )

    assert captured == [{"_path": "/dvd/idoldetail", "lang": "2", "cat": "29", "idol": "椎名みゆ"}]
    assert list(results) == ["HEY-222"]


@pytest.mark.asyncio
async def test_aventertainments_tag_search_uses_all_mapped_ids(monkeypatch) -> None:
    captured: list[dict[str, str]] = []

    class MappingStore:
        def get_tag_ids(self, name: str) -> list[str]:
            assert name == "中文标签"
            return ["202", "203"]

    async def fake_fetch(runtime, params):
        captured.append(params)
        identifier = params["subcat"]
        number = "HEY-222" if identifier == "202" else "HEY-333"
        return {number: {"number": number, "performers": [], "poster_url": None}}

    monkeypatch.setattr(
        "amane.api.routes.uncollected_aventertainments._mapping_store",
        lambda runtime: MappingStore(),
    )
    monkeypatch.setattr(
        "amane.api.routes.uncollected_aventertainments._fetch_result_pages",
        fake_fetch,
    )

    results = await _search_aventertainments(
        AventertainmentsBuildRequest(tag="中文标签"),
        cast(Any, SimpleNamespace()),
    )

    assert captured == [
        {"_path": "/dvd/dept", "lang": "2", "cat": "29", "subcat": "202"},
        {"_path": "/dvd/dept", "lang": "2", "cat": "29", "subcat": "203"},
    ]
    assert list(results) == ["HEY-222", "HEY-333"]


@pytest.mark.asyncio
async def test_aventertainments_search_rejects_multiple_tags() -> None:
    request = AventertainmentsBuildRequest(tag="中文标签一，中文标签二")

    with pytest.raises(HTTPException) as error:
        await _search_aventertainments(request, cast(Any, SimpleNamespace()))

    assert error.value.status_code == 422
    assert error.value.detail == "无码DVD模式下不支持多TAG建档"


def test_aventertainments_product_numbers_come_from_image_filenames() -> None:
    html = """
    <div class="single-slider-product">
      <a href="/cart/add?item_no=DVD1WRONG-999&amp;pro=111">
        <div class="single-slider-product__image">
          <img src="/archive/jacket_images/dvd1pt-02.webp">
        </div>
      </a>
      <p class="product-title">PT-02: 演员甲</p>
    </div>
    <div class="single-slider-product">
      <a href="/dvd/detail?pro=222">
        <div class="single-slider-product__image">
          <img src="https://imgs02.aventertainments.com/archive/jacket_images/dvd1red098.webp">
        </div>
      </a>
      <p class="product-title">RED098: 演员乙</p>
      <p class="product-price"><span class="text-discontinue">在庫切れです</span></p>
    </div>
    """
    results = _product_cards(html, "https://www.aventertainments.com/dvd/idoldetail")

    assert set(results) == {"PT-02", "RED098"}
    assert results["PT-02"]["poster_url"] == ("https://www.aventertainments.com/archive/jacket_images/dvd1pt-02.webp")
    assert results["RED098"]["poster_url"] == (
        "https://imgs02.aventertainments.com/archive/jacket_images/dvd1red098.webp"
    )


def test_aventertainments_product_cards_deduplicate_source_numbers_before_mapping() -> None:
    html = """
    <div class="single-slider-product">
      <img src="/archive/jacket_images/dvd1red106.webp">
      <p class="product-title">RED106: 演员甲</p>
    </div>
    <div class="single-slider-product">
      <img src="/archive/jacket_images/dvd1red106.webp">
      <p class="product-title">RED106: 演员乙</p>
    </div>
    """
    results = _product_cards(html, "https://www.aventertainments.com/dvd/idoldetail")

    assert list(results) == ["RED106"]
    assert results["RED106"]["performers"] == ["演员甲", "演员乙"]


@pytest.mark.asyncio
async def test_aventertainments_fetch_maps_after_source_dedup_and_merges_variants() -> None:
    html = """
    <div class="single-slider-product">
      <img src="/archive/jacket_images/dvd1red106.webp">
      <p class="product-title">RED106: 演员甲</p>
    </div>
    <div class="single-slider-product">
      <img src="/archive/jacket_images/dvd1red106.webp">
      <p class="product-title">RED106: 演员乙</p>
    </div>
    <div class="single-slider-product">
      <img src="/archive/jacket_images/dvd1red-106.webp">
      <p class="product-title">RED-106: 演员丙</p>
    </div>
    """

    class FakeWebClient:
        async def request(self, *args, **kwargs):
            return SimpleNamespace(text=html)

    runtime = SimpleNamespace(
        web_client=FakeWebClient(),
        config=SimpleNamespace(
            hot=SimpleNamespace(
                scraping=SimpleNamespace(
                    number_mapping_rules=[
                        serialize_prefix_mapping_rule(
                            NumberMappingRule(local_prefix="RED", source_prefix="WRONG-", number_width=3)
                        )
                    ],
                    uncollected_number_mapping_rules=[
                        serialize_prefix_mapping_rule(
                            NumberMappingRule(local_prefix="RED-", source_prefix="RED", number_width=3)
                        )
                    ],
                )
            )
        ),
    )

    results = await _fetch_result_pages(cast(Any, runtime), {"_path": "/dvd/idoldetail"})

    assert list(results) == ["RED-106"]
    assert results["RED-106"]["performers"] == ["演员甲", "演员乙", "演员丙"]
