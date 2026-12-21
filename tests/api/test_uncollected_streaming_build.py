from __future__ import annotations

from pathlib import Path
from typing import Any, cast

import pytest
from httpx2 import AsyncClient

from amane.db.repository import Repository


@pytest.mark.parametrize(
    ("source", "number", "expected"),
    [
        ("10musume", "050620_01", "https://www.10musume.com/moviepages/050620_01/images/str.jpg"),
        ("1pondo", "112326_001", "https://www.1pondo.tv/moviepages/112326_001/images/str.jpg"),
        ("pacopacomama", "110726_100", "https://www.pacopacomama.com/moviepages/110726_100/images/l_hd.jpg"),
    ],
)
def test_streaming_tag_rows_build_poster_url_from_source_and_movie_id(
    source: str,
    number: str,
    expected: str,
) -> None:
    from amane.api.routes.uncollected_streaming import _normalize_streaming_rows

    rows = _normalize_streaming_rows(
        source,
        [
            {
                "MovieID": number,
                "ThumbUltra": "https://wrong.example/ultra.jpg",
                "ThumbHigh": "https://wrong.example/high.jpg",
                "ThumbMed": "https://wrong.example/med.jpg",
                "ThumbLow": "https://wrong.example/low.jpg",
            }
        ],
    )

    assert len(rows) == 1
    assert rows[0]["source"] == source
    assert rows[0]["number"] == number
    assert rows[0]["poster_url"] == expected


_SHARED_SCENES = [
    {
        "source": "10musume",
        "number": "123456_01",
        "delivery_date": "2026-12-01",
        "performers": ["演员甲"],
        "poster_url": "https://images.example/10musume.webp",
    },
    {
        "source": "1pondo",
        "number": "123456_001",
        "delivery_date": "2026-12-02",
        "performers": ["演员甲"],
        "poster_url": "https://images.example/1pondo.webp",
    },
    {
        "source": "pacopacomama",
        "number": "654321_001",
        "delivery_date": "2026-12-03",
        "performers": ["演员甲"],
        "poster_url": "https://images.example/pacopacomama.webp",
    },
]


async def _seed_shared_scenes(
    repo: Repository,
    data_dir: Path,
    *,
    suffix: str,
) -> dict[tuple[str, str], tuple[str, Path]]:
    existing: dict[tuple[str, str], tuple[str, Path]] = {}
    rows = []
    for scene in _SHARED_SCENES:
        filename = f"existing-{scene['source']}{suffix}"
        relative_path = Path("uncollected-scenes") / "streaming" / scene["source"] / "posters" / filename
        path = data_dir / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(f"old poster: {scene['source']}".encode())
        existing[(scene["source"], scene["number"])] = (relative_path.as_posix(), path)
        rows.append({**scene, "poster_path": relative_path.as_posix()})

    added = await repo.add_uncollected_streaming_scenes(rows)
    assert added == (3, 0, 0, 0, [])
    return existing


def _install_shared_search(monkeypatch) -> list[str]:
    from amane.api.routes import uncollected_streaming

    searched: list[str] = []

    async def fake_search(_runtime, source: str, performer: str, tag: str):
        assert performer == "演员甲"
        assert tag == ""
        searched.append(source)
        return [{**scene, "source": source} for scene in _SHARED_SCENES if scene["source"] == source]

    monkeypatch.setattr(uncollected_streaming, "_search_streaming_source", fake_search)
    return searched


