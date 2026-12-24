"""Hold an early run until the posting time in data/post-queue.json (`post_at`, Taipei).

GitHub starts cron runs at unpredictable times, so early runs wait and late ones post at once.
"""
from __future__ import annotations

import math
import time
from datetime import datetime, time as clock, timedelta
from zoneinfo import ZoneInfo

from core.io import DATA, load_json

TAIPEI = ZoneInfo("Asia/Taipei")
EARLIEST, LATEST, CLOSES = clock(18, 0), clock(22, 30), clock(23, 45)
# GitHub stops a job after six hours, so earlier runs leave the evening to a later one.
LONGEST_WAIT = timedelta(hours=5, minutes=30)


def opens() -> clock:
    at = clock.fromisoformat(load_json(DATA / "post-queue.json")["post_at"])
    if not EARLIEST <= at <= LATEST:
        raise ValueError(f"post_at must be between {EARLIEST:%H:%M} and {LATEST:%H:%M}.")
    return at


def open_now(now: datetime) -> bool:
    return opens() <= now.astimezone(TAIPEI).time() <= CLOSES


def seconds_to_wait(now: datetime) -> int:
    local = now.astimezone(TAIPEI)
    wait = datetime.combine(local.date(), opens(), TAIPEI) - local
    return math.ceil(wait.total_seconds()) if timedelta() < wait <= LONGEST_WAIT else 0


if __name__ == "__main__":
    if wait := seconds_to_wait(datetime.now(TAIPEI)):
        print(f"等到台北 {opens():%H:%M} 再發文，約 {math.ceil(wait / 60)} 分鐘。", flush=True)
        time.sleep(wait)
