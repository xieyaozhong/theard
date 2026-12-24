"""Add the reviewed offers below today's question, one hour after it was published.

The question gets its first hour without links. Run this once per question: by the job that follows
its publication, or by hand for a question that is already live.
"""
from __future__ import annotations

import math
import os
import time
from datetime import datetime, timedelta

from scripts.affiliate_preflight import TAIPEI, check_permissions, recent_posts
from scripts.post_queue import headline, queued_post
from scripts.publisher_run import build_follow_up, published_link
from scripts.threads_publisher import ThreadsPublishError
from scripts.threads_reply_publisher import publish_reply

DELAY = timedelta(hours=1)


def add_offers(now: datetime) -> str | None:
    """Return the ID of the new reply, or None if today's post has no offers to add."""
    post = queued_post(now)
    text = build_follow_up(post) if post else ""
    if not text:
        print("今天沒有要補的商品留言。")
        return None
    for live in recent_posts():
        published = datetime.fromisoformat(live["timestamp"]).astimezone(TAIPEI)
        if published.date() == now.date() and headline(live.get("text") or "") == headline(post["caption"]):
            break
    else:
        raise ThreadsPublishError("Today's question is not on Threads. No offers were added.")
    if (wait := (published + DELAY - now).total_seconds()) > 0:
        print(f"提問發出滿一小時後補商品留言，約 {math.ceil(wait / 60)} 分鐘。", flush=True)
        time.sleep(wait)
    return str(publish_reply(str(live["id"]), text)["id"])


def main() -> None:
    try:
        check_permissions(os.environ["THREADS_USER_ID"])
        reply_id = add_offers(datetime.now(TAIPEI))
    except ThreadsPublishError as exc:
        raise SystemExit(f"::error::{exc}") from None
    if reply_id:
        print(f"Published the product reply {reply_id}. Do not run this again today.")
        if summary := os.getenv("GITHUB_STEP_SUMMARY"):
            with open(summary, "a", encoding="utf-8") as handle:
                handle.write(f"已在提問底下補上 {published_link('商品留言', reply_id)}。\n")


if __name__ == "__main__":
    main()