@pytest.mark.asyncio(loop_scope="function")
async def test_shared_streaming_incremental_build_preserves_existing_posters(
    client: AsyncClient,
    app,
    repo: Repository,
    monkeypatch,
) -> None:
    data_dir = app.state.runtime.config.cold.data_dir
    existing = await _seed_shared_scenes(repo, data_dir, suffix=".jpg")
    searched = _install_shared_search(monkeypatch)

    async def unexpected_download(*_args, **_kwargs):
        pytest.fail("三站共用增量建档不应重新下载已有海报")

    monkeypatch.setattr(app.state.runtime.web_client, "download", unexpected_download)

    response = await client.post(
        "uncollected-streaming/build",
        json={
            "performer": "演员甲",
            "source": "10mu+1pon+paco",
            "build_mode": "incremental",
        },
    )

    assert response.status_code == 200
    assert response.json() == {
        "matched": 3,
        "added": 0,
        "updated": 0,
        "already_in_list": 3,
        "already_collected": 0,
        "unavailable": 0,
        "build_mode": "incremental",
    }
    assert set(searched) == {"10musume", "1pondo", "pacopacomama"}

    items, total = await repo.list_uncollected_streaming_scenes(
        offset=0,
        limit=30,
    )
    assert total == 3
    saved = {(item.source, item.number): item for item in items}
    assert set(saved) == set(existing)
    for key, (relative_path, path) in existing.items():
        assert saved[key].poster_path == relative_path
        assert path.is_file()
        assert path.read_bytes() == f"old poster: {key[0]}".encode()


@pytest.mark.asyncio(loop_scope="function")
async def test_incremental_build_does_not_download_cross_source_duplicate_poster(
    client: AsyncClient,
    repo: Repository,
    app,
    monkeypatch,
) -> None:
    data_dir = app.state.runtime.config.cold.data_dir
    old_relative = Path("uncollected-scenes/streaming/1pondo/posters/existing-1pondo.jpg")
    old_path = data_dir / old_relative
    old_path.parent.mkdir(parents=True, exist_ok=True)
    old_path.write_bytes(b"existing 1pondo poster")
    await repo.add_uncollected_streaming_scenes(
        [
            {
                "source": "1pondo",
                "number": "123456_001",
                "delivery_date": "2026-12-01",
                "performers": ["演员甲"],
                "poster_path": old_relative.as_posix(),
            }
        ]
    )

    from amane.api.routes import uncollected_streaming

    async def fake_search(_runtime, source: str, performer: str, tag: str):
        assert performer == "演员甲"
        assert tag == ""
        if source == "pacopacomama":
            return [
                {
                    "source": source,
                    "number": "123456_001",
                    "delivery_date": "2026-12-02",
                    "performers": ["演员甲"],
                    "poster_url": "https://images.example/pacopacomama.webp",
                }
            ]
        return []

    async def unexpected_download(*_args, **_kwargs):
        pytest.fail("全局番号已存在且已有海报时，增量建档不应再次下载")

    monkeypatch.setattr(uncollected_streaming, "_search_streaming_source", fake_search)
    monkeypatch.setattr(app.state.runtime.web_client, "download", unexpected_download)

    response = await client.post(
        "uncollected-streaming/build",
        json={
            "performer": "演员甲",
            "source": "10mu+1pon+paco",
            "build_mode": "incremental",
        },
    )

    assert response.status_code == 200
    items, total = await repo.list_uncollected_streaming_scenes(offset=0, limit=30)
    assert total == 1
    assert items[0].source == "1pondo"
    assert items[0].poster_path == old_relative.as_posix()
    assert old_path.read_bytes() == b"existing 1pondo poster"
    assert list((data_dir / "uncollected-scenes/streaming/pacopacomama/posters").glob("*")) == []


@pytest.mark.asyncio(loop_scope="function")
async def test_shared_streaming_full_build_replaces_posters_and_cleans_old_files(
    client: AsyncClient,
    app,
    repo: Repository,
    monkeypatch,
) -> None:
    data_dir = app.state.runtime.config.cold.data_dir
    existing = await _seed_shared_scenes(repo, data_dir, suffix=".jpg")
    searched = _install_shared_search(monkeypatch)
    downloaded_urls: list[str] = []
    webp_bytes = b"RIFF0000WEBPnew poster"

    async def fake_download(url: str, destination: Path, **_kwargs) -> bool:
        downloaded_urls.append(url)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(webp_bytes)
        return True

    monkeypatch.setattr(app.state.runtime.web_client, "download", fake_download)

    response = await client.post(
        "uncollected-streaming/build",
        json={
            "performer": "演员甲",
            "source": "10mu+1pon+paco",
            "build_mode": "full",
        },
    )

    assert response.status_code == 200
    assert response.json() == {
        "matched": 3,
        "added": 0,
        "updated": 3,
        "already_in_list": 3,
        "already_collected": 0,
        "unavailable": 0,
        "build_mode": "full",
    }
    assert set(searched) == {"10musume", "1pondo", "pacopacomama"}
    assert set(downloaded_urls) == {scene["poster_url"] for scene in _SHARED_SCENES}

    items, total = await repo.list_uncollected_streaming_scenes(
        offset=0,
        limit=30,
    )
    assert total == 3
    saved = {(item.source, item.number): item for item in items}
    assert set(saved) == set(existing)
    for key, (_old_relative_path, old_path) in existing.items():
        new_relative_path = saved[key].poster_path
        assert new_relative_path is not None
        assert new_relative_path.endswith(".webp")
        new_path = data_dir / new_relative_path
        assert new_path.is_file()
        assert new_path.read_bytes() == webp_bytes
        assert not old_path.exists()
        assert new_relative_path != _old_relative_path


