"""Reviewed posts in data/post-queue.json. Its owner has approved every text in that file.

`posts` have fixed Taipei dates. `reserve` holds questions for the other days, used in order and only once.
Lists carry disclosed offers in their reply. A question starts without links, and a dated one may have a
`follow_up`: disclosed offers that are added below it one hour later (scripts/follow_up.py).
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
from core.io import DATA, PREVIEW, ROOT, load_json

TAIPEI = ZoneInfo("Asia/Taipei")
# Prices and sales counts in a list come from product pages, so they expire.
FACTS_MAX_AGE = timedelta(days=7)
NEEDED = {"kind", "style", "text", "topic_tag"}
KEYS = NEEDED | {"date", "poll", "image", "alt", "items", "facts_checked_on", "also_under", "follow_up"}
# The tracker compares styles, so every post belongs to one.
STYLES = {"故事", "推薦", "投票", "比賽", "報到", "笑話", "清單"}
CARDS = ROOT / "site" / "cards"


def normalize(text: str) -> str:
    return " ".join(text.split())


def headline(text: str) -> str:
    """The first line still identifies a post after its owner edits the rest on Threads."""
    return normalize(text.strip().partition("\n")[0])


def load_posts() -> tuple[list[dict], list[dict]]:
    """Return the dated posts and the reserve. Raise ValueError on any mistake in the file."""
    data = load_json(DATA / "post-queue.json")
    dated, reserve = data["posts"], data["reserve"]
    seen: dict[str, dict] = {}
    for post in dated:
        check_entry(post, seen)
        seen[post["date"]] = post
    for post in reserve:
        if "date" in post or post.get("kind") != "question":
            raise ValueError("The reserve holds only questions without a date.")
        check_entry(post, {})
    lines = [headline(p["text"]) for p in (*dated, *reserve)]
    if repeated := {line for line in lines if lines.count(line) > 1}:
        raise ValueError(f"Two posts share a first line: {', '.join(sorted(repeated))}")
    return dated, reserve


def load_queue() -> list[dict]:
    return load_posts()[0]


def check_entry(post: dict, earlier: dict[str, dict]) -> None:
    def need(ok: object, problem: str) -> None:
        if not ok:
            raise ValueError(f"{post.get('date', 'reserve')}: {problem}")

    need(set(post) <= KEYS and NEEDED <= set(post), "unexpected or missing fields")
    if "date" in post:
        need(date.fromisoformat(post["date"]).isoformat() == post["date"], "use an ISO date")
        need(all(day < post["date"] for day in earlier), "keep one post a day, in date order")
    need(post["style"] in STYLES and (post["style"] == "清單") == (post["kind"] == "list"), "unknown style")
    text = post["text"]
    need(text == text.strip() and 1 <= len(text) <= 500, "text needs 1-500 characters")
    need(not re.search(r"https?://|\bwww\.", text), "links belong in the reply")
    need(re.fullmatch(r"[^.&#\r\n\t]{1,50}", post["topic_tag"]), "invalid topic tag")
    if image := post.get("image"):
        need(re.fullmatch(r"[a-z0-9-]+\.png", image) and (CARDS / image).is_file(), "missing card image")
        need(post.get("alt"), "describe the image")
    if "poll" in post:
        options = post["poll"]
        need(2 <= len(options) <= 4 and len(set(options)) == len(options), "polls need 2-4 different options")
        need(all(1 <= len(o) <= 25 for o in options), "poll options need 1-25 characters")
        need(not image, "a poll cannot carry an image")

    def check_items(source: dict) -> None:
        items = source.get("items", [])
        need(2 <= len(items) <= 5, "use 2-5 offers")
        need(all(set(i) == {"id", "reason"} and i["reason"].strip() for i in items), "every offer needs a reason")
        need(len({i["id"] for i in items}) == len(items), "repeated offer")
        need(date.fromisoformat(source["facts_checked_on"]).isoformat() <= post["date"], "facts checked too late")

    if post["kind"] == "question":
        need(not {"items", "facts_checked_on", "also_under"} & set(post), "offers belong in follow_up")
        if follow := post.get("follow_up"):
            need("date" in post and set(follow) <= {"lead", "items", "facts_checked_on"}, "invalid follow_up")
            need(re.fullmatch(r"(?!.*https?:)\S.{0,118}\S", follow.get("lead", "開頭")), "invalid follow_up lead")
            check_items(follow)
        return
    need(post["kind"] == "list", "kind must be question or list")
    need(not {"poll", "follow_up"} & set(post), "lists carry no poll or follow_up")
    check_items(post)
    if under := post.get("also_under"):
        need(earlier.get(under, {}).get("kind") == "question", "also_under must name an earlier question")


def image_url(name: str) -> str:
    base = os.getenv("THEARD_CARD_BASE", "https://raw.githubusercontent.com/xieyaozhong/theard/main/site/cards/")
    return base + name


def unused_reserve(reserve: list[dict], today: date) -> list[dict]:
    """Skip questions that Threads already shows. Previews without a history start from the top."""
    history = load_json(PREVIEW / "recent-daily.json", default={})
    used = {caption for caption, day in history.items() if day < today.isoformat()}
    return [p for p in reserve if normalize(p["text"]) not in used]


def queued_post(now: datetime) -> dict | None:
    """Build today's planned post. Use the reserve on other days and when a list has expired."""
    today = now.astimezone(TAIPEI).date()
    queue, reserve = load_posts()
    for entry in [p for p in queue if p["date"] == today.isoformat()] + unused_reserve(reserve, today)[:1]:
        try:
            return build(entry, queue, now)
        except ValueError as exc:
            print(f"::warning::今天的清單無法使用，改用備用題。{exc}")
    return None


