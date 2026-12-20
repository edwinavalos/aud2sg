import logging
import os
import re

import audible
from audible.exceptions import AudibleError

_ASIN_RE = re.compile(r'^[A-Z0-9]{10}$')

logger = logging.getLogger(__name__)

LIBRARY_RESPONSE_GROUPS = (
    "contributors,is_finished,listening_status,percent_complete,"
    "product_attrs,product_desc,product_details"
)

BOOK_RESPONSE_GROUPS = (
    "contributors,is_finished,listening_status,percent_complete,"
    "product_attrs,product_desc,product_details,rating,series,relationships"
)


def _parse_completion(item: dict) -> tuple[int, bool, str | None]:
    """Return (percent_complete, is_finished, finished_at) from a raw item."""
    listening_status = item.get("listening_status") or {}
    ls_is_finished = bool(listening_status.get("is_finished", False))
    ls_percent = listening_status.get("percent_complete", 0) or 0
    top_percent = item.get("percent_complete", 0) or 0
    finished_at = listening_status.get("finished_at_timestamp") or None
    is_finished = (
        ls_is_finished
        or top_percent == 100
        or ls_percent == 100
        or finished_at is not None
    )
    percent_complete = top_percent if top_percent else ls_percent
    return int(percent_complete), is_finished, finished_at


def _normalize_book_summary(item: dict) -> dict:
    """Minimal fields for library listings. Use get_book for full detail."""
    percent_complete, is_finished, finished_at = _parse_completion(item)
    authors_raw = item.get("authors") or []
    author = ", ".join(a["name"] for a in authors_raw if a.get("name"))
    return {
        "asin": item.get("asin"),
        "title": item.get("title"),
        "author": author,
        "percent_complete": percent_complete,
        "is_finished": is_finished,
        "finished_at": finished_at,
    }


def _normalize_book(item: dict) -> dict:
    percent_complete, is_finished, finished_at = _parse_completion(item)

    authors_raw = item.get("authors") or []
    author = ", ".join(a["name"] for a in authors_raw if a.get("name"))

    narrators_raw = item.get("narrators") or []
    narrator = ", ".join(n["name"] for n in narrators_raw if n.get("name")) or None

    product_details = item.get("product_details") or {}
    isbn = product_details.get("isbn") or None

    return {
        "asin": item.get("asin"),
        "isbn": isbn,
        "title": item.get("title"),
        "author": author,
        "narrator": narrator,
        "percent_complete": percent_complete,
        "is_finished": is_finished,
        "finished_at": finished_at,
        "purchase_date": item.get("purchase_date") or None,
    }


class AudibleClient:
    def __init__(self, auth_path: str):
        if not os.path.exists(auth_path):
            raise FileNotFoundError("Audible auth not found. Run setup first.")
        self.auth_path = auth_path

    def get_library(self) -> list[dict]:
        """
        Fetch all library items with full progress data.
        Handles pagination automatically.
        Returns list of normalized book dicts.
        """
        books: list[dict] = []
        auth = audible.Authenticator.from_file(self.auth_path)

        with audible.Client(auth=auth) as client:
            page = 1
            while True:
                response = client.get(
                    "1.0/library",
                    params={
                        "sort_by": "-PurchaseDate",
                        "include_pending": "false",
                        "num_results": 1000,
                        "page": page,
                        "response_groups": LIBRARY_RESPONSE_GROUPS,
                    },
                )

                items = response.get("items") or []
                if not items:
                    break

                for item in items:
                    try:
                        books.append(_normalize_book_summary(item))
                    except (ValueError, KeyError, TypeError, AttributeError) as exc:
                        asin = item.get("asin", "<unknown>")
                        logger.error("Failed to parse library item %s: %s", asin, exc)

                # Stop when we get a partial page (last page)
                if len(items) < 100:
                    break

                page += 1

        return books

    def get_book(self, asin: str) -> dict | None:
        """
        Fetch a single book by ASIN.
        Returns normalized book dict or None.
        """
        if not _ASIN_RE.fullmatch(asin):
            raise ValueError(f"Invalid ASIN: {asin!r}")
        auth = audible.Authenticator.from_file(self.auth_path)

        with audible.Client(auth=auth) as client:
            try:
                response = client.get(
                    f"1.0/library/{asin}",
                    params={"response_groups": BOOK_RESPONSE_GROUPS},
                )
                item = response.get("item") or response
                return _normalize_book(item)
            except (AudibleError, OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
                logger.error("Failed to fetch book %s: %s", asin, exc)
                return None
