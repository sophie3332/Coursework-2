"""Tests for the search facade and the Shell command dispatcher."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from src.indexer import InvertedIndex
from src.main import Shell
from src.search import format_results, print_postings, search


# ---------------------------------------------------------------------------
# Functional helpers.
# ---------------------------------------------------------------------------


@pytest.fixture
def idx():
    """Small index with overlapping vocabulary for query tests."""
    i = InvertedIndex()
    i.add_document("https://x/1", "good friends and good times")
    i.add_document("https://x/2", "indifference is dangerous")
    i.add_document("https://x/3", "good company makes good travel")
    return i


class TestSearchFunction:
    def test_returns_matching_urls(self, idx):
        urls = search(idx, "indifference")
        assert urls == ["https://x/2"]

    def test_multi_word_intersection(self, idx):
        urls = search(idx, "good friends")
        assert urls == ["https://x/1"]

    def test_empty_query(self, idx):
        assert search(idx, "") == []

    def test_whitespace_query(self, idx):
        assert search(idx, "   \t ") == []

    def test_no_results_returns_empty_list(self, idx):
        assert search(idx, "octopus") == []


class TestPrintPostings:
    def test_known_term_pretty_print(self, idx):
        out = print_postings(idx, "indifference")
        assert "indifference" in out
        assert "https://x/2" in out

    def test_unknown_term_message(self, idx):
        out = print_postings(idx, "octopus")
        assert "not in the index" in out

    def test_empty_term(self, idx):
        out = print_postings(idx, "")
        assert "Usage" in out


class TestFormatResults:
    def test_formats_with_results(self):
        out = format_results(["a", "b"], "good")
        assert "Found 2" in out
        assert "  a" in out
        assert "  b" in out

    def test_formats_no_results(self):
        out = format_results([], "octopus")
        assert "No pages found" in out


# ---------------------------------------------------------------------------
# Shell dispatcher.
# ---------------------------------------------------------------------------


class TestShell:
    def test_help_command(self, tmp_path):
        shell = Shell(index_path=tmp_path / "index.json")
        out = shell.dispatch("help")
        assert "build" in out
        assert "find" in out

    def test_unknown_command(self, tmp_path):
        shell = Shell(index_path=tmp_path / "index.json")
        out = shell.dispatch("flibble")
        assert "Unknown command" in out

    def test_blank_line(self, tmp_path):
        shell = Shell(index_path=tmp_path / "index.json")
        assert shell.dispatch("") == ""

    def test_exit_returns_none(self, tmp_path):
        shell = Shell(index_path=tmp_path / "index.json")
        assert shell.dispatch("exit") is None
        assert shell.dispatch("quit") is None

    def test_print_without_index(self, tmp_path):
        shell = Shell(index_path=tmp_path / "index.json")
        out = shell.dispatch("print good")
        assert "No index loaded" in out

    def test_find_without_index(self, tmp_path):
        shell = Shell(index_path=tmp_path / "index.json")
        out = shell.dispatch("find good")
        assert "No index loaded" in out

    def test_load_when_missing_file(self, tmp_path):
        shell = Shell(index_path=tmp_path / "index.json")
        out = shell.dispatch("load")
        assert "No index file" in out

    def test_load_then_query(self, tmp_path):
        # Build an index on disk, then load and query through the shell.
        idx = InvertedIndex()
        idx.add_document("u1", "good friends are nice")
        path = tmp_path / "index.json"
        idx.save(path)

        shell = Shell(index_path=path)
        load_out = shell.dispatch("load")
        assert "Loaded index" in load_out

        find_out = shell.dispatch("find good")
        assert "u1" in find_out

        print_out = shell.dispatch("print friends")
        assert "u1" in print_out and "frequency: 1" in print_out

    def test_find_no_results_through_shell(self, tmp_path):
        idx = InvertedIndex()
        idx.add_document("u1", "good")
        path = tmp_path / "index.json"
        idx.save(path)

        shell = Shell(index_path=path)
        shell.dispatch("load")
        out = shell.dispatch("find octopus")
        assert "No pages found" in out

    def test_print_missing_argument(self, tmp_path):
        idx = InvertedIndex()
        idx.add_document("u1", "good")
        path = tmp_path / "index.json"
        idx.save(path)

        shell = Shell(index_path=path)
        shell.dispatch("load")
        out = shell.dispatch("print")
        assert "Usage" in out

    def test_find_missing_argument(self, tmp_path):
        idx = InvertedIndex()
        idx.add_document("u1", "good")
        path = tmp_path / "index.json"
        idx.save(path)

        shell = Shell(index_path=path)
        shell.dispatch("load")
        out = shell.dispatch("find")
        assert "Usage" in out

    def test_build_command_uses_crawler(self, tmp_path):
        """The build command should crawl, index, and persist."""
        shell = Shell(index_path=tmp_path / "index.json")
        fake_pages = [
            ("https://x/1", "<p>good friends</p>"),
            ("https://x/2", "<p>indifference</p>"),
        ]
        with patch("src.main.crawl_site", return_value=fake_pages):
            out = shell.dispatch("build")
        assert "Built index" in out
        assert (tmp_path / "index.json").exists()
        # And the in-memory index should now be populated.
        assert shell.index is not None
        assert "good" in shell.index.index

    def test_build_with_empty_crawl(self, tmp_path):
        shell = Shell(index_path=tmp_path / "index.json")
        with patch("src.main.crawl_site", return_value=[]):
            out = shell.dispatch("build")
        assert "no pages" in out.lower()
        assert shell.index is None

    def test_command_is_case_insensitive(self, tmp_path):
        shell = Shell(index_path=tmp_path / "index.json")
        out = shell.dispatch("HELP")
        assert "build" in out

    def test_extra_whitespace_in_input(self, tmp_path):
        idx = InvertedIndex()
        idx.add_document("u1", "good friends")
        path = tmp_path / "index.json"
        idx.save(path)
        shell = Shell(index_path=path)
        shell.dispatch("load")
        out = shell.dispatch("  find    good   friends  ")
        assert "u1" in out
