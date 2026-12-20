"""
Check whether Audible and StoryGraph credentials are set up, and prompt
for any that are missing.

Run via:
    make credentials
or directly:
    .venv/bin/python setup_credentials.py
"""
import getpass
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from auth import (
    get_audible_auth_path,
    get_storygraph_credentials,
    save_storygraph_credentials,
    save_storygraph_username,
)


def setup_audible():
    auth_path = get_audible_auth_path()
    if os.path.exists(auth_path):
        print(f"[audible] Auth file already exists at {auth_path} — skipping.")
        return

    print("[audible] Auth file not found. Starting Audible login...")
    import audible

    email = input("  Amazon email: ")
    password = getpass.getpass("  Amazon password: ")
    auth = audible.Authenticator.from_login(
        username=email,
        password=password,
        locale="us",
        with_username=False,
    )
    auth.to_file(auth_path)
    os.chmod(auth_path, 0o600)
    print(f"  Auth saved to {auth_path}")


def _debug(msg: str) -> None:
    import time
    ts = time.strftime("%H:%M:%S")
    print(f"  [{ts}] {msg}", flush=True)


def setup_storygraph():
    if get_storygraph_credentials() is not None:
        print("[storygraph] Credentials already in keychain — skipping.")
        return

    print("[storygraph] No credentials found. Starting StoryGraph login...")
    import re

    import cloudscraper
    from bs4 import BeautifulSoup

    email = input("  StoryGraph email: ")
    password = getpass.getpass("  StoryGraph password: ")

    base_url = "https://app.thestorygraph.com"

    _debug("creating cloudscraper session...")
    session = cloudscraper.create_scraper(
        browser={"browser": "chrome", "platform": "darwin", "mobile": False}
    )

    _debug("GET /users/sign_in ...")
    resp = session.get(base_url + "/users/sign_in")
    _debug(f"got {resp.status_code} from {resp.url}")

    soup = BeautifulSoup(resp.text, "html.parser")
    form = soup.find("form", {"action": re.compile(r"/users/sign_in")}) or soup.find("form")
    csrf_token = None
    if form:
        token_input = form.find("input", {"name": "authenticity_token"})
        if token_input:
            csrf_token = token_input["value"]
    _debug(f"csrf token found: {csrf_token is not None}")

    payload = {"user[email]": email, "user[password]": password}
    if csrf_token:
        payload["authenticity_token"] = csrf_token

    _debug("POST /users/sign_in ...")
    resp = session.post(base_url + "/users/sign_in", data=payload, allow_redirects=True)
    _debug(f"got {resp.status_code} from {resp.url}")

    if resp.url.rstrip("/").endswith("/users/sign_in"):
        print("  Login failed. Check your email and password.")
        sys.exit(1)

    # Extract username
    soup = BeautifulSoup(resp.text, "html.parser")
    profile_link = soup.find("a", string=re.compile(r"^Profile$", re.IGNORECASE))
    username = None
    if profile_link and "/profile/" in profile_link.get("href", ""):
        username = profile_link["href"].split("/profile/")[-1].strip("/")

    if not username:
        _debug("username not found on redirect page, fetching home page...")
        resp = session.get(base_url + "/")
        _debug(f"got {resp.status_code} from {resp.url}")
        soup = BeautifulSoup(resp.text, "html.parser")
        profile_link = soup.find("a", string=re.compile(r"^Profile$", re.IGNORECASE))
        if profile_link and "/profile/" in profile_link.get("href", ""):
            username = profile_link["href"].split("/profile/")[-1].strip("/")

    _debug(f"username: {username!r}")

    save_storygraph_credentials(email, password)
    if username:
        save_storygraph_username(username)
    print(f"  Credentials saved. Logged in as @{username}")


def main():
    setup_audible()
    setup_storygraph()
    print("\nAll credentials are set up. You can now start the MCP server.")


if __name__ == "__main__":
    main()
