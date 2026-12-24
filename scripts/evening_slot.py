"""Hold an early run until 20:30 Taipei. GitHub starts cron runs at unpredictable times."""
from __future__ import annotations

import math
import time
from datetime import datetime, time as clock
from zoneinfo import ZoneInfo

TAIPEI = ZoneInfo("Asia/Taipei")
OPENS = clock(20, 30)
CLOSES = clock(23, 45)
# GitHub stops a job after six hours, so earlier runs leave the evening to a later one.
EARLIEST = clock(15, 0)


def open_now(now: datetime) -> bool:
    return OPENS <= now.astimezone(TAIPEI).time() <= CLOSES


def seconds_to_wait(now: datetime) -> int:
    local = now.astimezone(TAIPEI)
    if not EARLIEST <= local.time() < OPENS:
        return 0
    return math.ceil((datetime.combine(local.date(), OPENS, TAIPEI) - local).total_seconds())


if __name__ == "__main__":
    if wait := seconds_to_wait(datetime.now(TAIPEI)):
        print(f"等到台北 {OPENS:%H:%M} 再發文，約 {math.ceil(wait / 60)} 分鐘。", flush=True)
        time.sleep(wait)
