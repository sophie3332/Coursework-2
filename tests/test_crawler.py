"""Tests for the crawler module.

These tests never touch the real network. We mock requests.Session so
we can:
  - control exactly which pages exist,
  - verify the politeness window,
  - check error handling for timeouts and bad status codes,
  - confirm we don't follow off-site links.
"""

from __future__ import annotations

import time
from unittest.mock import MagicMock, patch

import pytest
import requests

from src.crawler import (
    POLITENESS_SECONDS,
    Crawler,
    _extract_links,
    _normalise,
    _same_host,
    crawl_site,
)


# ---------------------------------------------------------------------------
# Helpers for building fake HTTP responses.
# ---------------------------------------------------------------------------


def _make_response(text: str, status: int = 200, content_type: str = "text/html"):
    """Build a MagicMock that quacks like a requests.Response."""
    response = MagicMock()
    response.status_code = status
    response.text = text
    response.headers = {"Content-Type": content_type}
    return response


def _make_session(url_to_response: dict):
    """Build a fake Session whose .get returns from url_to_response."""
    session = MagicMock(spec=requests.Session)
    session.headers = {}

    def fake_get(url, **_kwargs):
        if url in url_to_response:
            value = url_to_response[url]
            if isinstance(value, Exception):
                raise value
            return value
        # Anything we didn't seed = 404.
        return _make_response("", status=404)

    session.get.side_effect = fake_get
    return session


# ---------------------------------------------------------------------------
# Pure-function helpers.
# ---------------------------------------------------------------------------


class TestNormalise:
    def test_strips_fragment(self):
        assert _normalise("https://x.com/page#top") == "https://x.com/page"

    def test_strips_whitespace(self):
        assert _normalise("  https://x.com/  ") == "https://x.com/"

    def test_no_fragment_unchanged(self):
        assert _normalise("https://x.com/page") == "https://x.com/page"


class TestSameHost:
    def test_same_host(self):
        assert _same_host("https://quotes.toscrape.com/page/2/", "quotes.toscrape.com")

    def test_different_host(self):
        assert not _same_host("https://other.com/page", "quotes.toscrape.com")

    def test_malformed_url(self):
        # urlparse is forgiving, but we still want a bool back.
        assert isinstance(_same_host("not a url", "quotes.toscrape.com"), bool)


class TestExtractLinks:
    def test_finds_relative_links(self):
        html = """
            <html><body>
                <a href="/page/2/">next</a>
                <a href="/author/Albert-Einstein/">author</a>
            </body></html>
        """
        links = _extract_links(html, "https://quotes.toscrape.com/")
        assert "https://quotes.toscrape.com/page/2/" in links
        assert "https://quotes.toscrape.com/author/Albert-Einstein/" in links

    def test_resolves_absolute_links(self):
        html = '<a href="https://other.com/foo">x</a>'
        links = _extract_links(html, "https://quotes.toscrape.com/")
        assert links == ["https://other.com/foo"]

    def test_skips_non_http_schemes(self):
        html = """
            <a href="mailto:a@b.com">mail</a>
            <a href="javascript:void(0)">js</a>
            <a href="tel:+44">tel</a>
            <a href="#section">anchor</a>
            <a href="/page/2/">real</a>
        """
        links = _extract_links(html, "https://quotes.toscrape.com/")
        assert links == ["https://quotes.toscrape.com/page/2/"]

    def test_strips_fragments(self):
        html = '<a href="/page/2/#top">x</a>'
        links = _extract_links(html, "https://quotes.toscrape.com/")
        assert links == ["https://quotes.toscrape.com/page/2/"]


# ---------------------------------------------------------------------------
# Crawler behaviour.
# ---------------------------------------------------------------------------


