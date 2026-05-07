"""
indexer.py
----------
Inverted-index construction and persistence.

Index structure
===============
The inverted index maps each lowercased word (a "term") to a posting
list. Each posting records, for one document:

    - the document's URL
    - how many times the term appears in that document (frequency)
    - the positions at which it appears (token offsets)

Conceptually:

    inverted_index = {
        "good": {
            "https://quotes.toscrape.com/": {
                "frequency": 3,
                "positions": [12, 47, 89],
            },
            "https://quotes.toscrape.com/page/2/": { ... },
        },
        ...
    }

We also keep a small `documents` map (url -> token_count) so that
downstream code can compute things like document length without having
to re-tokenise. This lays the foundation for ranking algorithms such
as TF-IDF if ever extended.

Why a dict-of-dicts and not, say, a list of (term, doc, freq) tuples?

- O(1) lookup by term (the print/find commands are read-heavy).
- Easy JSON serialisation for the build/load commands.
- Straightforward to inspect by hand when debugging.

Tokenisation
============
The tokeniser is intentionally simple: lowercase, then split on
non-alphanumeric characters. This treats "don't" as two tokens ("don"
and "t"), which is a known limitation. It is fine for the brief
because the assessed words ("nonsense", "indifference", "good",
"friends") are all plain alphabetic.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Iterable

from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

# A "word character" run. Matches Unicode letters and digits so that
# (for example) accented characters in author names survive.
_TOKEN_RE = re.compile(r"\w+", flags=re.UNICODE)


# --- Tokenisation ------------------------------------------------------------

def tokenize(text: str) -> list[str]:
    """Lowercase `text` and split into a list of word tokens.

    >>> tokenize("Good friends, good books!")
    ['good', 'friends', 'good', 'books']
    """
    return _TOKEN_RE.findall(text.lower())


def extract_text(html: str) -> str:
    """Strip HTML tags and return the page's visible text.

    BeautifulSoup's `get_text` with a separator preserves word
    boundaries that would otherwise be lost when adjacent tags are
    removed (e.g. "<b>good</b><i>friends</i>" -> "good friends" rather
    than "goodfriends").
    """
    soup = BeautifulSoup(html, "html.parser")
    # Remove script and style content; they are never user-visible.
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    return soup.get_text(separator=" ")


# --- Index -------------------------------------------------------------------

class InvertedIndex:
    """An in-memory inverted index with JSON persistence."""

    def __init__(self) -> None:
        # term -> { url -> {"frequency": int, "positions": list[int]} }
        self.index: dict[str, dict[str, dict]] = {}
        # url -> token_count, for document statistics.
        self.documents: dict[str, int] = {}

    # -- Building -------------------------------------------------------------

    def add_document(self, url: str, html: str) -> None:
        """Tokenise `html` and add every term occurrence to the index."""
        text = extract_text(html)
        tokens = tokenize(text)
        self.documents[url] = len(tokens)

        for position, token in enumerate(tokens):
            postings = self.index.setdefault(token, {})
            entry = postings.setdefault(
                url, {"frequency": 0, "positions": []}
            )
            entry["frequency"] += 1
            entry["positions"].append(position)

    def build_from_pages(self, pages: Iterable[tuple[str, str]]) -> None:
        """Index a sequence of (url, html) pairs from the crawler."""
        for url, html in pages:
            logger.info("Indexing %s", url)
            self.add_document(url, html)
        logger.info(
            "Index built: %d unique terms across %d documents.",
            len(self.index),
            len(self.documents),
        )

    # -- Querying -------------------------------------------------------------

    def postings(self, term: str) -> dict[str, dict] | None:
        """Return the postings for `term` (case-insensitive), or None."""
        return self.index.get(term.lower())

    def documents_containing(self, term: str) -> set[str]:
        """Return the set of URLs that contain `term`."""
        postings = self.postings(term)
        return set(postings.keys()) if postings else set()

    def find(self, query: str) -> list[str]:
        """Return URLs containing every word in `query` (AND semantics).

        Multi-word queries are intersected: only documents containing
        all query terms are returned. The result is sorted for stable,
        reproducible output.
        """
        terms = tokenize(query)
        if not terms:
            return []

        # Start with the smallest posting list to make intersection
        # cheap. This is a classic IR optimisation.
        result_sets = [self.documents_containing(t) for t in terms]
        if any(not s for s in result_sets):
            return []
        result_sets.sort(key=len)
        common = result_sets[0]
        for other in result_sets[1:]:
            common = common & other
            if not common:
                return []
        return sorted(common)

    # -- Persistence ----------------------------------------------------------
# -- Ranking --------------------------------------------------------------

    def tfidf_score(self, term: str, url: str) -> float:
        """Compute TF-IDF for a single (term, url) pair.

        TF  = (raw frequency) / (document length in tokens)
        IDF = log(N / df) where N is total documents and df is the
              number of documents containing the term.
        """
        import math
        postings = self.postings(term)
        if not postings or url not in postings:
            return 0.0
        doc_length = self.documents.get(url, 0)
        if doc_length == 0:
            return 0.0
        tf = postings[url]["frequency"] / doc_length
        idf = math.log(len(self.documents) / len(postings))
        return tf * idf

    def find_ranked(self, query: str) -> list[tuple[str, float]]:
        """Like `find`, but returns (url, score) pairs sorted by score.

        The score for a multi-word query is the sum of the per-term
        TF-IDF scores. Higher = more relevant.
        """
        terms = tokenize(query)
        if not terms:
            return []
        urls = self.find(query)
        scored = [
            (url, sum(self.tfidf_score(t, url) for t in terms))
            for url in urls
        ]
        scored.sort(key=lambda pair: pair[1], reverse=True)
        return scored

    def save(self, path: str | Path) -> None:
        """Write the index to disk as JSON."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"index": self.index, "documents": self.documents}
        with path.open("w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
        logger.info("Index saved to %s", path)

    @classmethod
    def load(cls, path: str | Path) -> "InvertedIndex":
        """Load an index previously written by `save`."""
        path = Path(path)
        with path.open("r", encoding="utf-8") as fh:
            payload = json.load(fh)
        instance = cls()
        instance.index = payload.get("index", {})
        instance.documents = payload.get("documents", {})
        logger.info(
            "Index loaded from %s: %d terms, %d documents.",
            path,
            len(instance.index),
            len(instance.documents),
        )
        return instance

    # -- Pretty-printing ------------------------------------------------------

    def format_postings(self, term: str) -> str:
        """Return a human-readable string of the postings for `term`."""
        postings = self.postings(term)
        if not postings:
            return f"'{term}' is not in the index."
        lines = [f"Inverted index for '{term.lower()}':"]
        for url, stats in sorted(postings.items()):
            positions = stats["positions"]
            lines.append(
                f"  {url}\n"
                f"    frequency: {stats['frequency']}\n"
                f"    positions: {positions}"
            )
        return "\n".join(lines)