_HEYZO_SCENE = {
    "source": "heyzo",
    "number": "HEYZO-1206",
    "delivery_date": "2020-01-02",
    "performers": ["旧演员"],
    "poster_url": "https://images.example/heyzo-1206.webp",
}


@pytest.mark.asyncio(loop_scope="function")
async def test_heyzo_incremental_build_adds_new_number_and_preserves_existing_record(
    client: AsyncClient,
    app,
    repo: Repository,
    monkeypatch,
) -> None:
    data_dir = app.state.runtime.config.cold.data_dir
    old_relative = Path("uncollected-scenes/streaming/heyzo/posters/old-heyzo.jpg")
    old_file = data_dir / old_relative
    old_file.parent.mkdir(parents=True, exist_ok=True)
    old_file.write_bytes(b"old HEYZO poster")

    seeded = await repo.add_uncollected_streaming_scenes(
        [
            {
                **_HEYZO_SCENE,
                "poster_path": old_relative.as_posix(),
            }
        ]
    )
    assert seeded == (1, 0, 0, 0, [])

    searched: list[tuple[str, str]] = []
    new_scene = {
        "source": "heyzo",
        "number": "HEYZO-1207",
        "delivery_date": "2026-12-07",
        "performers": ["新演员"],
        "poster_url": "https://images.example/heyzo-1207.webp",
    }

    async def fake_search(_runtime, performer: str, tag: str):
        searched.append((performer, tag))
        return [
            {**_HEYZO_SCENE, "delivery_date": "2026-12-08", "performers": ["更新演员"]},
            new_scene,
        ]

    downloaded: list[str] = []

    async def fake_download(url: str, destination: Path, **_kwargs) -> bool:
        downloaded.append(url)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(b"RIFF0000WEBPnew HEYZO poster")
        return True

    monkeypatch.setattr(
        "amane.api.routes.uncollected_streaming._search_heyzo_source",
        fake_search,
    )
    monkeypatch.setattr(app.state.runtime.web_client, "download", fake_download)

    response = await client.post(
        "uncollected-streaming/build",
        json={
            "performer": "HEYZO 演员",
            "source": "heyzo",
            "build_mode": "incremental",
        },
    )

    assert response.status_code == 200
    assert response.json() == {
        "matched": 2,
        "added": 1,
        "updated": 0,
        "already_in_list": 1,
        "already_collected": 0,
        "unavailable": 0,
        "build_mode": "incremental",
    }
    assert searched == [("HEYZO 演员", "")]
    # 增量模式不重抓已存在作品的封面，只为新作品下载封面。
    assert downloaded == [new_scene["poster_url"]]
    assert old_file.read_bytes() == b"old HEYZO poster"

    items, total = await repo.list_uncollected_streaming_scenes(
        offset=0,
        limit=30,
        source="heyzo",
    )
    assert total == 2
    saved = {item.number: item for item in items}
    assert saved["HEYZO-1206"].delivery_date == "2020-01-02"
    assert saved["HEYZO-1206"].performers == ["旧演员"]
    assert saved["HEYZO-1206"].poster_path == old_relative.as_posix()
    assert saved["HEYZO-1207"].delivery_date == "2026-12-07"
    assert saved["HEYZO-1207"].performers == ["新演员"]
    assert saved["HEYZO-1207"].poster_path is not None
    assert (data_dir / saved["HEYZO-1207"].poster_path).read_bytes() == b"RIFF0000WEBPnew HEYZO poster"


