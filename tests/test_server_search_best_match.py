"""Tests for search best_match filtering."""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from search_utils import pick_best_match as _pick_best_match


RESULTS = [
    {"book_id": "canonical-id", "title": "The Great Gatsby", "url": "https://..."},
    {"book_id": "boxset-id", "title": "The Great Gatsby Boxed Set", "url": "https://..."},
    {"book_id": "drama-id", "title": "The Great Gatsby: Dramatized Adaptation", "url": "https://..."},
    {"book_id": "guide-id", "title": "The Great Gatsby Study Guide", "url": "https://..."},
    {"book_id": "summary-id", "title": "Summary of The Great Gatsby", "url": "https://..."},
]


def test_best_match_filters_box_sets():
    results = [
        {"book_id": "real", "title": "Dune", "url": ""},
        {"book_id": "box", "title": "Dune Boxed Set", "url": ""},
    ]
    match = _pick_best_match(results, "Dune")
    assert len(match) == 1
    assert match[0]["book_id"] == "real"


def test_best_match_filters_dramatized_adaptations():
    results = [
        {"book_id": "drama", "title": "Dune: Dramatized Adaptation", "url": ""},
        {"book_id": "real", "title": "Dune", "url": ""},
    ]
    match = _pick_best_match(results, "Dune")
    assert len(match) == 1
    assert match[0]["book_id"] == "real"


def test_best_match_prefers_exact_title():
    results = [
        {"book_id": "partial", "title": "The Great Gatsby Annotated", "url": ""},
        {"book_id": "exact", "title": "The Great Gatsby", "url": ""},
    ]
    match = _pick_best_match(results, "The Great Gatsby")
    assert len(match) == 1
    assert match[0]["book_id"] == "exact"


def test_best_match_returns_empty_when_all_junk():
    results = [
        {"book_id": "box", "title": "Dune Boxed Set", "url": ""},
        {"book_id": "study", "title": "Dune Study Guide", "url": ""},
    ]
    match = _pick_best_match(results, "Dune")
    assert match == []


def test_best_match_returns_empty_when_no_results():
    assert _pick_best_match([], "Dune") == []


def test_best_match_picks_from_full_mixed_results():
    match = _pick_best_match(RESULTS, "The Great Gatsby")
    assert len(match) == 1
    assert match[0]["book_id"] == "canonical-id"
