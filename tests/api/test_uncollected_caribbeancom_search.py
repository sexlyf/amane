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
    assert requested_paths == ["/listpages/%E熟女1.htm".replace("%E熟女", "%E7%86%9F%E5%A5%B3")]
