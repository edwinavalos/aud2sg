import datetime
import json
import logging
import sys
import threading

from audible.exceptions import AudibleError
from cloudscraper.exceptions import CaptchaException, CloudflareException
from keyring.errors import KeyringError
from mcp.server.fastmcp import FastMCP

from audible_client import AudibleClient
from auth import (
    get_audible_auth_path,
    get_storygraph_credentials,
    get_storygraph_username,
    save_storygraph_username,
)
from search_utils import pick_best_match
from storygraph_client import StorygraphClient

_AUDIBLE_ERRORS = (AudibleError, OSError, ValueError, KeyringError)
_STORYGRAPH_ERRORS = (CloudflareException, CaptchaException, OSError, ValueError, RuntimeError, KeyringError)

logger = logging.getLogger(__name__)


def _log_approx_tokens(tool_name: str, payload: str) -> None:
    # TODO: replace with a proper tokenizer (e.g. tiktoken) for accurate counts.
    # This is a rough estimate: ~4 chars per token is a common heuristic for
    # English prose/JSON, but actual token counts will vary.
    approx = len(payload) // 4
    logger.info("%s response: ~%d tokens (%d chars)", tool_name, approx, len(payload))

mcp = FastMCP("aud2sg")

_storygraph: StorygraphClient | None = None
_audible: AudibleClient | None = None
_client_lock = threading.Lock()


# Auto-initialization in a background thread so network calls don't block
# the MCP server from completing its startup handshake.
def _auto_init():
    global _audible, _storygraph
    try:
        auth_path = get_audible_auth_path()
        client = AudibleClient(auth_path)
        with _client_lock:
            _audible = client
    except _AUDIBLE_ERRORS as e:
        print(f"aud2sg: Audible auto-init failed: {e}", file=sys.stderr)

    try:
        creds = get_storygraph_credentials()
        if creds:
            client = StorygraphClient()
            client.login(creds["email"], creds["password"])
            if not client.username:
                client.username = get_storygraph_username()
            with _client_lock:
                _storygraph = client
    except _STORYGRAPH_ERRORS as e:
        print(f"aud2sg: StoryGraph auto-init failed: {e}", file=sys.stderr)


threading.Thread(target=_auto_init, daemon=True).start()


@mcp.tool()
def setup_storygraph() -> str:
    """
    Initialize the StoryGraph client using credentials stored in the system keychain.
    Credentials must be saved first by running 'python setup_storygraph_auth.py'
    or 'make credentials' from the command line.
    Returns success/failure message.
    """
    global _storygraph
    try:
        creds = get_storygraph_credentials()
        if not creds:
            return (
                "No StoryGraph credentials found in keychain. "
                "Run 'python setup_storygraph_auth.py' or 'make credentials' to set them up."
            )
        client = StorygraphClient()
        client.login(creds["email"], creds["password"])
        username = client.username
        if username:
            save_storygraph_username(username)
        with _client_lock:
            _storygraph = client
        return f"Logged in as @{username}"
    except _STORYGRAPH_ERRORS as e:
        return f"Error: {e}"


@mcp.tool()
def setup_audible() -> str:
    """
    Initialize the Audible client using stored auth file at ~/.audible/auth.json.
    Must be called once before Audible tools. If the auth file is missing, run
    'python setup_audible_auth.py' from the repo directory to create it.
    Returns success or instructions if auth file missing.
    """
    global _audible
    try:
        auth_path = get_audible_auth_path()
        client = AudibleClient(auth_path)
        with _client_lock:
            _audible = client
        return f"Audible client initialized using auth file at {auth_path}"
    except FileNotFoundError:
        auth_path = get_audible_auth_path()
        return (
            f"Auth file not found at {auth_path}. "
            "Create it by running: python setup_audible_auth.py"
        )
    except _AUDIBLE_ERRORS as e:
        return f"Error: {e}"


