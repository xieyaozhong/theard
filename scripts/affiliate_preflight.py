"""Run before sending any daily post, using only the configured tester account."""
from __future__ import annotations

import os
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from core.io import PREVIEW, save_json
from scripts.affiliate_scenes import CAPTION_SCENES
from scripts.daily_production import LINK_POOL_CAPTIONS
from scripts.post_queue import headline, load_posts, normalize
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


def daily_history(posts: list[dict]) -> dict[str, str]:
    """Keep only recognized captions and their most recent Taipei date."""
    known = {normalize(text) for text in (*LINK_POOL_CAPTIONS, *CAPTION_SCENES)}
    dated, reserve = load_posts()
    reviewed = {headline(p["text"]): normalize(p["text"]) for p in (*dated, *reserve)}
    history = {}
    for post in posts:
        text = post.get("text") or ""
        # Keep the reviewed wording, so an edited post still counts as used.
        text = reviewed.get(headline(text), normalize(text))
        if text not in known and text not in reviewed.values():
            continue
        stamp = datetime.fromisoformat(post["timestamp"])
        if stamp.utcoffset() is None:
            raise ThreadsPublishError("Missing timezone for a recent daily post.")
        day = stamp.astimezone(TAIPEI).date().isoformat()
        history[text] = max(history.get(text, ""), day)
    return history


def already_posted(posts: list[dict], today: date) -> bool:
    return today.isoformat() in daily_history(posts).values()


if __name__ == "__main__":
    save_json(PREVIEW / "recent-daily.json", daily_history(recent_posts()))