@pytest.mark.asyncio(loop_scope="function")
async def test_heyzo_full_build_updates_existing_record_and_replaces_poster(
    client: AsyncClient,
    app,
    repo: Repository,
    monkeypatch,
) -> None:
    data_dir = app.state.runtime.config.cold.data_dir
    old_relative = Path("uncollected-scenes/streaming/heyzo/posters/old-heyzo-full.jpg")
    old_file = data_dir / old_relative
    old_file.parent.mkdir(parents=True, exist_ok=True)
    old_file.write_bytes(b"old HEYZO full poster")

    seeded = await repo.add_uncollected_streaming_scenes(
        [
            {
                **_HEYZO_SCENE,
                "poster_path": old_relative.as_posix(),
            }
        ]
    )
    assert seeded == (1, 0, 0, 0, [])

    updated_scene = {
        "source": "heyzo",
        "number": "HEYZO-1206",
        "delivery_date": "2026-12-08",
        "performers": ["全量更新演员"],
        "poster_url": "https://images.example/heyzo-1206-new.webp",
    }

    async def fake_search(_runtime, performer: str, tag: str):
        assert performer == ""
        assert tag == "HEYZO TAG"
        return [updated_scene]

    downloaded: list[str] = []
    webp_bytes = b"RIFF0000WEBPupdated HEYZO poster"

    async def fake_download(url: str, destination: Path, **_kwargs) -> bool:
        downloaded.append(url)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(webp_bytes)
        return True

    monkeypatch.setattr(
        "amane.api.routes.uncollected_streaming._search_heyzo_source",
        fake_search,
    )
    monkeypatch.setattr(app.state.runtime.web_client, "download", fake_download)

    response = await client.post(
        "uncollected-streaming/build",
        json={
            "tag": "HEYZO TAG",
            "source": "heyzo",
            "build_mode": "full",
        },
    )

    assert response.status_code == 200
    assert response.json() == {
        "matched": 1,
        "added": 0,
        "updated": 1,
        "already_in_list": 1,
        "already_collected": 0,
        "unavailable": 0,
        "build_mode": "full",
    }
    assert downloaded == [updated_scene["poster_url"]]
    assert not old_file.exists()

    items, total = await repo.list_uncollected_streaming_scenes(
        offset=0,
        limit=30,
        source="heyzo",
    )
    assert total == 1
    saved = items[0]
    assert saved.number == "HEYZO-1206"
    assert saved.delivery_date == "2026-12-08"
    assert saved.performers == ["全量更新演员"]
    assert saved.poster_path is not None
    assert saved.poster_path.endswith(".webp")
    new_file = data_dir / saved.poster_path
    assert new_file.is_file()
    assert new_file.read_bytes() == webp_bytes


@pytest.mark.asyncio(loop_scope="function")
async def test_heyzo_build_does_not_reuse_another_source_poster(
    monkeypatch,
    tmp_path: Path,
) -> None:
    from amane.api.routes.uncollected_streaming import _download_streaming_posters

    foreign_relative = "uncollected-scenes/streaming/caribbeancom/posters/foreign.jpg"
    foreign_file = tmp_path / foreign_relative
    foreign_file.parent.mkdir(parents=True, exist_ok=True)
    foreign_file.write_bytes(b"Caribbeancom poster")
    downloaded: list[str] = []

    class FakeWebClient:
        async def download(self, url: str, destination: Path, **_kwargs) -> bool:
            downloaded.append(url)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(b"RIFF0000WEBPHEYZO poster")
            return True

    runtime = type(
        "Runtime",
        (),
        {
            "config": type(
                "Config",
                (),
                {"cold": type("Cold", (), {"data_dir": tmp_path})()},
            )(),
            "web_client": FakeWebClient(),
        },
    )()
    result = await _download_streaming_posters(
        [
            {
                "source": "heyzo",
                "number": "HEYZO-1206",
                "poster_url": "https://images.example/heyzo-1206.webp",
            }
        ],
        cast(Any, runtime),
        {("caribbeancom", "HEYZO-1206"): foreign_relative},
        full_update=False,
    )

    assert downloaded == ["https://images.example/heyzo-1206.webp"]
    assert result[0]["poster_path"] != foreign_relative
    assert foreign_file.read_bytes() == b"Caribbeancom poster"


