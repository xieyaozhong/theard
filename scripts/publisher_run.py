from __future__ import annotations

import argparse
import os
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.io import PREVIEW, load_json, save_json
from scripts.affiliate_preflight import TAIPEI, already_posted, check_permissions, recent_posts
from scripts.publisher_pipeline import run_pipeline
from scripts.threads_publisher import ThreadsPublishError, create_text_container, publish_text
from scripts.threads_reply_publisher import publish_reply

CONFIRMATION = "PUBLISH_THREADS_NOW"


def build_reply(post: dict) -> str:
    if post.get("caption_source") == "taiwan-trend":
        entries = [
            f"{p['title']}｜{p['reason']}\n{p['reply_url']}" for p in post["products"]
        ]
        return "以下是蝦皮分潤連結，透過連結購買我可能獲得佣金。\n\n" + "\n\n".join(entries)

    labels = ("第一個", "第二個", "第三個", "第四個")
    links = "\n\n".join(
        f"{label}\n{product['reply_url']}"
        for label, product in zip(labels, post["products"])
    )
    disclosure = (
        "以下是蝦皮分潤連結，透過連結購買，我可能獲得佣金。"
        "價格與活動以商品頁為準。"
    )
    return f"{disclosure}\n\n{links}"


def guard_daily(post: dict, *, probe: bool) -> None:
    urls = [item["reply_url"] for item in post["products"]]
    if len(urls) != 4 or len(set(urls)) != 4 or any(
        not re.fullmatch(r"https://s\.shopee\.tw/[a-zA-Z0-9_-]+", url) for url in urls
    ):
        raise ThreadsPublishError("Expected four unique Taiwan Shopee short links.")
    reply = build_reply(post)
    if len(reply) > 500 or len(post["caption"]) > 500:
        raise ThreadsPublishError("Daily post or reply is too long.")
    check_permissions(os.environ.get("THREADS_USER_ID", ""))
    posts = recent_posts()
    duplicate = already_posted(posts, datetime.now(TAIPEI).date())
    if probe:
        if not posts:
            raise ThreadsPublishError("No existing post available to test a reply.")
        create_text_container(reply, reply_to=str(posts[0]["id"]))
        print("Reply container FINISHED. No publishing endpoint called.")
        print(f"Existing daily post detected today: {duplicate}")
        return
    if duplicate:
        raise ThreadsPublishError("Daily post already exists today. Inspect its reply. No repost.")


def send_pair(post: dict) -> dict:
    main_result = publish_text(post["caption"])
    parent_id = str(main_result["id"])
    print(f"Published parent {parent_id}. Do not repeat this post.", flush=True)
    try:
        reply_result = publish_reply(parent_id, build_reply(post))
    except ThreadsPublishError as exc:
        raise ThreadsPublishError(
            f"Parent {parent_id} is live. Check its reply before any manual recovery. {exc}"
        ) from None
    print(f"Published reply {reply_result['id']}.")
    return {"preview_id": post["id"], "post": main_result, "reply": reply_result}


def main() -> None:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--publish", action="store_true")
    mode.add_argument("--probe-reply", action="store_true")
    parser.add_argument("--confirm", default="")
    args = parser.parse_args()

    report = run_pipeline()
    if report["status"] != "READY_TO_PUBLISH":
        print("Publisher run status: BLOCKED")
        raise SystemExit(1)

    if not (args.publish or args.probe_reply):
        print("Publisher run status: READY_TO_PUBLISH")
        print("Threads API called: no")
        return

    if args.publish and args.confirm != CONFIRMATION:
        print("Refusing real publish: missing exact confirmation phrase")
        raise SystemExit(2)

    previews = load_json(PREVIEW / "daily.json")
    demo_urls = [
        product["reply_url"]
        for post in previews
        for product in post["products"]
        if "keyword=product-" in product.get("reply_url", "")
    ]
    if demo_urls:
        print("Refusing real publish: demo Shopee URLs must be replaced with verified product/affiliate links")
        raise SystemExit(3)

    if (args.probe_reply or os.getenv("THEARD_LINK_POOL_MODE") == "1"
            or os.getenv("THEARD_TREND_MODE") == "1"
            or any(p.get("caption_source") == "taiwan-trend" for p in previews)):
        if len(previews) != 1:
            raise ThreadsPublishError("Expected exactly one daily post.")
        guard_daily(previews[0], probe=args.probe_reply)
        if args.probe_reply:
            return
    results = [send_pair(post) for post in previews]
    save_json(PREVIEW / "publisher-live-result.json", results)
    print(f"Published {len(results)} Threads posts with replies")


if __name__ == "__main__":
    try:
        main()
    except ThreadsPublishError as exc:
        raise SystemExit(str(exc)) from None
