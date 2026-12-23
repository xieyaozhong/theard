"""Merge today's Shopee observations from stdin. Only eligible IDs leave this machine."""
from __future__ import annotations

import argparse
import csv
import json
import re
import subprocess
import sys
import tempfile
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from core.io import DATA, PREVIEW, load_json

TAIPEI = ZoneInfo("Asia/Taipei")


def _unique_keys(pairs: list[tuple]) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON keys.")
    return result


def _timestamp(value: str, now: datetime) -> datetime:
    if not isinstance(value, str) or not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}(:[0-9]{2}(\.[0-9]{1,7})?)?\+08:00", value
    ):
        raise ValueError("Expected an ISO timestamp with +08:00 offset.")
    checked = datetime.fromisoformat(value)
    if checked.date() != now.date() or checked > now:
        raise ValueError("Observation must be from today in Taipei, not the future.")
    return checked


def _validate(pid: str, stock: str | int, rate: str | None) -> None:
    if not isinstance(pid, str) or not re.fullmatch("[0-9]+", pid):
        raise ValueError("Invalid product ID.")
    if stock not in ("in", "out", "unknown") and not (type(stock) is int and stock >= 0):
        raise ValueError("Expected in, out, unknown or a nonnegative integer.")
    if rate is not None and (
        not isinstance(rate, str) or not re.fullmatch(r"[0-9]+(\.[0-9]+)?%", rate)
        or Decimal(rate[:-1]) > 100
    ):
        raise ValueError("Expected a social media commission percentage or null.")


def _save_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        scratch = Path(tmp.name)
    try:
        scratch.write_text(text, encoding="utf-8", newline="\n")
        scratch.replace(path)
    finally:
        scratch.unlink(missing_ok=True)


def _save(path: Path, data: dict) -> None:
    _save_text(path, json.dumps(data, indent=2) + "\n")


def _previously_out(day: str, candidates: set[str]) -> set[str]:
    """Veto a pending item until a more recent explicit stock check clears it."""
    blocked = set()
    unresolved = set(candidates)
    for path in sorted(PREVIEW.glob("shopee-????-??-??.json"), reverse=True):
        if not unresolved:
            break
        prior_day = path.stem.removeprefix("shopee-")
        if prior_day >= day:
            continue
        stored = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_keys)
        if (not isinstance(stored, dict) or stored.get("date") != prior_day
                or not isinstance(stored.get("items"), dict)):
            raise ValueError("Invalid prior observation history.")
        for pid in unresolved.intersection(stored["items"]):
            item = stored["items"][pid]
            if not isinstance(item, dict) or "stock" not in item:
                raise ValueError("Invalid prior stock state.")
            stock = item["stock"]
            _validate(pid, stock, None)
            if stock == "unknown":
                continue
            unresolved.remove(pid)
            if stock in ("out", 0):
                blocked.add(pid)
    return blocked


def _report(day, products, observations, eligible, pending):
    """Local human-readable summary. No affiliate rates in Actions or Git."""
    path = PREVIEW / "shopee-latest.csv"
    with tempfile.NamedTemporaryFile(dir=PREVIEW, delete=False) as tmp:
        scratch = Path(tmp.name)
    try:
        with scratch.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["台北日期", "商品名稱", "商品編號", "庫存狀態", "可見數量",
                             "社群媒體分潤率", "可供選品", "核對時間"])
            for product in products:
                if product["active"] is not True:
                    continue
                pid = product["id"]
                info = observations.get(pid, {})
                stock = info.get("stock", "unknown")
                state = ("待確認" if stock == "unknown" else
                         "缺貨" if stock in (0, "out") else "有貨")
                status = "是" if pid in eligible else "候補（庫存待查）" if pid in pending else "否"
                writer.writerow([day, product.get("title", pid), pid, state,
                                 stock if type(stock) is int else "", info.get("rate") or "待確認",
                                 status, info.get("checked_at", "")])
        scratch.replace(path)
    except PermissionError:
        print("Local CSV in use. The dated JSON remains available.")
    finally:
        scratch.unlink(missing_ok=True)