@mcp.tool()
def get_audible_library(min_percent: int = 0, only_unfinished: bool = False) -> str:
    """
    Fetch Audible library. Returns a slim JSON list with summary fields only:
    asin, title, author, percent_complete, is_finished, finished_at.

    For full detail (narrator, isbn, purchase_date) call get_audible_book(asin).

    Args:
        min_percent: Only return books with percent_complete >= this value (default 0 = all)
        only_unfinished: If True, only return books not marked finished on Audible

    Returns JSON string of book list.

    Note on completion signals:
    - Trust `is_finished` as the authoritative completion flag. Some books show
      `percent_complete: 0` but `is_finished: true` due to Audible tracking inconsistencies.
      Conversely, a book at 98% may have `is_finished: false` — do not assume completion
      from percent alone.
    """
    with _client_lock:
        audible = _audible
    if audible is None:
        return "Audible not initialized. Call setup_audible first."
    try:
        books = audible.get_library()
        if min_percent > 0:
            books = [b for b in books if b.get("percent_complete", 0) >= min_percent]
        if only_unfinished:
            books = [b for b in books if not b.get("is_finished", False)]
        result = json.dumps(books, indent=2)
        _log_approx_tokens("get_audible_library", result)
        return result
    except _AUDIBLE_ERRORS as e:
        return f"Error: {e}"


@mcp.tool()
def get_audible_book(asin: str) -> str:
    """
    Fetch full detail for a single Audible book by ASIN.
    Returns JSON with all fields: asin, isbn, title, author, narrator,
    percent_complete, is_finished, finished_at, purchase_date.
    """
    with _client_lock:
        audible = _audible
    if audible is None:
        return "Audible not initialized. Call setup_audible first."
    try:
        book = audible.get_book(asin)
        result = json.dumps(book, indent=2)
        _log_approx_tokens("get_audible_book", result)
        return result
    except _AUDIBLE_ERRORS as e:
        return f"Error: {e}"


@mcp.tool()
def get_storygraph_read_books() -> str:
    """
    Fetch all books currently marked as read on StoryGraph.
    Returns JSON list with book_id, title, author, finished_on.
    """
    with _client_lock:
        storygraph = _storygraph
    if storygraph is None:
        return "StoryGraph not initialized. Call setup_storygraph first."
    try:
        books = storygraph.get_read_books()
        result = json.dumps(books, indent=2)
        _log_approx_tokens("get_storygraph_read_books", result)
        return result
    except _STORYGRAPH_ERRORS as e:
        return f"Error: {e}"


@mcp.tool()
def search_storygraph(query: str, best_match: bool = False) -> str:
    """
    Search StoryGraph for a book by title or author.
    Returns JSON list of results with book_id, title, url.

    Args:
        query: Title, author, or combined search string
        best_match: If True, return only the single best result, filtering out box sets,
            dramatized adaptations, study guides, and collections. Prefer exact title
            matches. Defaults to False for full result list.
    """
    with _client_lock:
        storygraph = _storygraph
    if storygraph is None:
        return "StoryGraph not initialized. Call setup_storygraph first."
    try:
        results = storygraph.search(query)
        if best_match:
            results = pick_best_match(results, query)
        return json.dumps(results, indent=2)
    except _STORYGRAPH_ERRORS as e:
        return f"Error: {e}"


@mcp.tool()
def mark_storygraph_read(book_id: str, finish_date: str | None = None) -> str:
    """
    Mark a book as read on StoryGraph.

    Args:
        book_id: StoryGraph book ID (from search results)
        finish_date: Optional date string in YYYY-MM-DD format

    Returns success or error message.
    """
    with _client_lock:
        storygraph = _storygraph
    if storygraph is None:
        return "StoryGraph not initialized. Call setup_storygraph first."
    try:
        parsed_date = None
        if finish_date is not None:
            parsed_date = datetime.date.fromisoformat(finish_date)
        result = storygraph.mark_as_read(book_id, parsed_date)
        return "Marked as read." if result else "Failed to mark as read."
    except _STORYGRAPH_ERRORS as e:
        return f"Error: {e}"


@mcp.tool()
def mark_storygraph_currently_reading(book_id: str) -> str:
    """Mark a book as currently reading on StoryGraph."""
    with _client_lock:
        storygraph = _storygraph
    if storygraph is None:
        return "StoryGraph not initialized. Call setup_storygraph first."
    try:
        result = storygraph.mark_currently_reading(book_id)
        return "Marked as currently reading." if result else "Failed to mark as currently reading."
    except _STORYGRAPH_ERRORS as e:
        return f"Error: {e}"


@mcp.tool()
def get_storygraph_book(book_id: str) -> str:
    """Get details and current read status of a StoryGraph book. Returns JSON."""
    with _client_lock:
        storygraph = _storygraph
    if storygraph is None:
        return "StoryGraph not initialized. Call setup_storygraph first."
    try:
        book = storygraph.get_book(book_id)
        return json.dumps(book, indent=2)
    except _STORYGRAPH_ERRORS as e:
        return f"Error: {e}"


def main():
    mcp.run()


if __name__ == "__main__":
    main()