def pick_offers(source: dict, now: datetime) -> list[dict]:
    """Raise if an offer or a fact has expired.

    This uses the last complete catalog review, because a private daily list may cover only some offers.
    """
    if now.astimezone(TAIPEI).date() - date.fromisoformat(source["facts_checked_on"]) > FACTS_MAX_AGE:
        raise ValueError("Recheck the prices and sales counts.")
    offers = {p["id"]: p for p in reviewed_catalog(load_catalog(), now)["products"]}
    if closed := [i["id"] for i in source["items"] if i["id"] not in offers]:
        raise ValueError(f"{len(closed)} offers are closed or unknown.")
    return [{**offers[i["id"]], "reason": i["reason"]} for i in source["items"]]


def build(entry: dict, queue: list[dict], now: datetime) -> dict:
    """Raise if a list has expired. A question still goes out without an expired product reply."""
    today = now.astimezone(TAIPEI).date()
    products = pick_offers(entry, now) if entry["kind"] == "list" else []
    post = {
        "id": f"daily-{today}", "caption_source": "queue", "kind": entry["kind"], "style": entry["style"],
        "caption": entry["text"],
        "topic_tag": entry["topic_tag"], "products": products,
        "similarity_hash": hashlib.sha256(entry["text"].encode()).hexdigest()[:16],
    }
    if "poll" in entry:
        post["poll"] = entry["poll"]
    if "image" in entry:
        post["image"] = {"url": image_url(entry["image"]), "alt": entry["alt"]}
    if "also_under" in entry:
        post["also_under"] = next(p["text"] for p in queue if p["date"] == entry["also_under"])
    if follow := entry.get("follow_up"):
        try:
            post["follow_up"] = {"lead": follow.get("lead", ""), "products": pick_offers(follow, now)}
        except ValueError as exc:
            print(f"::warning::{entry['date']} 的商品留言無法使用，只發提問。{exc}")
    return post


def upcoming(today: date) -> list[dict]:
    queue, reserve = load_posts()
    posts = []
    for entry in queue:
        if entry["date"] < today.isoformat():
            continue
        try:
            posts.append(build(entry, queue, datetime.combine(date.fromisoformat(entry["date"]), time(12), TAIPEI)))
        except ValueError as exc:
            print(f"::warning::{entry['date']} 的清單發文前需要重新核對。{exc}")
    now = datetime.combine(today, time(12), TAIPEI)
    for number, entry in enumerate(unused_reserve(reserve, today), start=1):
        posts.append({**build(entry, queue, now), "id": f"reserve-{number}"})
    return posts


def probe(posts: list[dict]) -> bool:
    """Ask Threads to accept every upcoming post privately. Nothing is published."""
    from scripts.affiliate_preflight import recent_posts
    from scripts.publisher_run import build_follow_up, build_reply, extras
    from scripts.threads_publisher import ThreadsPublishError, create_container

    parent = str(recent_posts()[0]["id"])
    accepted = True
    for post in posts:
        try:
            create_container(post["caption"], **extras(post))
            for reply in filter(None, (build_reply(post), build_follow_up(post))):
                create_container(reply, reply_to=parent)
        except ThreadsPublishError as exc:
            accepted = False
            print(f"::error::{post['id']} 未通過 Threads 檢查。{exc}")
        else:
            print(f"{post['id']} 通過 Threads 檢查，未公開。")
    return accepted


def main() -> None:
    from scripts.publisher_run import build_follow_up, build_reply

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe", action="store_true", help="Create unpublished containers for each post")
    args = parser.parse_args()
    posts = upcoming(datetime.now(TAIPEI).date())
    if args.probe:
        raise SystemExit(0 if probe(posts) else 1)
    for post in posts:
        print(f"===== {post['id']} · {post['style']} · {post['topic_tag']}\n{post['caption']}")
        for option in post.get("poll", []):
            print(f"  ( ) {option}")
        if "image" in post:
            print(f"[{post['image']['url']}]")
        if reply := build_reply(post):
            print(f"--- reply ({len(reply)} characters)\n{reply}")
        if reply := build_follow_up(post):
            print(f"--- one hour later ({len(reply)} characters)\n{reply}")
        print()


if __name__ == "__main__":
    main()
