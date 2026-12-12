"""Read-only Threads connection check. Never print credentials."""
from __future__ import annotations

import json
import os
import re
import sys
from urllib import request, error

BASE = "https://graph.threads.net/v1.0"


def check_connection() -> str:
    token = os.environ.get("THREADS_ACCESS_TOKEN", "").strip()
    expected = os.environ.get("THREADS_USER_ID", "").strip()
    if not token:
        raise RuntimeError("Missing THREADS_ACCESS_TOKEN in GitHub Actions secrets.")
    req = request.Request(
        BASE + "/me?fields=id,username",
        headers={"Authorization": "Bearer " + token, "Accept": "application/json"},
    )
    try:
        with request.urlopen(req, timeout=30) as response:
            profile = json.load(response)
    except error.HTTPError as exc:
        raise RuntimeError(f"Threads profile check failed (HTTP {exc.code}). Check token expiry and threads_basic permission.") from None
    except (OSError, ValueError):
        raise RuntimeError("Threads profile check failed: network or invalid response.") from None
    user_id = str(profile.get("id", "")) if isinstance(profile, dict) else ""
    if not re.fullmatch(r"[0-9]+", user_id):
        raise RuntimeError("Threads did not return a valid account ID.")
    if expected and expected != user_id:
        raise RuntimeError("The token belongs to a different Threads account than THREADS_USER_ID.")
    username = os.environ.get("THREADS_EXPECTED_USERNAME", "").strip().lstrip("@")
    if username and username.casefold() != str(profile.get("username", "")).casefold():
        raise RuntimeError("Unexpected Threads username. Check the configured account.")
    return user_id


def main() -> int:
    try:
        user_id = check_connection()
        env_file = os.environ.get("GITHUB_ENV")
        if env_file:
            with open(env_file, "a", encoding="utf-8") as out:
                out.write("THREADS_USER_ID=" + user_id + "\n")
        print("Threads profile connection: OK. No post was published.")
        print("Account ID resolved from the token; publishing permission is not proven by this check.")
        return 0
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
