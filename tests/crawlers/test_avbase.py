from __future__ import annotations

import pytest

from amane.crawlers.sites.avbase import build_metadata


def test_avbase_marks_only_real_thumbnail_as_original_poster() -> None:
    paired = build_metadata(
        {
            "work_id": "ABC-001",
            "products": [
                {"image_url": "https://example.com/cover.jpg", "thumbnail_url": "https://example.com/poster.jpg"}
            ],
        },
        url="https://www.avbase.net/works/ABC-001",
    )
    assert paired is not None
    assert paired.original_poster_urls == ["https://example.com/poster.jpg"]
    assert paired.double_page_poster_urls == ["https://example.com/poster.jpg"]
    assert paired.double_page_cover_urls == ["https://example.com/cover.jpg"]

    single = build_metadata(
        {
            "work_id": "ABC-002",
            "products": [{"image_url": "https://pics.dmm.co.jp/mono/movie/adult/abc002/abc002pl.jpg"}],
        },
        url="https://www.avbase.net/works/ABC-002",
    )
    assert single is not None
    assert single.poster_urls
    assert single.original_poster_urls == []
    assert single.double_page_poster_urls == []


class _FakeClient:
    def __init__(self, html: str) -> None:
        self.html = html

    async def get_html(self, url: str, *, cookies: object = None) -> str:
        return self.html


def _detail_html(plot: str = "<p>First line<br>Second line</p>") -> str:
    import json

    page_props = {"work": {"work_id": "SSNI-599", "products": []}}
    next_data = {"props": {"pageProps": page_props}}
    return f"""
    <script id="__NEXT_DATA__" type="application/json">{json.dumps(next_data)}</script>
    <section class="border-t border-border">
      <h2 class="text-xs">紹介文</h2>
      {plot}
    </section>
    <section><h2>コメント</h2><p>Must not become plot</p></section>
    """


@pytest.mark.asyncio
async def test_scrape_extracts_plot_from_introduction_section() -> None:
    from amane.crawlers.sites.avbase import AvbaseCrawler

    crawler = AvbaseCrawler(_FakeClient(_detail_html()))  # type: ignore[arg-type]

    result = await crawler._scrape("https://www.avbase.net/works/SSNI-599")

    assert result is not None
    assert result.plot == "First line\nSecond line"


@pytest.mark.asyncio
async def test_scrape_leaves_plot_empty_when_introduction_is_missing() -> None:
    from amane.crawlers.sites.avbase import AvbaseCrawler

    crawler = AvbaseCrawler(_FakeClient(_detail_html("<section><p>Other text</p></section>")))  # type: ignore[arg-type]

    result = await crawler._scrape("https://www.avbase.net/works/SSNI-599")

    assert result is not None
    assert result.plot is None
