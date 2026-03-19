"""Tests for audible_client._normalize_book"""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from audible_client import _normalize_book


def _base_item(**overrides):
    item = {
        "asin": "B001234567",
        "title": "Test Book",
        "authors": [{"name": "Author One"}],
        "narrators": [{"name": "Narrator One"}],
        "percent_complete": 0,
        "listening_status": {},
        "product_details": {"isbn": "9781234567890"},
        "purchase_date": "2023-01-15",
    }
    item.update(overrides)
    return item


def test_normalize_book_finished_via_flag():
    item = _base_item(
        listening_status={"is_finished": True, "percent_complete": 0}
    )
    book = _normalize_book(item)
    assert book["is_finished"] is True
    assert book["percent_complete"] == 0


def test_normalize_book_finished_via_100_percent():
    item = _base_item(percent_complete=100)
    book = _normalize_book(item)
    assert book["is_finished"] is True
    assert book["percent_complete"] == 100


def test_normalize_book_finished_via_timestamp():
    item = _base_item(
        listening_status={"finished_at_timestamp": "2023-06-01T00:00:00Z"}
    )
    book = _normalize_book(item)
    assert book["is_finished"] is True
    assert book["finished_at"] == "2023-06-01T00:00:00Z"


def test_normalize_book_not_finished():
    item = _base_item(
        percent_complete=98,
        listening_status={"is_finished": False, "percent_complete": 98},
    )
    book = _normalize_book(item)
    assert book["is_finished"] is False
    assert book["percent_complete"] == 98


def test_normalize_book_null_fields():
    item = {
        "asin": "B000000000",
        "title": None,
        "authors": None,
        "narrators": None,
        "percent_complete": None,
        "listening_status": None,
        "product_details": None,
        "purchase_date": None,
    }
    book = _normalize_book(item)
    assert book["author"] == ""
    assert book["narrator"] is None
    assert book["isbn"] is None
    assert book["is_finished"] is False
    assert book["percent_complete"] == 0