def process(batch: dict, now: datetime, *, sync: bool = False,
            allow_unverified_stock: bool = False) -> dict:
    """Keep per-item timestamps to prevent a late batch reviving a stale offer."""
    if now.utcoffset() is None:
        raise ValueError("Expected a timezone-aware clock.")
    now = now.astimezone(TAIPEI)
    day = now.date().isoformat()
    if (not isinstance(batch, dict) or set(batch) != {"checked_at", "items"}
            or not isinstance(batch["items"], list)):
        raise ValueError("Invalid batch format.")
    stamp = _timestamp(batch["checked_at"], now)
    products = load_json(DATA / "affiliate-catalog.json")["products"]
    active = {p["id"] for p in products if p["active"] is True}
    path = PREVIEW / f"shopee-{day}.json"
    observations = {}
    if path.exists():
        stored = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_keys)
        if not isinstance(stored, dict) or stored.get("date") != day or not isinstance(stored.get("items"), dict):
            raise ValueError("Invalid local observation history.")
        observations = stored["items"]
        for pid, item in observations.items():
            if not isinstance(item, dict) or set(item) != {"checked_at", "stock", "rate"}:
                raise ValueError("Invalid stored item.")
            _timestamp(item["checked_at"], now)
            _validate(pid, item["stock"], item["rate"])

    seen = set()
    for row in batch["items"]:
        if not isinstance(row, list) or len(row) != 3:
            raise ValueError("Expected [product ID, stock, rate].")
        pid, stock, rate = row
        _validate(pid, stock, rate)
        if pid not in active or pid in seen:
            raise ValueError("Unreviewed, inactive or duplicate product.")
        seen.add(pid)
        item = {"checked_at": stamp.isoformat(), "stock": stock, "rate": rate}
        if previous := observations.get(pid):
            previous_time = datetime.fromisoformat(previous["checked_at"])
            if previous_time > stamp:
                continue
            # A commission-only refresh must never clear a same-day stockout.
            if stock == "unknown" and (allow_unverified_stock or previous["stock"] in ("out", 0)):
                item["stock"] = previous["stock"]
            if previous_time == stamp and previous != item:
                raise ValueError("Conflicting observations for the same timestamp.")
        observations[pid] = item
    if sync and not observations:
        # An unreadable page is not a sold-out catalog. Keep the last uploaded list.
        raise ValueError("No product was read today. Nothing to sync.")

    eligible = {}
    pending = {}
    unknown = out = zero = 0
    for pid in active.intersection(observations):
        item = observations[pid]
        stock, rate = item["stock"], item["rate"]
        if stock in ("out", 0):
            out += 1
        elif rate is None:
            unknown += 1
        elif Decimal(rate[:-1]) == 0:
            zero += 1
        elif stock == "unknown":
            unknown += 1
            if allow_unverified_stock:
                pending[pid] = Decimal(rate[:-1])
        else:
            eligible[pid] = Decimal(rate[:-1])
    ids = sorted(eligible, key=lambda pid: (eligible[pid], pid), reverse=True)
    payload = {"date": day, "eligible": ids}
    if pending:
        for pid in _previously_out(day, set(pending)):
            del pending[pid]
    if pending:
        payload["pending"] = sorted(pending, key=lambda pid: (pending[pid], pid), reverse=True)
    _save(path, {"date": day, "items": observations})
    _report(day, products, observations, eligible, pending)
    print(f"{day} eligible={len(ids)} out={out} zero={zero} unknown={unknown} "
          f"missing={len(active - observations.keys())} pending={len(pending)}")
    if sync:
        subprocess.run(
            ["gh", "secret", "set", "SHOPEE_DAILY_OFFERS", "--repo", "xieyaozhong/theard"],
            input=json.dumps(payload, separators=(",", ":")), text=True, check=True, timeout=60,
            capture_output=True,
        )
        print("Synced daily eligibility.")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sync", action="store_true", help="Update the GitHub Actions eligibility secret")
    parser.add_argument("--allow-unverified-stock", action="store_true",
                        help="Separately list today's commission-positive offers awaiting inventory checks")
    args = parser.parse_args()
    try:
        batch = json.loads(sys.stdin.read().lstrip("\ufeff"), object_pairs_hook=_unique_keys)
        process(batch, datetime.now(TAIPEI), sync=args.sync,
                allow_unverified_stock=args.allow_unverified_stock)
    except (subprocess.SubprocessError, FileNotFoundError) as exc:
        parser.error(f"Check local files and GitHub CLI. Sync not confirmed ({type(exc).__name__}).")
    except (KeyError, ValueError, OSError, TypeError) as exc:
        parser.error(f"Check the input, catalog and local history. No sync ({type(exc).__name__}).")


if __name__ == "__main__":
    main()
