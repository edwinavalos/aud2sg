import os

import keyring

_SERVICE_NAME = "aud2sg_storygraph"


def get_storygraph_credentials() -> dict | None:
    """Returns {"email": ..., "password": ...} or None if not set."""
    email = keyring.get_password(_SERVICE_NAME, "email")
    password = keyring.get_password(_SERVICE_NAME, "password")
    if email is None or password is None:
        return None
    return {"email": email, "password": password}


def save_storygraph_credentials(email: str, password: str) -> None:
    """Saves StoryGraph credentials to keychain."""
    keyring.set_password(_SERVICE_NAME, "email", email)
    keyring.set_password(_SERVICE_NAME, "password", password)


def save_storygraph_username(username: str) -> None:
    keyring.set_password(_SERVICE_NAME, "username", username)


def get_storygraph_username() -> str | None:
    return keyring.get_password(_SERVICE_NAME, "username")


def get_audible_auth_path() -> str:
    """Returns path to audible auth file: ~/.audible/auth.json"""
    audible_dir = os.path.expanduser("~/.audible")
    os.makedirs(audible_dir, exist_ok=True)
    return os.path.join(audible_dir, "auth.json")
