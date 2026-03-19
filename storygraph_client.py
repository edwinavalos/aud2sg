import re
import time
import datetime

import cloudscraper
import requests
from bs4 import BeautifulSoup

from auth import get_storygraph_credentials

_BOOK_ID_RE = re.compile(r'^[\w\-]+$')
# Usernames: word chars and hyphens only, no leading/trailing dots, no '..' sequences.
_USERNAME_RE = re.compile(r'^[\w][\w\-]*$')

# (connect_timeout, read_timeout) in seconds
_TIMEOUT = (10, 30)


def _validate_book_id(book_id: str) -> None:
    """Raise ValueError if book_id contains characters unsafe for URL path segments."""
    if not _BOOK_ID_RE.fullmatch(book_id):
        raise ValueError(f"Invalid book_id: {book_id!r}")


def _validate_username(username: str) -> None:
    """Raise ValueError if username is unsafe for URL path interpolation."""
    if not _USERNAME_RE.fullmatch(username):
        raise ValueError(f"Invalid username: {username!r}")


class StorygraphClient:
    def __init__(self):
        self.session = cloudscraper.create_scraper(
            browser={"browser": "chrome", "platform": "darwin", "mobile": False}
        )
        self.username = None
        self.base_url = "https://app.thestorygraph.com"

    def _get(self, path: str, **kwargs) -> requests.Response:
        time.sleep(0.5)
        url = self.base_url + path
        kwargs.setdefault("timeout", _TIMEOUT)
        resp = self.session.get(url, **kwargs)
        # Detect session expiry: re-read credentials from keychain and retry once.
        if resp.url.rstrip("/").endswith("/users/sign_in"):
            creds = get_storygraph_credentials()
            if creds and self.login(creds["email"], creds["password"]):
                resp = self.session.get(url, **kwargs)
        return resp

    def _post(self, path: str, **kwargs) -> requests.Response:
        time.sleep(0.5)
        url = self.base_url + path
        kwargs.setdefault("timeout", _TIMEOUT)
        return self.session.post(url, **kwargs)

    def _soup(self, response: requests.Response) -> BeautifulSoup:
        return BeautifulSoup(response.text, "html.parser")

    def _csrf_from_form(self, form) -> str | None:
        token_input = form.find("input", {"name": "authenticity_token"})
        if token_input:
            return token_input["value"]
        return None

    def login(self, email: str, password: str) -> bool:
        """Login and set self.username. Returns True on success.
        Credentials are used only within this call and are not stored on the object.
        """
        sign_in_path = "/users/sign_in"
        resp = self._get(sign_in_path)
        soup = self._soup(resp)

        form = soup.find("form", {"action": re.compile(r"/users/sign_in")})
        if form is None:
            form = soup.find("form")

        csrf_token = self._csrf_from_form(form) if form else None

        payload = {
            "user[email]": email,
            "user[password]": password,
        }
        if csrf_token:
            payload["authenticity_token"] = csrf_token

        resp = self._post(sign_in_path, data=payload, allow_redirects=True)

        # Success: URL does not end in /users/sign_in
        if resp.url.rstrip("/").endswith("/users/sign_in"):
            return False

        soup = self._soup(resp)
        self.username = self._extract_username(soup)

        # If not found on redirect page, try fetching home page
        if not self.username:
            home_resp = self._get("/")
            home_soup = self._soup(home_resp)
            self.username = self._extract_username(home_soup)

        return True

    def _extract_username(self, soup) -> str | None:
        """Find the logged-in username. Primary: link with text 'Profile'."""
        # Exact approach used by good-audible-story-sync Ruby implementation
        profile_link = soup.find("a", string=re.compile(r"^Profile$", re.IGNORECASE))
        if profile_link and "/profile/" in profile_link.get("href", ""):
            return profile_link["href"].split("/profile/")[-1].strip("/")

        # Fallback: any link whose href contains /profile/
        _SKIP = {"sign_in", "sign_up", "password", "settings", "edit",
                 "auth", "confirmation", "unlock", "session", "registration"}
        patterns = [
            r"/profile/([\w\-\.]+)",
            r"/books-read/([\w\-\.]+)",
            r"/currently-reading/([\w\-\.]+)",
        ]
        for a in soup.find_all("a", href=True):
            for pattern in patterns:
                match = re.search(pattern, a["href"])
                if match:
                    candidate = match.group(1)
                    if candidate not in _SKIP:
                        return candidate
        return None

    def get_read_books(self) -> list[dict]:
        """
        Fetch all books marked as read on StoryGraph.
        Handles pagination.
        Returns list of dicts with keys: book_id, title, author, finished_on (YYYY-MM-DD or None)
        """
        if not self.username:
            raise RuntimeError("Not logged in")
        _validate_username(self.username)

        books = []
        page = 1

        while True:
            resp = self._get(f"/books-read/{self.username}", params={"page": page})
            soup = self._soup(resp)

            panes = soup.select(".read-books-panes .book-pane")
            if not panes:
                break

            for pane in panes:
                book_id = pane.get("data-book-id")

                title_el = pane.select_one(".book-title-author-and-series h3 a")
                title = title_el.get_text(strip=True) if title_el else None

                author_els = pane.select(".book-title-author-and-series p")
                author = author_els[-1].get_text(strip=True) if author_els else None

                finished_on = None
                action_menu_p = pane.select(".action-menu p")
                for p in action_menu_p:
                    text = p.get_text(strip=True)
                    if text.startswith("Finished "):
                        # Strip extra concatenated text like "Click to edit read date"
                        date_str = text[len("Finished "):].strip()
                        date_str = re.split(r"Click to", date_str)[0].strip()
                        # Try to parse various date formats
                        for fmt in ("%B %d, %Y", "%d %B %Y", "%Y-%m-%d"):
                            try:
                                finished_on = datetime.datetime.strptime(date_str, fmt).strftime("%Y-%m-%d")
                                break
                            except ValueError:
                                continue
                        break

                books.append(
                    {
                        "book_id": book_id,
                        "title": title,
                        "author": author,
                        "finished_on": finished_on,
                    }
                )

            # Check for next page link
            next_link = soup.select_one('a[data-remote="true"][rel="next"]')
            if next_link:
                page += 1
            else:
                break

        return books

    def search(self, query: str) -> list[dict]:
        """
        Search StoryGraph for a book.
        Returns list of dicts with keys: book_id, title, url
        """
        resp = self._get("/search", params={"search_term": query})
        soup = self._soup(resp)

        results = []
        for li in soup.select("#search-results-ul li"):
            link = li.find("a", href=re.compile(r"/books/(\S+)"))
            if not link:
                continue

            href = link["href"]
            book_id_match = re.search(r"/books/([^/?#]+)", href)
            book_id = book_id_match.group(1) if book_id_match else None

            h3 = li.find("h3")
            if h3:
                title = h3.get_text(strip=True)
            else:
                title = link.get_text(strip=True)

            results.append(
                {
                    "book_id": book_id,
                    "title": title,
                    "url": self.base_url + href if href.startswith("/") else href,
                }
            )

        return results

    def get_book(self, book_id: str) -> dict | None:
        """
        Get book details from its page.
        Returns dict with: book_id, title, status (read/currently-reading/to-read/None)
        """
        _validate_book_id(book_id)
        resp = self._get(f"/books/{book_id}")
        if resp.status_code == 404:
            return None

        soup = self._soup(resp)

        title_el = soup.find("h3") or soup.find("h1")
        title = title_el.get_text(strip=True) if title_el else None

        status_label = soup.find(class_="read-status-label")
        status = None
        if status_label:
            raw = status_label.get_text(strip=True).lower()
            if "currently reading" in raw or "currently-reading" in raw:
                status = "currently-reading"
            elif "read" in raw:
                status = "read"
            elif "to read" in raw or "to-read" in raw:
                status = "to-read"

        # Also infer from present forms when label is absent
        if status is None:
            if soup.find("form", action=re.compile(rf"book_id={re.escape(book_id)}&status=read")):
                # Form to mark as read is present → not yet read
                pass
            read_form = soup.find(
                "form",
                action=re.compile(rf"book_id={re.escape(book_id)}&status=read"),
            )
            cr_form = soup.find(
                "form",
                action=re.compile(
                    rf"book_id={re.escape(book_id)}&status=currently-reading"
                ),
            )
            if not read_form and not cr_form:
                # Both forms absent means the book is marked in some state already;
                # we can't determine which without the label.
                pass

        return {"book_id": book_id, "title": title, "status": status}

    def _set_read_date(self, book_id: str, finish_date: datetime.date) -> bool:
        """Internal: set or update the read date for a book already marked read."""
        _validate_book_id(book_id)
        resp = self._get(f"/books/{book_id}")
        soup = self._soup(resp)

        # Only use the edit-read-instance link (has the read_instance_id).
        # Do NOT fall back to /read_instances links — those may point to
        # /read_instances/new which creates a duplicate entry instead of editing.
        date_link = soup.find("a", href=re.compile(r"/edit-read-instance-from-book"))

        if date_link is None:
            return False

        date_href = date_link.get("href", "")
        if not date_href:
            return False

        path = date_href if date_href.startswith("/") else "/" + date_href
        resp = self._get(path)
        soup = self._soup(resp)

        # Form action is /read_instances (no trailing slash)
        form = soup.find("form", action=re.compile(r"/read_instances"))
        if form is None:
            return False

        csrf_token = self._csrf_from_form(form)
        action = form.get("action", "")
        if not action.startswith("/"):
            return False  # Unexpected form action — refuse to use it
        method = form.get("method", "post").lower()

        payload = {
            "new_read_instance[day]": finish_date.day,
            "new_read_instance[month]": finish_date.month,
            "new_read_instance[year]": finish_date.year,
        }
        if csrf_token:
            payload["authenticity_token"] = csrf_token

        # Collect hidden inputs (includes book_id)
        for hidden in form.find_all("input", {"type": "hidden"}):
            name = hidden.get("name")
            value = hidden.get("value", "")
            if name and name != "authenticity_token":
                payload[name] = value

        if method == "get":
            resp = self._get(action, params=payload)
        else:
            resp = self._post(action, data=payload)

        return resp.status_code < 400

    def mark_as_read(self, book_id: str, finish_date: datetime.date | None = None) -> bool:
        """
        Mark book as read. If finish_date (datetime.date) provided, also set the date.
        Returns True on success.

        Guards against creating duplicate read entries: if the book is already marked
        read, skips the status POST and goes straight to date-setting (if requested).
        Calling this twice without a date is a safe no-op.
        """
        _validate_book_id(book_id)
        resp = self._get(f"/books/{book_id}")
        soup = self._soup(resp)

        status_label = soup.find(class_="read-status-label")
        already_read = False
        if status_label:
            raw = status_label.get_text(strip=True).lower()
            already_read = "read" in raw and "currently" not in raw

        # Explicit early-exit guard: already read and no date to set → nothing to do.
        if already_read and finish_date is None:
            return True

        # Already read but a date was requested → skip the status POST, go straight
        # to date-setting to avoid creating a duplicate read instance.
        if already_read and finish_date is not None:
            return self._set_read_date(book_id, finish_date)

        if not already_read:
            # StoryGraph uses per-form CSRF tokens (Rails 7). Must use the token
            # from the specific status=read form, not just any form on the page.
            action = f"/update-status.js?book_id={book_id}&status=read"
            csrf_token = None
            read_form = soup.find("form", action=re.compile(rf"book_id={re.escape(book_id)}&status=read$"))
            if read_form:
                csrf_token = self._csrf_from_form(read_form)
            if csrf_token is None:
                # Fallback to any form (e.g. when JS-rendered and form not present)
                for form in soup.find_all("form"):
                    csrf_token = self._csrf_from_form(form)
                    if csrf_token:
                        break

            payload = {}
            if csrf_token:
                payload["authenticity_token"] = csrf_token

            resp = self._post(action, data=payload)
            if resp.status_code >= 400:
                return False
            # Wait for StoryGraph to create the read instance before setting date
            if finish_date is not None:
                time.sleep(2)

        if finish_date is not None:
            return self._set_read_date(book_id, finish_date)

        return True

    def mark_currently_reading(self, book_id: str) -> bool:
        """Mark book as currently reading. Returns True on success."""
        _validate_book_id(book_id)
        resp = self._get(f"/books/{book_id}")
        soup = self._soup(resp)

        # Use per-form CSRF token from the specific currently-reading form
        action = f"/update-status.js?book_id={book_id}&status=currently-reading"
        csrf_token = None
        cr_form = soup.find("form", action=re.compile(rf"book_id={re.escape(book_id)}&status=currently-reading$"))
        if cr_form:
            csrf_token = self._csrf_from_form(cr_form)
        if csrf_token is None:
            for form in soup.find_all("form"):
                csrf_token = self._csrf_from_form(form)
                if csrf_token:
                    break

        payload = {}
        if csrf_token:
            payload["authenticity_token"] = csrf_token

        resp = self._post(action, data=payload)
        return resp.status_code < 400
