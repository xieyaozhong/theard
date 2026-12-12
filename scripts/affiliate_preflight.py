"""Run before sending any daily post, using only the configured tester account."""
from __future__ import annotations

import os
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from scripts.daily_production import LINK_POOL_CAPTIONS
from scripts.threads_publisher import ThreadsPublishError, get_json

TAIPEI = ZoneInfo("Asia/Taipei")
REQUIRED = {"threads_basic", "threads_content_publish", "threads_manage_replies"}


def check_permissions(user_id: str) -> None:
    # Only the official Graph host. Do not print the request URL or response.
    token = os.environ.get("THREADS_ACCESS_TOKEN", "").strip()
    if not user_id or not token:
        raise ThreadsPublishError("Verify the Threads account first.")
    data = get_json("debug_token", {"input_token": token}).get("data")
    if not isinstance(data, dict) or data.get("is_valid") is not True:
        raise ThreadsPublishError("Threads token invalid or expired.")
    if str(data.get("user_id", "")) != user_id:
        raise ThreadsPublishError("Threads token and verified user ID differ.")
    now = datetime.now(TAIPEI)
    for name in ("expires_at", "data_access_expires_at"):
        if data.get(name):
            deadline = datetime.fromtimestamp(int(data[name]), TAIPEI)
            if deadline <= now + timedelta(minutes=15):
                raise ThreadsPublishError("Renew Threads access before publishing.")
            print(f"Threads {name} (Taipei): {deadline.isoformat(timespec='minutes')}")
            if deadline <= now + timedelta(days=10):
                print("::warning::Renew the Threads token and check permissions within 10 days.")
    missing = REQUIRED.difference(data.get("scopes") or [])
    if missing:
        raise ThreadsPublishError("Missing Threads permissions: " + ", ".join(sorted(missing)))
    print("Verified threads_basic, threads_content_publish and threads_manage_replies.")


def recent_posts() -> list[dict]:
    results = get_json("me/threads", {"fields": "id,text,timestamp,shortcode", "limit": 100})
    posts = results.get("data")
    if not isinstance(posts, list) or any(not isinstance(p, dict) for p in posts):
        raise ThreadsPublishError("Unable to check daily publishing history.")
    return posts


def already_posted(posts: list[dict], today: date) -> bool:
    for post in posts:
        if (post.get("text") or "").strip() not in LINK_POOL_CAPTIONS:
            continue
        stamp = datetime.fromisoformat(post["timestamp"])
        if stamp.astimezone(TAIPEI).date() == today:
            return True
    return False
