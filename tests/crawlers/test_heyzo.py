from __future__ import annotations

import pytest

from amane.crawlers import registry
from amane.crawlers.models import SearchQuery
from amane.crawlers.sites.heyzo import HeyzoCrawler, _detail, _number
from amane.enums import SiteName

_HTML = """
<html>
<head>
  <meta property="og:image" content="https://cdn.example.invalid/wrong-cover.jpg">
</head>
<body>
  <div class="Movie_movieInfo__P1QoM">
    <h1>作品标题</h1>
    <p class="Movie_memo__Oq_R5">第一段说明<br>第二行</p>
    <p class="Movie_memo__Oq_R5">第二段说明</p>
    <div class="Movie_disclaimer__H6muq">这段网站说明不属于简介</div>
    <div class="Movie_item__5i6St">
      <span>出演</span>
      <span><a href="/listpages/actor_192_1">演员甲</a><a href="/listpages/actor_456_1">演员乙</a></span>
    </div>
    <div class="Movie_item__5i6St"><span>配信日</span>2016年7月6日</div>
    <div class="Movie_item__5i6St">
      <span>シリーズ</span>
      <span><a href="/series/1">系列甲</a></span>
    </div>
    <div class="Movie_item__5i6St">
      <span>タグ</span>
      <div class="Movie_tags__5D_UT"><a>标签甲</a><a>标签乙</a></div>
    </div>
  </div>
  <div class="Movie_galleryContainer__LIKsj">
    <div><button><img src="/thumbnail_001.jpg"></button></div>
    <div><button><img src="/thumbnail_002.jpg"></button></div>
    <div class="Movie_guestBlurredThumbnail__qQHB4">
      <button class="Movie_guestLockedThumbnail__9cpd9"><img src="/thumbnail_003.jpg"></button>
    </div>
  </div>
</body>
</html>
"""


def test_heyzo_registered_and_number_is_strict() -> None:
    assert registry.get(SiteName.HEYZO) is HeyzoCrawler
    assert _number("HEYZO-1206") == "HEYZO-1206"
    assert _number("heyzo-0119") == "HEYZO-0119"
    assert _number("HEYZO-119") is None
    assert _number("HEYZO-12060") is None
    assert _number("1206") is None


@pytest.mark.asyncio(loop_scope="function")
async def test_search_builds_direct_movie_url_and_normalizes_leading_zeroes() -> None:
    crawler = HeyzoCrawler(object())  # type: ignore[arg-type]
    assert await crawler._search(SearchQuery("HEYZO-1206")) == "https://www.heyzo.com/movie/1206"
    assert await crawler._search(SearchQuery("HEYZO-0119")) == "https://www.heyzo.com/movie/119"
    assert await crawler._search(SearchQuery("HEYZO-12060")) is None


def test_detail_keeps_plot_layout_and_separates_each_actor_and_tag() -> None:
    data, gallery, poster, identities = _detail(_HTML, "https://www.heyzo.com/movie/1206")

    assert data["title"] == "作品标题"
    assert data["plot"] == "第一段说明\n第二行\n\n第二段说明"
    assert "这段网站说明不属于简介" not in str(data["plot"])
    assert data["actors"] == ["演员甲", "演员乙"]
    assert identities == [
        {"name": "演员甲", "id": "192"},
        {"name": "演员乙", "id": "456"},
    ]
    assert data["tags"] == ["标签甲", "标签乙"]
    assert data["series"] == "系列甲"
    assert data["release"] == "2016-07-06"
    assert poster == "https://www.heyzo.com/contents/3000/1206/images/player_thumbnail.jpg"
    assert gallery == [
        "https://www.heyzo.com/contents/3000/1206/gallery/001.jpg",
        "https://www.heyzo.com/contents/3000/1206/gallery/002.jpg",
        "https://www.heyzo.com/contents/3000/1206/gallery/003.jpg",
    ]


class _FakeClient:
    def __init__(self) -> None:
        self.urls: list[str] = []

    async def get_html(self, url: str, **kwargs: object) -> str:
        self.urls.append(url)
        if url == "https://www.heyzo.com/movie/1206":
            return _HTML
        if url.startswith("https://www.heyzo.com/listpages/actor_"):
            return ""
        raise AssertionError(f"unexpected URL: {url}")


