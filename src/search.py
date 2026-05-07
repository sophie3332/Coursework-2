"""
search.py
---------
Search facade over the InvertedIndex.

This module is intentionally thin: most of the heavy lifting (term
intersection, posting lookup) happens inside InvertedIndex itself.
Keeping search as a separate module gives us a clean place to add
ranking, query expansion, or spell-correction in future without
bloating the indexer.

Currently provided
==================
- search(index, query): return URLs matching the query (boolean AND).
- print_postings(index, term): pretty-print one term's postings.
- format_results(urls, query): produce user-facing output for `find`.
"""

from __future__ import annotations

from .indexer import InvertedIndex, tokenize


def search(index: InvertedIndex, query: str) -> list[str]:
    """Run a query against the index. Returns sorted URL list.

    An empty or whitespace-only query returns an empty list rather
    than every page in the index — matching nothing is safer than
    matching everything.
    """
    if not query or not query.strip():
        return []
    return index.find(query)


def print_postings(index: InvertedIndex, term: str) -> str:
    """Return the formatted postings for a single term."""
    if not term or not term.strip():
        return "Usage: print <word>"
    # `print` is documented as taking a single word; if the user passes
    # several, we operate on the first to keep the contract clean.
    first = tokenize(term)
    if not first:
        return f"'{term}' is not a valid word."
    return index.format_postings(first[0])


def format_results(urls: list[str], query: str) -> str:
    """Render a `find` result as a string ready for printing."""
    if not urls:
        return f"No pages found matching '{query}'."
    header = (
        f"Found {len(urls)} page(s) matching '{query}':"
    )
    body = "\n".join(f"  {u}" for u in urls)
    return f"{header}\n{body}"
