"""Reviewed posts for fixed Taipei dates in data/post-queue.json.

Questions earn replies and never carry links. Lists answer them with disclosed offers in the reply.
Run `python -m scripts.post_queue` to read every upcoming post exactly as it will appear.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from affiliate.check_offers import load_catalog, reviewed_catalog
from core.io import DATA, ROOT, load_json

TAIPEI = ZoneInfo("Asia/Taipei")
# Prices and sales counts in a list come from product pages, so they expire.
FACTS_MAX_AGE = timedelta(days=7)
KEYS = {"date", "kind", "text", "topic_tag", "poll", "image", "alt", "items", "facts_checked_on", "also_under"}
CARDS = ROOT / "site" / "cards"


def load_queue() -> list[dict]:
    posts = load_json(DATA / "post-queue.json")["posts"]
    seen = {}
    for post in posts:
        check_entry(post, seen)
        seen[post["date"]] = post
    return posts


def check_entry(post: dict, earlier: dict[str, dict]) -> None:
    def need(ok: object, problem: str) -> None:
        if not ok:
            raise ValueError(f"{post.get('date')}: {problem}")

    need(set(post) <= KEYS and {"date", "kind", "text", "topic_tag"} <= set(post), "unexpected or missing fields")
    need(date.fromisoformat(post["date"]).isoformat() == post["date"], "use an ISO date")
    need(all(day < post["date"] for day in earlier), "keep one post a day, in date order")
    text = post["text"]
    need(text == text.strip() and 1 <= len(text) <= 500, "text needs 1-500 characters")
    need(not re.search(r"https?://|\bwww\.", text), "links belong in the reply")
    need(text not in {p["text"] for p in earlier.values()}, "repeated text")
    need(re.fullmatch(r"[^.&#\r\n\t]{1,50}", post["topic_tag"]), "invalid topic tag")
    if image := post.get("image"):
        need(re.fullmatch(r"[a-z0-9-]+\.png", image) and (CARDS / image).is_file(), "missing card image")
        need(post.get("alt"), "describe the image")
    if "poll" in post:
        options = post["poll"]
        need(2 <= len(options) <= 4 and len(set(options)) == len(options), "polls need 2-4 different options")
        need(all(1 <= len(o) <= 25 for o in options), "poll options need 1-25 characters")
        need(not image, "a poll cannot carry an image")
    if post["kind"] == "question":
        need(not {"items", "facts_checked_on", "also_under"} & set(post), "questions carry no offers")
        return
    need(post["kind"] == "list", "kind must be question or list")
    need("poll" not in post, "lists carry no poll")
    items = post.get("items", [])
    need(2 <= len(items) <= 5, "lists need 2-5 offers")
    need(all(set(i) == {"id", "reason"} and i["reason"].strip() for i in items), "every offer needs a reason")
    need(len({i["id"] for i in items}) == len(items), "repeated offer")
    need(date.fromisoformat(post["facts_checked_on"]).isoformat() <= post["date"], "facts checked too late")
    if under := post.get("also_under"):
        need(earlier.get(under, {}).get("kind") == "question", "also_under must name an earlier question")


def image_url(name: str) -> str:
    base = os.getenv("THEARD_CARD_BASE", "https://raw.githubusercontent.com/xieyaozhong/theard/main/site/cards/")
    return base + name


def queued_post(now: datetime, queue: list[dict] | None = None) -> dict | None:
    """Build today's post, or None if nothing is planned. Raise if an offer or a fact has expired.

    Lists use the last complete catalog review, because a private daily list may cover only some offers.
    Questions need no offers, so an overdue review never stops them.
    """
    today = now.astimezone(TAIPEI).date()
    queue = load_queue() if queue is None else queue
    entry = next((p for p in queue if p["date"] == today.isoformat()), None)
    if entry is None:
        return None
    products = []
    if entry["kind"] == "list":
        if today - date.fromisoformat(entry["facts_checked_on"]) > FACTS_MAX_AGE:
            raise ValueError("Recheck the prices and sales counts in today's list.")
        offers = {p["id"]: p for p in reviewed_catalog(load_catalog(), now)["products"]}
        if closed := [i["id"] for i in entry["items"] if i["id"] not in offers]:
            raise ValueError(f"{len(closed)} offers in today's list are closed or unknown.")
        products = [{**offers[i["id"]], "reason": i["reason"]} for i in entry["items"]]
    post = {
        "id": f"daily-{today}", "caption_source": "queue", "kind": entry["kind"], "caption": entry["text"],
        "topic_tag": entry["topic_tag"], "products": products,
        "similarity_hash": hashlib.sha256(entry["text"].encode()).hexdigest()[:16],
    }
    if "poll" in entry:
        post["poll"] = entry["poll"]
    if "image" in entry:
        post["image"] = {"url": image_url(entry["image"]), "alt": entry["alt"]}
    if "also_under" in entry:
        post["also_under"] = next(p["text"] for p in queue if p["date"] == entry["also_under"])
    return post


def upcoming(today: date) -> list[dict]:
    posts = []
    for entry in load_queue():
        if entry["date"] < today.isoformat():
            continue
        try:
            posts.append(queued_post(datetime.combine(date.fromisoformat(entry["date"]), time(20, 30), TAIPEI)))
        except ValueError as exc:
            print(f"::warning::{entry['date']} 的清單發文前需要重新核對。{exc}")
    return posts


def normalize(text: str) -> str:
    return " ".join(text.split())


def headline(text: str) -> str:
    """The first line still identifies a post after its owner edits the rest on Threads."""
    return normalize(text.strip().partition("\n")[0])


def probe(posts: list[dict]) -> bool:
    """Ask Threads to accept every upcoming post privately. Nothing is published."""
    from scripts.affiliate_preflight import recent_posts
    from scripts.publisher_run import build_reply, extras
    from scripts.threads_publisher import ThreadsPublishError, create_container

    parent = str(recent_posts()[0]["id"])
    accepted = True
    for post in posts:
        try:
            create_container(post["caption"], **extras(post))
            if reply := build_reply(post):
                create_container(reply, reply_to=parent)
        except ThreadsPublishError as exc:
            accepted = False
            print(f"::error::{post['id']} 未通過 Threads 檢查。{exc}")
        else:
            print(f"{post['id']} 通過 Threads 檢查，未公開。")
    return accepted


def main() -> None:
    from scripts.publisher_run import build_reply

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe", action="store_true", help="Create unpublished containers for each post")
    args = parser.parse_args()
    posts = upcoming(datetime.now(TAIPEI).date())
    if args.probe:
        raise SystemExit(0 if probe(posts) else 1)
    for post in posts:
        print(f"===== {post['id']} · {post['kind']} · {post['topic_tag']}\n{post['caption']}")
        for option in post.get("poll", []):
            print(f"  ( ) {option}")
        if "image" in post:
            print(f"[{post['image']['url']}]")
        if reply := build_reply(post):
            print(f"--- reply ({len(reply)} characters)\n{reply}")
        print()


if __name__ == "__main__":
    main()
