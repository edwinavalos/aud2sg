"""
CLI script to log in to StoryGraph and save credentials to the system keychain.

Run this once before starting the MCP server:
    python setup_storygraph_auth.py

Credentials are stored in the OS keychain (macOS Keychain, Windows Credential
Manager, or a Linux Secret Service backend). The password is never written to
disk in plaintext and does not need to pass through Claude.
"""
import getpass
import sys
import os

sys.path.insert(0, os.path.dirname(__file__))

from auth import save_storygraph_credentials, save_storygraph_username
from storygraph_client import StorygraphClient

email = input("StoryGraph email: ")
password = getpass.getpass("StoryGraph password: ")

client = StorygraphClient()
if client.login(email, password):
    save_storygraph_credentials(email, password)
    if client.username:
        save_storygraph_username(client.username)
    print(f"Credentials saved. Logged in as @{client.username}")
else:
    print("Login failed. Check your email and password.")
    sys.exit(1)
