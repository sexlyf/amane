"""Heyzo official movie-page crawler."""

from __future__ import annotations

import re
from urllib.parse import urljoin

from parsel import Selector

from ...enums import SiteName
from ...utils.dates import normalize_calendar_date
from ...utils.text import normalize_long_text
from ..base import Crawler, CrawlerProfile
from ..http import RequestError
from ..models import FetchOptions, MediaMetadata, SearchQuery, film_actors
from ..streaming import ActorIdentityStore, remember_actor_identities

_BASE_URL = "https://www.heyzo.com"
_NUMBER_RE = re.compile(r"^HEYZO-(?P<digits>\d{4})$", re.IGNORECASE)
_DETAIL_RE = re.compile(r"/movie/(?P<movie_id>\d+)/?(?:[?#].*)?$", re.IGNORECASE)
_ACTOR_LINK_RE = re.compile(r"/listpages/actor_(?P<actor_id>\d+)_\d+/?(?:[?#].*)?$", re.IGNORECASE)


def _number(value: str) -> str | None:
    match = _NUMBER_RE.fullmatch(value.strip())
    return f"HEYZO-{match.group('digits')}" if match else None


def _field_item(html: Selector, label: str) -> Selector | None:
    """从作品信息列表中按字段标签定位对应项目, 不依赖页面字段顺序."""
    for item in html.css(".Movie_item__5i6St"):
        if item.xpath("normalize-space(./span[1])").get() == label:
            return item
    return None


def _actor_identities_from_page(html_text: str) -> list[dict[str, str]]:
    """从演员页面及其关联作品区域提取出现的所有 HEYZO 演员链接."""
    html = Selector(text=html_text)
    identities: list[dict[str, str]] = []
    for anchor in html.xpath("//a[contains(concat(' ', normalize-space(@class), ' '), ' name ') and @href]"):
        href = anchor.attrib.get("href", "")
        match = _ACTOR_LINK_RE.search(href)
        if match is None:
            continue
        raw_name = anchor.xpath("string(.)").get() or ""
        name = re.sub(r"\s+", " ", raw_name).strip()
        identity = {"name": name, "id": match.group("actor_id")}
        if name and identity not in identities:
            identities.append(identity)
    return identities


def _detail(
    html_text: str,
    page_url: str,
) -> tuple[dict[str, object], list[str], str | None, list[dict[str, str]]]:
    html = Selector(text=html_text)

    title = html.xpath(
        'normalize-space((//*[contains(concat(" ",normalize-space(@class)," ")," Movie_movieInfo__P1QoM ")]//h1)[1])'
    ).get()

    # 简介只读取 Movie_memo 元素本身. 多个简介段落分别归一后仍保留段落间距;
    # 后面的 Movie_disclaimer 是独立元素, 不会被拼入剧情.
    memo_fragments = html.css(".Movie_memo__Oq_R5").getall()
    plot = normalize_long_text("\n".join(memo_fragments)) if memo_fragments else None

    actor_item = _field_item(html, "出演")
    actors: list[str] = []
    actor_identities: list[dict[str, str]] = []
    if actor_item is not None:
        for anchor in actor_item.xpath(".//a"):
            raw_name = anchor.xpath("string(.)").get() or ""
            name = re.sub(r"\s+", " ", raw_name).strip()
            if not name:
                continue
            actors.append(name)
            href = anchor.attrib.get("href", "")
            # HEYZO 演员链接使用 /listpages/actor_<ID>_<页码>，页码不属于演员 ID。
            identity_match = _ACTOR_LINK_RE.search(href)
            if identity_match:
                identity = {"name": name, "id": identity_match.group("actor_id")}
                if identity not in actor_identities:
                    actor_identities.append(identity)

    series_item = _field_item(html, "シリーズ")
    series = None
    if series_item is not None:
        series = re.sub(r"\s+", " ", series_item.xpath("string(.//a[1])").get() or "").strip() or None

    tag_item = _field_item(html, "タグ")
    tags: list[str] = []
    if tag_item is not None:
        for anchor in tag_item.css(".Movie_tags__5D_UT a"):
            raw_tag = anchor.xpath("string(.)").get() or ""
            tag = re.sub(r"\s+", " ", raw_tag).strip()
            if tag:
                tags.append(tag)

    release_item = _field_item(html, "配信日")
    release_text = ""
    if release_item is not None:
        release_text = "".join(
            part.strip() for part in release_item.xpath("./text() | ./span[2]//text()").getall() if part.strip()
        )
    release = normalize_calendar_date(release_text)

    # 封面地址由详情页 URL 中的作品数字 ID 直接拼接, 不依赖 og:image.
    movie_id = _DETAIL_RE.search(page_url)
    digits = str(int(movie_id.group("movie_id"))) if movie_id else None
    poster_url = (
        f"{_BASE_URL}/contents/3000/{digits}/images/player_thumbnail.jpg"
        if digits is not None
        else None
    )

    # 只以详情页图库中的缩略图条目数决定原图数量; 不读取缩略图 URL,
    # 不探测下一张编号, 也不混入播放器时间轴 capture 图片.
    gallery_count = len(html.css(".Movie_galleryContainer__LIKsj img"))
    gallery: list[str] = []
    if digits is not None:
        gallery = [
            urljoin(_BASE_URL, f"/contents/3000/{digits}/gallery/{index:03d}.jpg")
            for index in range(1, gallery_count + 1)
        ]

    metadata: dict[str, object] = {
        "title": title.strip() if title else None,
        "plot": plot,
        "actors": list(dict.fromkeys(actors)),
        "release": release,
        "series": series,
        "tags": list(dict.fromkeys(tags)),
    }
    return metadata, gallery, poster_url, actor_identities


