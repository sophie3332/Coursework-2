"""Tests for the indexer module."""

from __future__ import annotations

import json

import pytest

from src.indexer import InvertedIndex, extract_text, tokenize


# ---------------------------------------------------------------------------
# Tokenisation.
# ---------------------------------------------------------------------------


class TestTokenize:
    def test_lowercases(self):
        assert tokenize("Good GOOD good") == ["good", "good", "good"]

    def test_splits_on_punctuation(self):
        assert tokenize("good, friends!") == ["good", "friends"]

    def test_handles_empty_string(self):
        assert tokenize("") == []

    def test_handles_whitespace_only(self):
        assert tokenize("   \n\t ") == []

    def test_keeps_digits(self):
        assert tokenize("page 2 of 10") == ["page", "2", "of", "10"]

    def test_unicode_characters(self):
        # Author names on the site include accents.
        assert tokenize("André") == ["andré"]


# ---------------------------------------------------------------------------
# HTML text extraction.
# ---------------------------------------------------------------------------


class TestExtractText:
    def test_strips_tags(self):
        html = "<p>Hello <b>world</b></p>"
        text = extract_text(html)
        assert "Hello" in text and "world" in text

    def test_removes_script_content(self):
        html = "<p>visible</p><script>alert('hidden')</script>"
        text = extract_text(html)
        assert "visible" in text
        assert "alert" not in text
        assert "hidden" not in text

    def test_removes_style_content(self):
        html = "<style>body { color: red; }</style><p>visible</p>"
        text = extract_text(html)
        assert "visible" in text
        assert "color" not in text

    def test_separator_preserves_word_boundaries(self):
        # Without a separator BeautifulSoup would produce 'goodfriends'.
        html = "<b>good</b><i>friends</i>"
        text = extract_text(html)
        assert "good" in text and "friends" in text
        # And the indexer should produce two tokens, not one.
        assert tokenize(text) == ["good", "friends"]


# ---------------------------------------------------------------------------
# InvertedIndex: building.
# ---------------------------------------------------------------------------


class TestIndexBuild:
    def test_add_single_document(self):
        idx = InvertedIndex()
        idx.add_document("u1", "<p>good friends are good</p>")
        assert "good" in idx.index
        good = idx.index["good"]["u1"]
        assert good["frequency"] == 2
        assert good["positions"] == [0, 3]
        assert idx.index["friends"]["u1"]["frequency"] == 1

    def test_add_multiple_documents(self):
        idx = InvertedIndex()
        idx.add_document("u1", "good friends")
        idx.add_document("u2", "good times")
        assert set(idx.index["good"].keys()) == {"u1", "u2"}
        assert "friends" in idx.index
        assert "times" in idx.index
        # 'friends' is only in u1.
        assert set(idx.index["friends"].keys()) == {"u1"}

    def test_case_insensitive(self):
        idx = InvertedIndex()
        idx.add_document("u1", "Good GOOD good")
        assert idx.index["good"]["u1"]["frequency"] == 3

    def test_document_token_count(self):
        idx = InvertedIndex()
        idx.add_document("u1", "one two three")
        assert idx.documents["u1"] == 3

    def test_build_from_pages(self):
        idx = InvertedIndex()
        idx.build_from_pages([
            ("u1", "alpha beta"),
            ("u2", "beta gamma"),
        ])
        assert set(idx.index["beta"].keys()) == {"u1", "u2"}
        assert "alpha" in idx.index
        assert "gamma" in idx.index


# ---------------------------------------------------------------------------
# InvertedIndex: querying.
# ---------------------------------------------------------------------------


