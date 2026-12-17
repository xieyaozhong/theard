"""Generate and explain one proposed post. This step has no Threads credentials."""
from __future__ import annotations

import argparse
import os
from collections import Counter
from datetime import date, datetime
from pathlib import Path

from affiliate.check_offers import current_catalog
from core.io import PREVIEW, load_json, save_json
from scripts.publisher_run import build_reply
from scripts.taiwan_signals import FEEDS, fetch_signals
from scripts.trend_planner import TAIPEI, plan, ranked_scenes, valid_plan


def report(lines: list[str], ready: bool = False) -> None:
    print("\n".join(lines))
    if summary := os.getenv("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a", encoding="utf-8") as fh:
            fh.write("\n\n".join(lines) + "\n")
    if output := os.getenv("GITHUB_OUTPUT"):
        with Path(output).open("a", encoding="utf-8") as fh:
            fh.write(f"ready={str(ready).lower()}\n")


def prepare(now: datetime, history: dict[str, str], preview: bool) -> None:
    today = now.astimezone(TAIPEI).date()
    lines = [f"## 台灣趨勢選品預覽 · {today}"]
    save_json(PREVIEW / "daily.json", [])
    if not preview and today.isoformat() in history.values():
        report(lines + ["台北時間今天已發過每日貼文，本次略過。"])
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
        f" → **{post['topic']}**",
        "### 主文", post["caption"], "### 留言", reply.replace("\nhttps://", "  \nhttps://"),
    ])
    save_json(PREVIEW / "daily.json", [post])
    report(lines, ready=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", action="store_true", help="Read verified Threads daily history")
    parser.add_argument("--live", action="store_true", help="Skip preparation if already posted today")
    args = parser.parse_args()
    if args.live and not args.history:
        parser.error("--live requires --history")
    history = load_json(PREVIEW / "recent-daily.json") if args.history else {}
    prepare(datetime.now(TAIPEI), history, preview=not args.live)
