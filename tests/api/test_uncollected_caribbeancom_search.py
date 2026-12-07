from __future__ import annotations

import pytest

from amane.api.routes import uncollected_streaming


def test_caribbeancom_actor_search_path_uses_euc_jp_encoding() -> None:
    assert (
        uncollected_streaming._caribbeancom_actor_search_path("塚本明日香", 1)
        == "/search/%C4%CD%CB%DC%CC%C0%C6%FC%B9%E1/1.html"
    )


@pytest.mark.asyncio
async def test_caribbeancom_actor_search_uses_name_without_actor_mapping(monkeypatch) -> None:
    requested_paths: list[str] = []

    async def fake_fetch(_runtime, path_for_page):
        requested_paths.append(path_for_page(1))
        return []

    monkeypatch.setattr(
        uncollected_streaming,
        "_fetch_caribbeancom_pages",
        fake_fetch,
    )

    result = await uncollected_streaming._search_caribbeancom_source(
        runtime=object(),
        performer="塚本明日香",
        tag="",
    )

    assert result == []
    assert requested_paths == [
        "/search/%C4%CD%CB%DC%CC%C0%C6%FC%B9%E1/1.html"
    ]


@pytest.mark.asyncio
async def test_caribbeancom_tag_search_keeps_existing_url_format(monkeypatch) -> None:
    requested_paths: list[str] = []

    async def fake_fetch(_runtime, path_for_page):
        requested_paths.append(path_for_page(1))
        return []

    monkeypatch.setattr(
        uncollected_streaming,
        "_fetch_caribbeancom_pages",
        fake_fetch,
    )

    result = await uncollected_streaming._search_caribbeancom_source(
        runtime=object(),
        performer="",
        tag="熟女",
    )

    assert result == []
    assert requested_paths == ["/listpages/%E7%86%9F%E5%A5%B31.htm"]


def _caribbeancom_result_page(total: int, numbers: list[str]) -> str:
    cards = "".join(
        f'<div class="entry"><a href="/moviepages/{number}/index.html">Movie</a><!-- /.entry -->'
        for number in numbers
    )
    return f"<h1>検索結果 ({total:,}件)</h1>{cards}"


@pytest.mark.asyncio
async def test_caribbeancom_fetches_only_one_page_when_total_fits_first_page() -> None:
    requested_urls: list[str] = []

    class FakeWebClient:
        async def request(self, _method, url, **_kwargs):
            requested_urls.append(url)
            numbers = [f"100000-{index:03d}" for index in range(1, 21)]
            return type(
                "Response",
                (),
                {"text": _caribbeancom_result_page(20, numbers)},
            )()

    runtime = type("Runtime", (), {"web_client": FakeWebClient()})()
    rows = await uncollected_streaming._fetch_caribbeancom_pages(
        runtime,
        lambda page: f"/search/test/{page}.html",
    )

    assert len(rows) == 20
    assert requested_urls == [
        "https://www.caribbeancom.com/search/test/1.html"
    ]


@pytest.mark.asyncio
async def test_caribbeancom_fetches_page_count_calculated_from_total_and_page_capacity() -> None:
    requested_urls: list[str] = []
    first_page_numbers = [f"100000-{index:03d}" for index in range(1, 31)]
    second_page_numbers = ["200000-001"]

    class FakeWebClient:
        async def request(self, _method, url, **_kwargs):
            requested_urls.append(url)
            if url.endswith("/1.html"):
                html = _caribbeancom_result_page(31, first_page_numbers)
            else:
                html = _caribbeancom_result_page(31, second_page_numbers)
            return type("Response", (), {"text": html})()

    runtime = type("Runtime", (), {"web_client": FakeWebClient()})()
    rows = await uncollected_streaming._fetch_caribbeancom_pages(
        runtime,
        lambda page: f"/search/test/{page}.html",
    )

    assert len(rows) == 31
    assert requested_urls == [
        "https://www.caribbeancom.com/search/test/1.html",
        "https://www.caribbeancom.com/search/test/2.html",
    ]


def test_caribbeancom_total_count_parses_thousands_separator() -> None:
    assert uncollected_streaming._caribbeancom_total_count(
        "<h1>検索結果 (1,234件)</h1>"
    ) == 1234