@pytest.mark.asyncio(loop_scope="function")
async def test_scrape_returns_single_cover_and_heyzo_company_fields(tmp_path) -> None:
    from amane.mappings.dmm_identity_store import IdentityMappingStore

    mappings = IdentityMappingStore(tmp_path, file_stem="heyzo_uncollected")
    crawler = HeyzoCrawler(
        _FakeClient(),  # type: ignore[arg-type]
        actor_identity_mappings=mappings,
    )
    result = await crawler._scrape("https://www.heyzo.com/movie/1206")

    assert result is not None
    assert result.number == "HEYZO-1206"
    assert result.title == "作品标题"
    assert result.studio == "HEYZO"
    assert result.publisher == "HEYZO"
    assert result.series == "系列甲"
    assert result.cover_urls == ["https://www.heyzo.com/contents/3000/1206/images/player_thumbnail.jpg"]
    assert result.poster_urls == []
    assert result.original_poster_urls is None
    assert len(result.extrafanart) == 3
    assert mappings.file.name == "heyzo_uncollected_mappings.json"
    assert mappings.list_entries("actors")["items"] == [
        {"name": "演员乙", "id": "456"},
        {"name": "演员甲", "id": "192"},
    ]
    assert "actor_identities" not in result.model_dump()


@pytest.mark.asyncio(loop_scope="function")
async def test_scrape_does_not_overwrite_existing_heyzo_mapping(tmp_path) -> None:
    from amane.mappings.dmm_identity_store import IdentityMappingStore

    mappings = IdentityMappingStore(tmp_path, file_stem="heyzo_uncollected")
    mappings.save("actors", "演员甲", ["999"])

    crawler = HeyzoCrawler(
        _FakeClient(),  # type: ignore[arg-type]
        actor_identity_mappings=mappings,
    )
    result = await crawler._scrape("https://www.heyzo.com/movie/1206")

    assert result is not None
    assert mappings.list_entries("actors")["items"] == [
        {"name": "演员乙", "id": "456"},
    ]
    conflicts = mappings.list_conflicts("actors")
    assert len(conflicts) == 1
    assert conflicts[0]["reason"] == "name"
    assert conflicts[0]["old"] == {"name": "演员甲", "id": "999"}
    assert conflicts[0]["new"] == {"name": "演员甲", "id": "192"}


def test_actor_page_extracts_other_actor_cards_and_ignores_page_number() -> None:
    from amane.crawlers.sites.heyzo import _actor_identities_from_page

    html = """
    <div class="MuiCardContent-root">
      <a class="MuiButtonBase-root name" href="/listpages/actor_407_1">櫻木梨乃</a>
      <a class="MuiButtonBase-root name" href="/listpages/actor_408_2">別の出演者</a>
      <a class="name" href="/listpages/actor_407_3">櫻木梨乃</a>
      <a class="pagination" href="/listpages/actor_999_2">2</a>
      <a href="/movie/1206">作品リンク</a>
    </div>
    """
    assert _actor_identities_from_page(html) == [
        {"name": "櫻木梨乃", "id": "407"},
        {"name": "別の出演者", "id": "408"},
    ]


@pytest.mark.asyncio(loop_scope="function")
async def test_scrape_adds_actor_identities_found_on_actor_pages(tmp_path) -> None:
    from amane.mappings.dmm_identity_store import IdentityMappingStore

    class ActorPageClient(_FakeClient):
        async def get_html(self, url: str, **kwargs: object) -> str:
            self.urls.append(url)
            if url == "https://www.heyzo.com/movie/1206":
                return _HTML
            if url.startswith("https://www.heyzo.com/listpages/actor_"):
                return """
                <div class="MuiCardContent-root">
                  <a class="name" href="/listpages/actor_407_1">櫻木梨乃</a>
                  <a class="name" href="/listpages/actor_408_2">別の出演者</a>
                </div>
                """
            raise AssertionError(f"unexpected URL: {url}")

    mappings = IdentityMappingStore(tmp_path, file_stem="heyzo_uncollected")
    client = ActorPageClient()
    crawler = HeyzoCrawler(client, actor_identity_mappings=mappings)  # type: ignore[arg-type]
    result = await crawler._scrape("https://www.heyzo.com/movie/1206")

    assert result is not None
    assert mappings.list_entries("actors")["items"] == [
        {"name": "別の出演者", "id": "408"},
        {"name": "櫻木梨乃", "id": "407"},
        {"name": "演员乙", "id": "456"},
        {"name": "演员甲", "id": "192"},
    ]
    assert client.urls == [
        "https://www.heyzo.com/movie/1206",
        "https://www.heyzo.com/listpages/actor_192_1",
        "https://www.heyzo.com/listpages/actor_456_1",
    ]
    assert "actor_identities" not in result.model_dump()
