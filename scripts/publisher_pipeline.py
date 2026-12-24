from __future__ import annotations

import os
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from affiliate.check_offers import current_catalog
from core.io import PREVIEW, load_json, save_json
from scripts.daily_production import build_daily_previews
from scripts.post_queue import queued_post
from scripts.reply_url_strategy import validate_previews
from scripts.trend_planner import TAIPEI, valid_plan

FORBIDDEN_MAIN = ("shopee", "蝦皮", "分潤", "affiliate", "http://", "https://")


def validate_content(previews: list[dict]) -> list[str]:
    errors: list[str] = []
    seen_hashes: set[str] = set()
    for post in previews:
        caption = str(post.get("caption", ""))
        lowered = caption.lower()
        if not caption:
            errors.append(f"{post.get('id')}: empty caption")
        if any(token in lowered for token in FORBIDDEN_MAIN):
            errors.append(f"{post.get('id')}: main caption contains forbidden commercial/link wording")
        products = post.get("products", [])
        if any(p.get("stock_status") == "unknown" for p in products):
            copy = [caption] + [p.get(k, "") for p in products for k in ("title", "reason")]
            if any(re.search(r"現貨|有貨|有庫存|庫存充足|立即出貨|最後[幾0-9]+件", text) for text in copy):
                errors.append(f"{post.get('id')}: stock claim on an unverified offer")
        h = post.get("similarity_hash")
        if h in seen_hashes:
            errors.append(f"{post.get('id')}: duplicate caption hash")
        seen_hashes.add(h)
    return errors


def run_pipeline() -> dict:
    previews = load_json(PREVIEW / "daily.json", default=[])
    trend_mode = os.getenv("THEARD_TREND_MODE") == "1" or any(
        p.get("caption_source") == "taiwan-trend" for p in previews
    )
    if not previews and not trend_mode:
        previews = build_daily_previews()
    errors = validate_content(previews) + validate_previews(previews)
    queued = any(p.get("caption_source") == "queue" for p in previews)
    if trend_mode or queued:
        now = datetime.now(TAIPEI)
        try:
            if queued:
                valid = len(previews) == 1 and previews[0] == queued_post(now)
            else:
                valid = len(previews) == 1 and valid_plan(previews[0], current_catalog(now), now)
        except (FileNotFoundError, ValueError, KeyError, TypeError):
            valid = False
        if not valid:
            errors.append("Expected today's reviewed post, or one fresh trend with four eligible offers.")
    report = {
        "status": "BLOCKED" if errors else "READY_TO_PUBLISH",
        "preview_count": len(previews),
        "errors": errors,
        "threads_api_called": False,
    }
    save_json(PREVIEW / "publisher-pipeline-report.json", report)
    return report


def main() -> None:
    report = run_pipeline()
    print("Publisher pipeline status:", report["status"])
    print("Threads API called: no")
    for error in report["errors"]:
        print("-", error)
    raise SystemExit(0 if report["status"] == "READY_TO_PUBLISH" else 1)


if __name__ == "__main__":
    main()
