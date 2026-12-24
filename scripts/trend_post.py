"""Generate and explain one proposed post. This step has no Threads credentials."""
from __future__ import annotations

import argparse
import os
from collections import Counter
from datetime import date, datetime
from pathlib import Path

from affiliate.check_offers import current_catalog
from core.io import PREVIEW, load_json, save_json
from scripts.evening_slot import CLOSES, OPENS, open_now
from scripts.post_queue import queued_post
from scripts.publisher_run import build_reply
from scripts.taiwan_signals import FEEDS, fetch_signals
from scripts.trend_planner import TAIPEI, plan, ranked_scenes, valid_plan

QUIET_DAYS_ALERT = 3


def report(lines: list[str], ready: bool = False) -> None:
    print("\n".join(lines))
    if summary := os.getenv("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a", encoding="utf-8") as fh:
            fh.write("\n\n".join(lines) + "\n")
    if output := os.getenv("GITHUB_OUTPUT"):
        with Path(output).open("a", encoding="utf-8") as fh:
            fh.write(f"ready={str(ready).lower()}\n")


def quiet_days(history: dict[str, str], today: date) -> int:
    """Days since the last recognized daily post. Zero when the history has none to compare."""
    return (today - date.fromisoformat(max(history.values()))).days if history else 0


def prepare(now: datetime, history: dict[str, str], preview: bool, evening_only: bool = False) -> None:
    today = now.astimezone(TAIPEI).date()
    lines = [f"## 每日貼文預覽 · {today}"]
    save_json(PREVIEW / "daily.json", [])
    if not preview and today.isoformat() in history.values():
        report(lines + ["台北時間今天已發過每日貼文，本次略過。"])
        return
    if evening_only and not open_now(now):
        report(lines + [f"只在台北 {OPENS:%H:%M} 到 {CLOSES:%H:%M} 發文，本次略過，等下一次排程。"])
        return
    try:
        post = queued_post(now)
        if not post:
            print("::warning::今天沒有排定貼文，改用趨勢文案。請補充 data/post-queue.json。")
    except ValueError as exc:
        print(f"::warning::今天排定的貼文無法使用，改用趨勢文案。{exc}")
        post = None
    if post:
        save_json(PREVIEW / "daily.json", [post])
        lines += [f"今天排定的{'提問' if post['kind'] == 'question' else '清單'}，主題標籤「{post['topic_tag']}」",
                  "### 主文", post["caption"]]
        lines += [f"投票　{' / '.join(post['poll'])}"] if post.get("poll") else []
        lines += [f"![{post['image']['alt']}]({post['image']['url']})"] if post.get("image") else []
        lines += ["### 留言", build_reply(post).replace("\n", "  \n")] if post["products"] else []
        report(lines, ready=True)
        return
    signals, warnings = fetch_signals(now)
    for warning in warnings:
        print(f"::warning::{warning}")
    counts = Counter(s.source for s in signals)
    lines.append("近 24 小時去重後的資料量　" + " · ".join(
        f"[{key}]({url}) {counts[key]}" for key, url in FEEDS.items()
    ))
    if not signals:
        report(lines + ["沒有取得有效的近期趨勢，已停止發文。"])
        raise SystemExit(1)
    choices = ranked_scenes(signals, now, history)
    catalog = current_catalog(now)
    if (today - date.fromisoformat(catalog["verified_on"])).days > 30:
        print("::warning::商品資料已超過 30 天，請用蝦皮商品推廣匯出檔重新核對。")
    lines.append(f"蝦皮推廣連結匯出日期　{catalog['verified_on']}")
    if choices:
        lines.append("候選情境依熱度、時效及近期發文排序　" + "、".join(
            f"{c.scene.name}（{c.hits} 則）" for c in choices[:4]
        ))
    post = plan(choices, catalog, now)
    if not post:
        report(lines + ["沒有同時符合近期趨勢、文案輪替及四項需求的組合，本次略過。"])
        if not preview and (quiet := quiet_days(history, today)) >= QUIET_DAYS_ALERT:
            # Fail visibly so GitHub notifies the owner.
            print(f"::error::已經 {quiet} 天沒有每日貼文，請檢查情境關鍵字和商品。")
            raise SystemExit(1)
        return
    reply = build_reply(post)
    if not valid_plan(post, catalog, now) or len(reply) > 500 or len(post["caption"]) > 500:
        report(lines + ["文案或商品檢查失敗，已停止發文。"])
        raise SystemExit(1)
    at = datetime.fromisoformat(post["published"]).astimezone(TAIPEI)
    pending = sum(p.get("stock_status") == "unknown" for p in post["products"])
    if pending:
        lines.append(f"本次選品中 {pending} 件庫存待查，已在留言提醒讀者查看商品頁。")
    lines.extend([
        f"**{post['keyword']}**（{post['source']}，台北 {at:%m/%d %H:%M}，共 {post['hits']} 則相關資料）"
        f" → **{post['topic']}**，主題標籤「{post['topic_tag']}」",
        "### 主文", post["caption"], "### 留言", reply.replace("\nhttps://", "  \nhttps://"),
    ])
    save_json(PREVIEW / "daily.json", [post])
    report(lines, ready=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", action="store_true", help="Read verified Threads daily history")
    parser.add_argument("--live", action="store_true", help="Skip preparation if already posted today")
    parser.add_argument("--evening-only", action="store_true", help="Post only during the evening window")
    args = parser.parse_args()
    if args.live and not args.history:
        parser.error("--live requires --history")
    if args.evening_only and not args.live:
        parser.error("--evening-only requires --live")
    history = load_json(PREVIEW / "recent-daily.json") if args.history else {}
    prepare(datetime.now(TAIPEI), history, preview=not args.live, evening_only=args.evening_only)
