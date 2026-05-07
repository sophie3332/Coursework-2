# COMP3011 Coursework 2 — Search Engine Tool

A small, self-contained search tool that crawls
[`quotes.toscrape.com`](https://quotes.toscrape.com/), builds an
**inverted index** of every word on every page, and answers
single- and multi-word queries from a command-line shell.

Built for the *Web Services and Web Data* (COMP3011) module at the
University of Leeds.

## Project overview

The tool is split into three small modules so that each part can be
tested in isolation:

| Module | Responsibility |
|---|---|
| `src/crawler.py` | Polite, breadth-first crawler restricted to a single host. Respects a 6-second politeness window and gracefully skips dead links, non-HTML pages, and timeouts. |
| `src/indexer.py` | Tokeniser, HTML-to-text extraction, and the `InvertedIndex` class. The index records, for every term, every document it appears in, with both a frequency count and a list of token positions. |
| `src/search.py` | Thin facade over the index — boolean-AND multi-word search and pretty-printed postings. |
| `src/main.py` | The interactive shell exposing `build`, `load`, `print`, and `find`. |

### How the index is structured

```text
inverted_index = {
    "good": {
        "https://quotes.toscrape.com/": {
            "frequency": 3,
            "positions": [12, 47, 89]
        },
        "https://quotes.toscrape.com/page/2/": { ... }
    },
    ...
}
```

Storing positions (not just frequencies) keeps the door open for
phrase queries and ranking algorithms such as TF-IDF. The whole
structure is JSON-serialisable, so persistence is a single
`json.dump`.

## Setup

Requires **Python 3.10+** (uses `X | Y` union syntax in type hints).

```bash
git clone <your-fork-url>
cd <repo>
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Usage

Start the shell:

```bash
python -m src.main
```

You should see:

```text
COMP3011 Search Tool. Type 'help' for commands, 'exit' to quit.
>
```

### The four required commands

#### `build` — crawl and index the site

```text
> build
Crawling quotes.toscrape.com (this may take a few minutes due to the
6-second politeness window)...
Built index from 50 pages (3284 unique terms). Saved to data/index.json.
```

The crawl is deliberately slow: the brief requires at least 6 seconds
between requests, so a full crawl of ~50 pages takes about 5 minutes.

#### `load` — restore the index from disk

```text
> load
Loaded index from data/index.json: 3284 terms, 50 documents.
```

#### `print <word>` — show one term's posting list

```text
> print nonsense
Inverted index for 'nonsense':
  https://quotes.toscrape.com/tag/humor/
    frequency: 1
    positions: [142]
```

If the word isn't in the index, you'll get a friendly message instead
of a stack trace.

#### `find <query>` — find pages containing a word *or* phrase

```text
> find indifference
Found 2 page(s) matching 'indifference':
  https://quotes.toscrape.com/page/4/
  https://quotes.toscrape.com/tag/love/

> find good friends
Found 1 page(s) matching 'good friends':
  https://quotes.toscrape.com/tag/friendship/
```

Multi-word queries use **boolean AND**: a page must contain *every*
word in the query to be returned. Search is case-insensitive
(`Good` == `good`), as the brief specifies.

### Other shell commands

| Command | Effect |
|---|---|
| `help` | Show the command list |
| `exit` / `quit` | Leave the shell (also `Ctrl-D`) |

## Testing

Run the full suite with coverage:

```bash
pytest --cov=src --cov-report=term-missing
```

The suite is organised by module:

* `tests/test_crawler.py` — uses a mocked `requests.Session` so it
  never hits the live site. Covers link extraction, normalisation,
  off-host link filtering, the politeness window, error handling for
  timeouts and 5xx responses, and the `max_pages` safety limit.
* `tests/test_indexer.py` — tokenisation edge cases, HTML text
  extraction (including `<script>`/`<style>` removal), index building
  with positions and frequencies, single- and multi-word queries,
  case-insensitivity, and JSON save/load round-trips.
* `tests/test_search.py` — the search facade plus end-to-end
  exercises of the `Shell` dispatcher (every command, including the
  empty/unknown/missing-argument paths).

### Testing strategy

We **never** call the network in tests. The crawler is the only piece
that talks to the outside world, and `requests.Session` is injected
through the `Crawler` constructor, so tests can swap in a `MagicMock`
that returns deterministic fake responses. This keeps the suite fast
(<1 second) and reliable.

Indexing, search, and persistence are pure functions of their inputs,
so they're tested directly with small fixtures and `tmp_path` for
disk roundtrips.

## Project layout

```text
.
├── data/
│   └── index.json          # Compiled index (after running `build`)
├── src/
│   ├── __init__.py
│   ├── crawler.py
│   ├── indexer.py
│   ├── search.py
│   └── main.py
├── tests/
│   ├── __init__.py
│   ├── test_crawler.py
│   ├── test_indexer.py
│   └── test_search.py
├── conftest.py             # Pytest path setup
├── requirements.txt
├── README.md
└── .gitignore
```

## Design notes & trade-offs

* **Why JSON, not pickle?** Pickle is faster and smaller, but JSON is
  human-inspectable, language-agnostic, and safe to load from
  untrusted sources. For an index of this size (a few MB) the
  performance difference is negligible.
* **Why a dict-of-dicts inverted index?** O(1) term lookup, trivial
  JSON serialisation, and easy to read by eye when debugging. A
  flatter posting-list representation would be more memory-efficient
  for very large corpora, but ~50 pages doesn't motivate the extra
  complexity.
* **Why store positions?** The brief asks for "frequency, position,
  etc.", and positions enable phrase queries and proximity ranking
  later without re-crawling.
* **Why breadth-first?** The site is small and densely interlinked, so
  BFS gets us to every page just as fast as DFS while keeping
  shallower (more important) pages first in the queue.

## Dependencies

| Package | Purpose |
|---|---|
| `requests` | HTTP client |
| `beautifulsoup4` | HTML parsing & text extraction |
| `pytest` | Test runner |
| `pytest-cov` | Coverage reporting |

Install with `pip install -r requirements.txt`.
