"""Tests for StorygraphClient — HTTP mocked via pytest-mock/unittest.mock."""
import datetime
import os
import sys
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from storygraph_client import StorygraphClient


def _make_response(html: str, status_code: int = 200, url: str = "https://app.thestorygraph.com/") -> MagicMock:
    resp = MagicMock()
    resp.text = html
    resp.status_code = status_code
    resp.url = url
    return resp


SEARCH_HTML = """
<ul id="search-results-ul">
  <li>
    <a href="/books/some-book-id-abc123"><h3>The Test Book</h3></a>
  </li>
  <li>
    <a href="/books/another-book-xyz"><h3>Another Book</h3></a>
  </li>
</ul>
"""

BOOK_HTML_ALREADY_READ = """
<html>
<body>
  <h3>The Test Book</h3>
  <span class="read-status-label">Read</span>
</body>
</html>
"""

BOOK_HTML_NOT_READ = """
<html>
<body>
  <h3>The Test Book</h3>
  <form action="/update-status.js?book_id=some-book-id-abc123&status=read">
    <input type="hidden" name="authenticity_token" value="tok123"/>
  </form>
</body>
</html>
"""

EDIT_READ_INSTANCE_HTML = """
<html>
<body>
  <form action="/read_instances/99" method="post">
    <input type="hidden" name="authenticity_token" value="csrf999"/>
    <input type="hidden" name="book_id" value="some-book-id-abc123"/>
  </form>
</body>
</html>
"""

BOOK_HTML_WITH_EDIT_LINK = """
<html>
<body>
  <h3>The Test Book</h3>
  <span class="read-status-label">Read</span>
  <a href="/edit-read-instance-from-book?read_instance_id=99&book_id=some-book-id-abc123">Edit date</a>
</body>
</html>
"""

BOOK_HTML_NO_EDIT_LINK = """
<html>
<body>
  <h3>The Test Book</h3>
  <span class="read-status-label">Read</span>
</body>
</html>
"""


def _make_client() -> StorygraphClient:
    client = StorygraphClient()
    client.username = "testuser"
    return client


def test_search_returns_parsed_results():
    client = _make_client()
    with patch.object(client, "_get", return_value=_make_response(SEARCH_HTML)):
        results = client.search("The Test Book")

    assert len(results) == 2
    assert results[0]["book_id"] == "some-book-id-abc123"
    assert results[0]["title"] == "The Test Book"
    assert "some-book-id-abc123" in results[0]["url"]


def test_mark_as_read_already_read_skips_post():
    client = _make_client()
    post_mock = MagicMock()
    with (
        patch.object(client, "_get", return_value=_make_response(BOOK_HTML_ALREADY_READ)),
        patch.object(client, "_post", post_mock),
    ):
        result = client.mark_as_read("some-book-id-abc123")

    assert result is True
    post_mock.assert_not_called()


def test_mark_as_read_sets_date_when_provided():
    client = _make_client()
    finish_date = datetime.date(2023, 6, 15)

    get_responses = [
        _make_response(BOOK_HTML_WITH_EDIT_LINK),   # mark_as_read fetches book page (already read)
        _make_response(BOOK_HTML_WITH_EDIT_LINK),   # _set_read_date fetches book page
        _make_response(EDIT_READ_INSTANCE_HTML),    # _set_read_date fetches edit form
    ]
    post_response = _make_response("<html></html>", status_code=200)

    get_iter = iter(get_responses)
    with (
        patch.object(client, "_get", side_effect=lambda *a, **kw: next(get_iter)),
        patch.object(client, "_post", return_value=post_response) as post_mock,
    ):
        result = client.mark_as_read("some-book-id-abc123", finish_date)

    assert result is True
    post_mock.assert_called_once()
    call_kwargs = post_mock.call_args
    payload = call_kwargs[1].get("data", call_kwargs[0][1] if len(call_kwargs[0]) > 1 else {})
    assert payload.get("new_read_instance[day]") == 15
    assert payload.get("new_read_instance[month]") == 6
    assert payload.get("new_read_instance[year]") == 2023


def test_set_read_date_returns_false_when_no_edit_link():
    client = _make_client()
    finish_date = datetime.date(2023, 6, 15)
    with patch.object(client, "_get", return_value=_make_response(BOOK_HTML_NO_EDIT_LINK)):
        result = client._set_read_date("some-book-id-abc123", finish_date)

    assert result is False
