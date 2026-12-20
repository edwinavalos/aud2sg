import getpass
import os

import audible

os.makedirs(os.path.expanduser("~/.audible"), exist_ok=True)

auth = audible.Authenticator.from_login(
    username=input("Amazon email: "),
    password=getpass.getpass("Amazon password: "),
    locale="us",
    with_username=False,
)

auth_path = os.path.expanduser("~/.audible/auth.json")
auth.to_file(auth_path)
os.chmod(auth_path, 0o600)
print("Auth saved to ~/.audible/auth.json")