def test_heyzo_movie_normalization_uses_heyzo_number_and_metadata_fields() -> None:
    from amane.api.routes.uncollected_streaming import _normalize_heyzo_movie

    result = _normalize_heyzo_movie(
        {
            "movie_id": "0039",
            "monthly_start_date": "2026-12-08",
            "actors": [
                {"actor_name": "演员甲"},
                {"actor_name": "演员乙"},
                {"actor_name": "演员甲"},
                {"actor_name": ""},
            ],
        }
    )

    assert result == {
        "source": "heyzo",
        "number": "HEYZO-0039",
        "delivery_date": "2026-12-08",
        "performers": ["演员甲", "演员乙"],
        "poster_url": "https://www.heyzo.com/contents/3000/0039/images/player_thumbnail.jpg",
    }


@pytest.mark.asyncio(loop_scope="function")
async def test_heyzo_build_skips_number_already_in_formal_library(
    client: AsyncClient,
    app,
    repo: Repository,
    monkeypatch,
) -> None:
    from amane.parsing import ContentType

    await repo.upsert_metadata(
        number="HEYZO-1208",
        content_type=ContentType.UNCENSORED,
        actors=[],
    )

    async def fake_search(_runtime, performer: str, tag: str):
        assert performer == "HEYZO 演员"
        assert tag == ""
        return [
            {
                "source": "heyzo",
                "number": "HEYZO-1208",
                "delivery_date": "2026-12-08",
                "performers": ["HEYZO 演员"],
                "poster_url": "https://images.example/heyzo-1208.webp",
            }
        ]

    monkeypatch.setattr(
        "amane.api.routes.uncollected_streaming._search_heyzo_source",
        fake_search,
    )

    async def unexpected_download(*_args, **_kwargs):
        pytest.fail("已进入正式片库的 HEYZO 作品不应下载或重新建档")

    monkeypatch.setattr(app.state.runtime.web_client, "download", unexpected_download)
    response = await client.post(
        "uncollected-streaming/build",
        json={
            "performer": "HEYZO 演员",
            "source": "heyzo",
            "build_mode": "incremental",
        },
    )

    assert response.status_code == 200
    assert response.json() == {
        "matched": 1,
        "added": 0,
        "updated": 0,
        "already_in_list": 0,
        "already_collected": 1,
        "unavailable": 0,
        "build_mode": "incremental",
    }
    items, total = await repo.list_uncollected_streaming_scenes(
        offset=0,
        limit=30,
        source="heyzo",
    )
    assert total == 0
    assert items == []


@pytest.mark.parametrize(
    ("html", "expected"),
    [
        ("<h1>アナル (361件)</h1><p>Page 1 / 13</p>", 361),
        ("<h1>カテゴリー（1,234件）</h1>", 1234),
    ],
)
def test_caribbeancom_total_count_parses_category_heading_count(html: str, expected: int) -> None:
    from amane.api.routes.uncollected_streaming import _caribbeancom_total_count

    assert _caribbeancom_total_count(html) == expected


def test_caribbeancom_tag_cards_do_not_require_channel_marker() -> None:
    from amane.api.routes.uncollected_streaming import _parse_caribbeancom_cards

    html = """
    <div class="entry" itemscope itemtype="http://schema.org/VideoObject">
      <div class="media-thum"><a href="/moviepages/031226-001/index.html"></a></div>
      <div class="entry-meta">
        <div class="meta-data">2026-03-12</div>
        <div class="meta-data">
          <a itemprop="actor"><span itemprop="name">演员甲</span></a>
        </div>
      </div>
    </div><!-- /.entry -->
    """
    parsed = _parse_caribbeancom_cards(html, require_caribbean_channel=False)
    assert parsed == [
        {
            "MovieID": "031226-001",
            "Release": "2026-03-12",
            "ActressesJa": ["演员甲"],
            "Poster": "https://www.caribbeancom.com/moviepages/031226-001/images/l_l.jpg",
        }
    ]
    assert _parse_caribbeancom_cards(html) == []
