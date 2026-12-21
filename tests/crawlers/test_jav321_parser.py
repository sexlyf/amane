"""Jav321 字段提取边界."""

import pytest
from parsel import Selector

from amane.crawlers.sites.jav321 import Jav321Crawler, _clean_url, _field_links, _field_text


def test_clean_url_collapses_duplicate_path_slashes_only() -> None:
    assert _clean_url("https://pics.dmm.co.jp//digital/video/a.jpg") == "https://pics.dmm.co.jp/digital/video/a.jpg"


def test_field_text_and_links_stop_at_next_label() -> None:
    html = Selector(
        text="""<div><b>品番</b>: ABC-123<br><b>メーカー</b><a>Studio A</a><br>
        <b>ジャンル</b><a>Drama</a><a>Romance</a><br><b>シリーズ</b><a>Series X</a></div>"""
    )
    assert _field_text(html, "品番") == "ABC-123"
    assert _field_links(html, "ジャンル") == ["Drama", "Romance"]


class _FakeClient:
    async def get_html(self, url: str) -> str:
        return """
        <script>var juicy_tags = ['a', 'img'];</script>
        <div class="row">
          <div class="col-md-7 col-md-offset-1 col-xs-12">
            <div class="panel panel-info">
              <div class="panel-heading"><h3>Test title</h3></div>
              <div class="panel-body">
                <div class="row">
                  <div class="col-md-3"><img src="poster.jpg"></div>
                  <div class="col-md-9"><b>品番</b>: ABC-123</div>
                </div>
                <div class="row">
                  <div class="col-md-12">
                    <video id="vjs_sample_player"></video>
                    <div id="video_overlay_sample">
                      <script src="//adserver.juicyads.com/js/jads.js"></script>
                      <ins id="542694"></ins>
                      <script>
                        (adsbyjuicy = window.adsbyjuicy || []).push({'adzone':542694});
                        var vjsSamplePlayer = videojs('vjs_sample_player');
                        vjsSamplePlayer.on("pause", function () {
                          $('#video_overlay_sample').show();
                        });
                        vjsSamplePlayer.on("play", function () {
                          $('#video_overlay_sample').hide();
                        });
                      </script>
                    </div>
                  </div>
                </div>
                <div class="row">
                  <div class="col-md-12">
                    <p>First line<br>Second line</p>
                    <script>window.playerReady = true;</script>
                    <p>Second paragraph</p>
                  </div>
                </div>
              </div>
            </div>
            <script async src="//adserver.juicyads.com/is/jads.js"></script>
            <ins id="593904" data-width="728" data-height="102"></ins>
            <script>(adsbyjuicy = window.adsbyjuicy || []).push({'adzone':593904});</script>
            <div class="panel panel-info">
              <div class="panel-body">
                <div class="row">
                  <div class="col-md-12">Unrelated panel text must not become plot</div>
                </div>
              </div>
            </div>
          </div>
        </div>
        """


@pytest.mark.asyncio
async def test_scrape_selects_plot_after_player_and_preserves_paragraphs() -> None:
    crawler = Jav321Crawler(_FakeClient())  # type: ignore[arg-type]

    result = await crawler._scrape("https://www.jav321.com/video/123")

    assert result is not None
    assert result.plot == "First line\nSecond line\n\nSecond paragraph"
    assert "adsbyjuicy" not in result.plot
    assert "vjsSamplePlayer" not in result.plot
    assert "Unrelated panel text" not in result.plot