class TestIndexQuery:
    @pytest.fixture
    def idx(self):
        idx = InvertedIndex()
        idx.add_document("u1", "good friends are good company")
        idx.add_document("u2", "good times never last")
        idx.add_document("u3", "friends forever")
        return idx

    def test_postings_for_known_term(self, idx):
        postings = idx.postings("good")
        assert set(postings.keys()) == {"u1", "u2"}

    def test_postings_for_unknown_term(self, idx):
        assert idx.postings("nonexistent") is None

    def test_postings_case_insensitive(self, idx):
        assert idx.postings("GOOD") == idx.postings("good")

    def test_find_single_word(self, idx):
        assert idx.find("good") == ["u1", "u2"]

    def test_find_multi_word_intersection(self, idx):
        # "good friends" appears (as separate tokens) only in u1.
        assert idx.find("good friends") == ["u1"]

    def test_find_no_results(self, idx):
        assert idx.find("octopus") == []

    def test_find_empty_query(self, idx):
        assert idx.find("") == []

    def test_find_whitespace_query(self, idx):
        assert idx.find("   ") == []

    def test_find_some_terms_missing(self, idx):
        # "good" exists; "octopus" doesn't => no intersection.
        assert idx.find("good octopus") == []

    def test_find_is_case_insensitive(self, idx):
        assert idx.find("GOOD") == idx.find("good")

    def test_find_handles_punctuation_in_query(self, idx):
        # "good," should tokenise to ["good"] and behave like "good".
        assert idx.find("good,") == idx.find("good")


# ---------------------------------------------------------------------------
# InvertedIndex: persistence.
# ---------------------------------------------------------------------------


class TestIndexPersistence:
    def test_save_and_load_roundtrip(self, tmp_path):
        idx = InvertedIndex()
        idx.add_document("u1", "alpha beta gamma")
        idx.add_document("u2", "beta gamma delta")
        path = tmp_path / "index.json"
        idx.save(path)
        loaded = InvertedIndex.load(path)
        assert loaded.index == idx.index
        assert loaded.documents == idx.documents

    def test_saved_file_is_json(self, tmp_path):
        idx = InvertedIndex()
        idx.add_document("u1", "alpha")
        path = tmp_path / "index.json"
        idx.save(path)
        # File should be valid JSON with the documented top-level keys.
        with path.open() as fh:
            data = json.load(fh)
        assert "index" in data
        assert "documents" in data

    def test_save_creates_parent_dirs(self, tmp_path):
        idx = InvertedIndex()
        idx.add_document("u1", "alpha")
        path = tmp_path / "deeper" / "still" / "index.json"
        idx.save(path)
        assert path.exists()

    def test_load_missing_file_raises(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            InvertedIndex.load(tmp_path / "nope.json")


# ---------------------------------------------------------------------------
# Pretty-printing.
# ---------------------------------------------------------------------------


class TestFormatPostings:
    def test_known_term_includes_url_and_frequency(self):
        idx = InvertedIndex()
        idx.add_document("u1", "alpha alpha beta")
        out = idx.format_postings("alpha")
        assert "alpha" in out
        assert "u1" in out
        assert "frequency: 2" in out

    def test_unknown_term_message(self):
        idx = InvertedIndex()
        out = idx.format_postings("ghost")
        assert "not in the index" in out

        # ---------------------------------------------------------------------------
# TF-IDF ranking.
# ---------------------------------------------------------------------------


class TestTfidfRanking:
    @pytest.fixture
    def idx(self):
        idx = InvertedIndex()
        # u1 mentions "good" three times in a short doc — should rank high
        # u2 mentions "good" once in a long doc — should rank lower
        idx.add_document("u1", "good good good")
        idx.add_document("u2", "good " + "filler " * 100)
        idx.add_document("u3", "no match here")
        return idx

    def test_score_is_positive_for_present_term(self, idx):
        assert idx.tfidf_score("good", "u1") > 0

    def test_score_is_zero_for_absent_term(self, idx):
        assert idx.tfidf_score("good", "u3") == 0.0

    def test_score_is_zero_for_unknown_term(self, idx):
        assert idx.tfidf_score("ghost", "u1") == 0.0

    def test_higher_tf_means_higher_score(self, idx):
        # u1 has higher term frequency for "good" than u2.
        assert idx.tfidf_score("good", "u1") > idx.tfidf_score("good", "u2")

    def test_find_ranked_returns_sorted(self, idx):
        results = idx.find_ranked("good")
        scores = [score for _, score in results]
        assert scores == sorted(scores, reverse=True)

    def test_find_ranked_empty_query(self, idx):
        assert idx.find_ranked("") == []

    def test_find_ranked_no_matches(self, idx):
        assert idx.find_ranked("octopus") == []