class HeyzoCrawler(Crawler):
    def __init__(
        self,
        client,
        config=None,
        *,
        actor_identity_mappings: ActorIdentityStore | None = None,
    ):
        super().__init__(client=client, config=config)
        self._actor_identity_mappings = actor_identity_mappings

    @classmethod
    def profile(cls) -> CrawlerProfile:
        return CrawlerProfile(name=SiteName.HEYZO, base_url=_BASE_URL)

    async def _search(self, query: SearchQuery, options: FetchOptions | None = None) -> str | None:
        del options
        number = _number(query.number)
        if number is None:
            return None
        movie_id = int(number.removeprefix("HEYZO-"))
        return f"{self.base_url.rstrip('/')}/movie/{movie_id}"

    async def _scrape(self, url: str, options: FetchOptions | None = None) -> MediaMetadata | None:
        del options
        match = _DETAIL_RE.search(url)
        if match is None:
            return None
        movie_id = str(int(match.group("movie_id")))
        number = f"HEYZO-{int(movie_id):04d}"

        try:
            html_text = await self.client.get_html(url)
        except RequestError as exc:
            self.logger.warning("Heyzo 详情页访问失败", number=number, url=url, error=str(exc))
            return None

        data, gallery, poster, actor_identities = _detail(html_text, url)
        if self._actor_identity_mappings is not None:
            # 演员详情页中还会出现关联作品的演员卡片；只抓取一层，
            # 将这些演员身份一并补入 HEYZO 自己的映射表，不递归访问。
            actor_page_ids = list(dict.fromkeys(item["id"] for item in actor_identities))
            for actor_id in actor_page_ids:
                actor_url = f"{self.base_url}/listpages/actor_{actor_id}_1"
                try:
                    actor_html = await self.client.get_html(actor_url)
                except RequestError as exc:
                    self.logger.warning(
                        "Heyzo 演员页访问失败",
                        actor_id=actor_id,
                        url=actor_url,
                        error=str(exc),
                    )
                    continue
                for identity in _actor_identities_from_page(actor_html):
                    if identity not in actor_identities:
                        actor_identities.append(identity)
        remember_actor_identities(
            self._actor_identity_mappings,
            actor_identities,
            logger=self.logger,
            source=str(self.name),
        )
        title = data.get("title")
        if not isinstance(title, str) or not title:
            self.logger.warning("Heyzo 详情页缺少标题", number=number, url=url)
            return None

        actors = data.get("actors")
        tags = data.get("tags")
        plot = data.get("plot")
        release = data.get("release")
        series = data.get("series")
        actor_names = [name for name in actors if isinstance(name, str)] if isinstance(actors, list) else []
        tag_values = [tag for tag in tags if isinstance(tag, str)] if isinstance(tags, list) else []
        return MediaMetadata(
            number=number,
            title=title,
            plot=plot if isinstance(plot, str) else None,
            actors=film_actors(actor_names),
            release=release if isinstance(release, str) else None,
            series=series if isinstance(series, str) else None,
            studio="HEYZO",
            publisher="HEYZO",
            tags=tag_values,
            # 无码流媒体通用图片流程会把 cover_urls 同步为海报及原始海报;
            # Tokyo-Hot 的专属封面模式不在本来源内实现.
            cover_urls=[poster] if poster else [],
            extrafanart=gallery,
            source_url=url,
            external_id=movie_id,
        )