class TestCrawler:
    def test_crawls_seed_only_when_no_links(self):
        session = _make_session({
            "https://quotes.toscrape.com/": _make_response(
                "<html><body>no links here</body></html>"
            ),
        })
        crawler = Crawler(politeness_seconds=0, session=session)
        results = crawler.crawl()
        assert len(results) == 1
        assert results[0][0] == "https://quotes.toscrape.com/"

    def test_follows_internal_links(self):
        session = _make_session({
            "https://quotes.toscrape.com/": _make_response(
                '<a href="/page/2/">next</a>'
            ),
            "https://quotes.toscrape.com/page/2/": _make_response(
                "<html>page 2 content</html>"
            ),
        })
        crawler = Crawler(politeness_seconds=0, session=session)
        urls = [u for u, _ in crawler.crawl()]
        assert "https://quotes.toscrape.com/" in urls
        assert "https://quotes.toscrape.com/page/2/" in urls

    def test_does_not_follow_external_links(self):
        session = _make_session({
            "https://quotes.toscrape.com/": _make_response(
                '<a href="https://evil.com/x">bad</a>'
            ),
        })
        crawler = Crawler(politeness_seconds=0, session=session)
        urls = [u for u, _ in crawler.crawl()]
        assert "https://evil.com/x" not in urls
        assert len(urls) == 1

    def test_does_not_revisit(self):
        # Two pages link to each other; we should still fetch each once.
        session = _make_session({
            "https://quotes.toscrape.com/": _make_response(
                '<a href="/page/2/">x</a>'
            ),
            "https://quotes.toscrape.com/page/2/": _make_response(
                '<a href="/">x</a>'
            ),
        })
        crawler = Crawler(politeness_seconds=0, session=session)
        urls = [u for u, _ in crawler.crawl()]
        assert sorted(urls) == [
            "https://quotes.toscrape.com/",
            "https://quotes.toscrape.com/page/2/",
        ]

    def test_skips_non_html(self):
        session = _make_session({
            "https://quotes.toscrape.com/": _make_response(
                "binary data", content_type="application/octet-stream"
            ),
        })
        crawler = Crawler(politeness_seconds=0, session=session)
        assert crawler.crawl() == []

    def test_skips_non_200(self):
        session = _make_session({
            "https://quotes.toscrape.com/": _make_response("oops", status=500),
        })
        crawler = Crawler(politeness_seconds=0, session=session)
        assert crawler.crawl() == []

    def test_handles_request_exception(self):
        session = _make_session({
            "https://quotes.toscrape.com/": requests.Timeout("boom"),
        })
        crawler = Crawler(politeness_seconds=0, session=session)
        # The crawler should not propagate the exception; it should
        # simply return no pages.
        assert crawler.crawl() == []

    def test_max_pages_limit(self):
        session = _make_session({
            "https://quotes.toscrape.com/": _make_response(
                '<a href="/a/">a</a><a href="/b/">b</a>'
            ),
            "https://quotes.toscrape.com/a/": _make_response("a"),
            "https://quotes.toscrape.com/b/": _make_response("b"),
        })
        crawler = Crawler(politeness_seconds=0, max_pages=2, session=session)
        results = crawler.crawl()
        assert len(results) == 2

    def test_politeness_window_is_observed(self):
        """Successive requests must be at least POLITENESS_SECONDS apart."""
        session = _make_session({
            "https://quotes.toscrape.com/": _make_response(
                '<a href="/p/">x</a>'
            ),
            "https://quotes.toscrape.com/p/": _make_response("p"),
        })
        # Use a small (but non-zero) window so the test is fast but the
        # behaviour is real.
        crawler = Crawler(politeness_seconds=0.2, session=session)
        start = time.monotonic()
        crawler.crawl()
        elapsed = time.monotonic() - start
        # 2 fetches => one mandatory >=0.2s gap.
        assert elapsed >= 0.2

    def test_default_politeness_is_at_least_six_seconds(self):
        """The brief mandates >= 6 seconds between requests."""
        # We test the constant rather than the live behaviour so the
        # test suite stays fast.
        assert POLITENESS_SECONDS >= 6


# ---------------------------------------------------------------------------
# Module-level helper.
# ---------------------------------------------------------------------------


class TestCrawlSiteHelper:
    def test_helper_constructs_and_runs_crawler(self):
        with patch("src.crawler.Crawler") as MockCrawler:
            instance = MockCrawler.return_value
            instance.crawl.return_value = [("u", "h")]
            assert crawl_site(max_pages=3) == [("u", "h")]
            MockCrawler.assert_called_once()
            instance.crawl.assert_called_once()
