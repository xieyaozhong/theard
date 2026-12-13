"""Read public Taiwan RSS feeds. Feed text is evidence, never post copy."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from http.client import HTTPException
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET

_TW = "?hl=zh-TW&gl=TW&ceid=TW:zh-Hant"
FEEDS = {
    "trends": "https://trends.google.com/trending/rss?geo=TW",
    "news": "https://news.google.com/rss" + _TW,
    "entertainment": "https://news.google.com/rss/headlines/section/topic/ENTERTAINMENT" + _TW,
}
MAX_BYTES = 1_048_576
MAX_AGE = timedelta(hours=24)


@dataclass(frozen=True)
class Signal:
    source: str
    title: str
    published: datetime
    traffic: int = 0
    context: str = ""


def _traffic(text: str) -> int:
    match = re.fullmatch(r"([0-9]{1,10})([KM萬]?)\+?", text.strip().upper().replace(",", ""))
    if not match:
        return 0
    scale = {"": 1, "K": 1000, "M": 1_000_000, "萬": 10_000}
    return int(match[1]) * scale[match[2]]


def _parse(source: str, raw: bytes, now: datetime) -> list[Signal]:
    if len(raw) > MAX_BYTES or b"<!DOCTYPE" in raw:
        raise ValueError("Unexpected RSS response")
    root = ET.fromstring(raw)
    results = []
    for item in root.findall("./channel/item"):
        title = " ".join(item.findtext("title", "").split())
        if not title or len(title) > 300:
            continue
        try:
            published = parsedate_to_datetime(item.findtext("pubDate", ""))
            if published.utcoffset() is None or not now - MAX_AGE <= published <= now:
                continue
        except (ValueError, TypeError, OverflowError):
            continue
        related = item.findall(".//{*}news_item_title")[:3]
        context = " | ".join(" ".join(node.text.split())[:300] for node in related if node.text)
        traffic = _traffic(item.findtext("{*}approx_traffic", ""))
        results.append(Signal(source, title, published, traffic, context))
    return results


def fetch_signals(now: datetime) -> tuple[list[Signal], list[str]]:
    """Return recent unique headlines and safe diagnostics for any failed feeds."""
    if now.utcoffset() is None:
        raise ValueError("Expected a timezone-aware timestamp")
    unique: dict[str, Signal] = {}
    warnings = []
    for source, url in FEEDS.items():
        req = Request(url, headers={"User-Agent": "THEARD/1.0 (Taiwan RSS reader)"})
        try:
            with urlopen(req, timeout=8) as response:
                signals = _parse(source, response.read(MAX_BYTES + 1), now)
        except (OSError, HTTPException, ET.ParseError, LookupError, ValueError) as exc:
            warnings.append(f"{source}: feed unavailable ({type(exc).__name__})")
            continue
        if not signals:
            warnings.append(f"{source}: no fresh items")
        for signal in signals:
            key = signal.title.casefold()
            previous = unique.get(key)
            if previous is None or (signal.traffic, signal.published) > (previous.traffic, previous.published):
                unique[key] = signal
    return list(unique.values()), warnings
