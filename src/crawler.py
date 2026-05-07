"""
crawler.py
----------
Web crawler for quotes.toscrape.com.

Responsibilities
================
- Discover and download every reachable page on the target site.
- Respect a politeness window (>= 6 seconds between requests) so we
  do not hammer the server.
- Handle network errors gracefully (timeouts, 5xx responses, etc.).
- Return a list of (url, html) pairs for the indexer to consume.

Design notes
============
We use a breadth-first traversal with a frontier (queue) and a visited
set. Only links that stay on the same host are followed. Fragments
(#section) and query strings are normalised away so /page/2/ and
/page/2/#top are not treated as different pages.
"""

from __future__ import annotations

import logging
import time
from collections import deque
from typing import Iterable
from urllib.parse import urldefrag, urljoin, urlparse

import requests
from bs4 import BeautifulSoup

# --- Configuration -----------------------------------------------------------

DEFAULT_SEED_URL = "https://quotes.toscrape.com/"
POLITENESS_SECONDS = 6  # Required by the coursework brief.
REQUEST_TIMEOUT = 15  # Seconds before a single request is abandoned.
USER_AGENT = (
    "COMP3011-Coursework-Crawler/1.0 "
    "(educational use; respects robots.txt politeness)"
)

logger = logging.getLogger(__name__)


# --- Helpers -----------------------------------------------------------------

def _normalise(url: str) -> str:
    """Strip fragments and trailing whitespace from a URL.

    We keep query strings because some sites use them for pagination,
    although quotes.toscrape.com uses path-based pagination.
    """
    url, _frag = urldefrag(url.strip())
    return url


def _same_host(url: str, host: str) -> bool:
    """Return True if `url`'s host matches `host` (ignoring scheme)."""
    try:
        return urlparse(url).netloc == host
    except ValueError:
        # urlparse can raise on extremely malformed URLs; treat as off-site.
        return False


def _extract_links(html: str, base_url: str) -> list[str]:
    """Return all absolute hrefs found in <a> tags inside `html`."""
    soup = BeautifulSoup(html, "html.parser")
    links: list[str] = []
    for anchor in soup.find_all("a", href=True):
        href = anchor["href"]
        # Skip mailto:, javascript:, tel: etc. urljoin would happily
        # produce something but it would not be a real page.
        if href.startswith(("mailto:", "javascript:", "tel:", "#")):
            continue
        absolute = urljoin(base_url, href)
        links.append(_normalise(absolute))
    return links


# --- Crawler -----------------------------------------------------------------

class Crawler:
    """A polite breadth-first crawler restricted to a single host."""

    def __init__(
        self,
        seed_url: str = DEFAULT_SEED_URL,
        politeness_seconds: float = POLITENESS_SECONDS,
        timeout: int = REQUEST_TIMEOUT,
        max_pages: int | None = None,
        session: requests.Session | None = None,
    ) -> None:
        self.seed_url = _normalise(seed_url)
        self.host = urlparse(self.seed_url).netloc
        self.politeness_seconds = politeness_seconds
        self.timeout = timeout
        # max_pages is an optional safety cap. None == no cap.
        self.max_pages = max_pages
        # Allow callers (e.g. tests) to inject a session/mock.
        self.session = session or requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT})
        # Time of the last successful request, for politeness throttling.
        self._last_request_time: float = 0.0

    def _wait_politely(self) -> None:
        """Sleep so requests are at least `politeness_seconds` apart."""
        elapsed = time.time() - self._last_request_time
        if elapsed < self.politeness_seconds:
            time.sleep(self.politeness_seconds - elapsed)

    def _fetch(self, url: str) -> str | None:
        """Download `url` and return its HTML, or None on failure.

        Returns None for non-2xx responses, network errors, or non-HTML
        content. We deliberately swallow exceptions and log them so a
        single broken link cannot abort the whole crawl.
        """
        self._wait_politely()
        try:
            response = self.session.get(url, timeout=self.timeout)
            self._last_request_time = time.time()
        except requests.RequestException as exc:
            logger.warning("Request failed for %s: %s", url, exc)
            self._last_request_time = time.time()
            return None

        if response.status_code != 200:
            logger.info("Skipping %s (status %s)", url, response.status_code)
            return None

        content_type = response.headers.get("Content-Type", "")
        if "html" not in content_type.lower():
            logger.info("Skipping non-HTML %s (%s)", url, content_type)
            return None

        return response.text

    def crawl(self) -> list[tuple[str, str]]:
        """Crawl the site starting at the seed URL.

        Returns
        -------
        list of (url, html) tuples in the order pages were discovered.
        """
        visited: set[str] = set()
        frontier: deque[str] = deque([self.seed_url])
        results: list[tuple[str, str]] = []

        while frontier:
            url = frontier.popleft()
            if url in visited:
                continue
            visited.add(url)

            if self.max_pages is not None and len(results) >= self.max_pages:
                logger.info("Hit max_pages limit (%d); stopping.", self.max_pages)
                break

            logger.info("Fetching %s", url)
            html = self._fetch(url)
            if html is None:
                continue

            results.append((url, html))

            # Discover and queue new links on the same host.
            for link in _extract_links(html, url):
                if link in visited:
                    continue
                if not _same_host(link, self.host):
                    continue
                frontier.append(link)

        logger.info("Crawl finished: %d pages fetched.", len(results))
        return results


# --- Convenience function ----------------------------------------------------

def crawl_site(
    seed_url: str = DEFAULT_SEED_URL,
    politeness_seconds: float = POLITENESS_SECONDS,
    max_pages: int | None = None,
) -> list[tuple[str, str]]:
    """Module-level helper so callers don't have to instantiate Crawler."""
    crawler = Crawler(
        seed_url=seed_url,
        politeness_seconds=politeness_seconds,
        max_pages=max_pages,
    )
    return crawler.crawl()
