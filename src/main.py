"""
main.py
-------
Command-line shell for the COMP3011 search tool.

Supported commands
==================
    build           Crawl quotes.toscrape.com and save the index.
    load            Load a previously built index from disk.
    print <word>    Show the inverted-index entry for one word.
    find <query>    Show pages matching one or more query words.
    help            Show this help.
    exit / quit     Leave the shell.

Run with:
    python -m src.main
or:
    python src/main.py

The tool keeps a single InvertedIndex in memory between commands so
that, after `build` or `load`, subsequent `print`/`find` queries are
instant.
"""

from __future__ import annotations

import logging
import shlex
import sys
from pathlib import Path

# Support both `python -m src.main` and `python src/main.py`.
if __package__ in (None, ""):
    # Executed as a script; add project root to sys.path so absolute
    # imports work the same as in the package case.
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from src.crawler import crawl_site
    from src.indexer import InvertedIndex
    from src.search import format_results, print_postings, search
else:
    from .crawler import crawl_site
    from .indexer import InvertedIndex
    from .search import format_results, print_postings, search


# Default location of the on-disk index. Kept under data/ so the
# repository layout described in the brief matches what the tool
# actually writes.
DEFAULT_INDEX_PATH = Path(__file__).resolve().parent.parent / "data" / "index.json"

HELP_TEXT = """\
Available commands:
  build               Crawl quotes.toscrape.com and build the index.
  load                Load the previously built index from disk.
  print <word>        Show inverted-index entry for <word>.
  find <query>        Find pages containing all words in <query>.
  rank <query>        Find pages, ranked by TF-IDF relevance.
  help                Show this help.
  exit, quit          Leave the shell.
"""


def _configure_logging(verbose: bool = False) -> None:
    """Configure root logging. Quiet by default so the prompt stays clean."""
    level = logging.INFO if verbose else logging.WARNING
    logging.basicConfig(
        level=level,
        format="[%(levelname)s] %(message)s",
    )


class Shell:
    """Stateful REPL holding the loaded index between commands."""

    def __init__(self, index_path: Path = DEFAULT_INDEX_PATH) -> None:
        self.index_path = index_path
        self.index: InvertedIndex | None = None

    # -- Command implementations ---------------------------------------------

    def cmd_build(self) -> str:
        """Crawl the site, build the index, and persist it."""
        print("Crawling quotes.toscrape.com (this may take a few minutes "
              "due to the 6-second politeness window)...")
        pages = crawl_site()
        if not pages:
            return "Crawl returned no pages; index not built."
        index = InvertedIndex()
        index.build_from_pages(pages)
        index.save(self.index_path)
        self.index = index
        return (
            f"Built index from {len(pages)} pages "
            f"({len(index.index)} unique terms). Saved to {self.index_path}."
        )

    def cmd_load(self) -> str:
        """Load the index from disk into memory."""
        if not self.index_path.exists():
            return (
                f"No index file at {self.index_path}. "
                f"Run 'build' first."
            )
        self.index = InvertedIndex.load(self.index_path)
        return (
            f"Loaded index from {self.index_path}: "
            f"{len(self.index.index)} terms, "
            f"{len(self.index.documents)} documents."
        )

    def cmd_print(self, args: list[str]) -> str:
        """Pretty-print the postings for one term."""
        if self.index is None:
            return "No index loaded. Run 'build' or 'load' first."
        if not args:
            return "Usage: print <word>"
        return print_postings(self.index, args[0])

    def cmd_find(self, args: list[str]) -> str:
        """Run a (possibly multi-word) query against the index."""
        if self.index is None:
            return "No index loaded. Run 'build' or 'load' first."
        if not args:
            return "Usage: find <word> [<word> ...]"
        query = " ".join(args)
        urls = search(self.index, query)
        return format_results(urls, query)
    
    def cmd_rank(self, args: list[str]) -> str:
        """Run a ranked query against the index using TF-IDF."""
        if self.index is None:
            return "No index loaded. Run 'build' or 'load' first."
        if not args:
            return "Usage: rank <word> [<word> ...]"
        query = " ".join(args)
        scored = self.index.find_ranked(query)
        if not scored:
            return f"No pages found matching '{query}'."
        lines = [f"Found {len(scored)} page(s) matching '{query}', ranked by TF-IDF:"]
        for url, score in scored:
            lines.append(f"  [{score:.4f}]  {url}")
        return "\n".join(lines)

    # -- Dispatcher -----------------------------------------------------------

    def dispatch(self, line: str) -> str | None:
        """Route a raw input line to the right command. Returns output text.

        Returns None for the special exit case so the REPL knows to
        terminate cleanly.
        """
        try:
            tokens = shlex.split(line)
        except ValueError as exc:
            return f"Could not parse command: {exc}"
        if not tokens:
            return ""

        command, *args = tokens
        command = command.lower()

        if command in ("exit", "quit"):
            return None
        if command == "help":
            return HELP_TEXT
        if command == "build":
            return self.cmd_build()
        if command == "load":
            return self.cmd_load()
        if command == "print":
            return self.cmd_print(args)
        if command == "find":
            return self.cmd_find(args)
        if command == "rank":
            return self.cmd_rank(args)
        return f"Unknown command: '{command}'. Type 'help' for available commands."

    def run(self) -> None:
        """Run the read-eval-print loop until exit/quit/EOF."""
        print("COMP3011 Search Tool. Type 'help' for commands, 'exit' to quit.")
        while True:
            try:
                line = input("> ")
            except (EOFError, KeyboardInterrupt):
                print()  # newline so the next shell prompt isn't on the same line
                break
            output = self.dispatch(line)
            if output is None:
                break
            if output:
                print(output)


def main() -> int:
    _configure_logging(verbose="--verbose" in sys.argv)
    Shell().run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
