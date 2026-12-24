"""Rank evidenced Taiwan topics, then fill one scene's four distinct needs."""
from __future__ import annotations

import hashlib
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime
from math import log10
from zoneinfo import ZoneInfo

from scripts.affiliate_scenes import CAPTION_SCENES, SCENES, Scene, topic_tag
from scripts.taiwan_signals import FEEDS, MAX_AGE, Signal

TAIPEI = ZoneInfo("Asia/Taipei")
SHORT_URL = re.compile(r"https://s\.shopee\.tw/[a-zA-Z0-9_-]+")
EXCLUDE = re.compile(
    r"死|傷亡|受傷|病逝|墜|失蹤|追悼|意外|事故|車禍|地震|火災|災情|救災|罹難|遇難|淹水|土石流|"
    r"暴力|攻擊|衝突|恐攻|戰爭|空襲|持刀|槍擊|爆炸|殺|騷擾|性侵|詐騙|犯罪|違規|逮捕|判刑|"
    r"停駛|延誤|取消|停班|停課|選舉|政黨|立委|議員|政治|總統|股價|投資|賭|運彩|下注|"
    r"開箱|業配|折扣碼|贊助內容|裸照|走光|醜聞|外遇|身亡|重病|疫情|解褲|"
    r"房市|樓市|房價|買氣|景氣|股市|股息|台股|臺股|通膨|通脹|政局|經濟|局長|市長|"
    r"砍|刺傷|遭刺|傷人|傷者|傷勢|恐嚇|嫌犯|通緝|霸凌|性騷|猥褻|偷拍|送醫|命危|搶救|昏迷|倒地|OHCA|輕生|"
    r"逝|過世|離世|辭世|悼|癌|脫軌|出軌|跳軌|追撞|翻車|驚魂|故障|停電|罷工|癱瘓|撤離|"
    r"\b(death|killed|injury|injured|arrest|attack|war|tragedy|betting|shooting|odds)\b", re.I,
)


@dataclass
class Candidate:
    scene: Scene
    score: float
    evidence: Signal
    keyword: str
    hits: int
    caption: str


def ranked_scenes(signals: list[Signal], now: datetime, history: dict[str, str]) -> list[Candidate]:
    """History maps only known daily captions to their latest Taipei date."""
    today = now.astimezone(TAIPEI).date()
    recent = {text: (today - date.fromisoformat(day)).days for text, day in history.items()
              if text in CAPTION_SCENES}
    days = {text: age for text, age in recent.items() if 0 <= age < 14}
    used = Counter(category for text, age in days.items() if age <= 2
                   for category in CAPTION_SCENES[text].needs)
    fresh = {s.title.casefold(): s for s in signals
             if s.source in FEEDS and now - MAX_AGE <= s.published <= now
             and not EXCLUDE.search(s.title + " " + s.context)}
    choices = []
    for scene in SCENES:
        matches = []
        for signal in fresh.values():
            # A related headline may describe something else. Only match the main title.
            match = re.search(scene.pattern, signal.title, re.I)
            if not match:
                continue
            # Generic temperature words in longer stories can be figurative.
            if (match.group() in {"降溫", "高溫", "低溫", "轉冷", "轉涼", "寒意", "熱浪"}
                    and len(signal.title) > 6
                    and not re.search(r"天氣|氣象|氣溫|冷|溫度|熱|週|天|今|明|度|風|雨|冬|夏|午後|清晨|晚上|預報", signal.title)):
                continue
            age_hours = (now - signal.published).total_seconds() / 3600
            strength = 24 - age_hours
            if signal.source == "trends":
                strength += 25 + 8 * log10(max(1, signal.traffic))
            matches.append((strength, signal, match.group()))
        # A single ordinary news story is insufficient evidence of a trend.
        if not matches or (len(matches) < 2 and matches[0][1].source != "trends"):
            continue
        score, best, keyword = max(matches, key=lambda x: x[0])
        score += min(5, len(matches) - 1) * 4
        score += 6 * (len({m[1].source for m in matches}) - 1)
        score -= sum(4 for category in scene.needs if used[category])
        eligible = [text for text in scene.captions if text not in days]
        if not eligible:
            continue
        last = min((days[c] for c in scene.captions if c in days), default=14)
        if last <= 3:
            score -= 75
        # Rotate openings, with a stable same-day choice even on a workflow retry.
        caption = eligible[today.toordinal() % len(eligible)]
        choices.append(Candidate(scene, score, best, keyword, len(matches), caption))
    return sorted(choices, key=lambda x: x.score, reverse=True)


def match_products(scene: Scene, catalog: dict, today: date) -> list[dict]:
    selected = []
    for category, reason in scene.needs.items():
        offers = [p for p in catalog["products"]
                  if p["active"] is True and p["category"] == category
                  and p["title"].strip() and SHORT_URL.fullmatch(p["reply_url"])]
        if not offers:
            return []
        # The daily list is sorted by rate, only within a matching need.
        product = offers[0] if "checked_on" in catalog else offers[today.toordinal() % len(offers)]
        selected.append({**product, "reason": reason})
    for field in ("id", "category", "reply_url"):
        if len({p[field] for p in selected}) != 4:
            return []
    return selected


def plan(choices: list[Candidate], catalog: dict, now: datetime) -> dict | None:
    today = now.astimezone(TAIPEI).date()
    for choice in choices:
        products = match_products(choice.scene, catalog, today)
        if products:
            return {
                "id": f"daily-{today}", "topic": choice.scene.name,
                "caption": choice.caption, "caption_source": "taiwan-trend",
                "topic_tag": topic_tag(choice.scene, choice.keyword),
                "similarity_hash": hashlib.sha256(choice.caption.encode()).hexdigest()[:16],
                "source": choice.evidence.source, "keyword": choice.keyword,
                "published": choice.evidence.published.isoformat(), "hits": choice.hits,
                "catalog_date": catalog["verified_on"], "products": products,
                "checked_on": catalog.get("checked_on"),
            }
    return None


def valid_plan(post: dict, catalog: dict, now: datetime) -> bool:
    """Reject stale previews, changed tips, or unrelated/substituted offers at send time."""
    today = now.astimezone(TAIPEI).date()
    scene = CAPTION_SCENES.get(post.get("caption"))
    if not scene or post.get("topic") != scene.name or post.get("source") not in FEEDS:
        return False
    try:
        stamp = datetime.fromisoformat(post["published"])
        minimum = 1 if post["source"] == "trends" else 2
        if not (now - MAX_AGE <= stamp <= now and post["hits"] >= minimum):
            return False
        if not re.fullmatch(scene.pattern, post["keyword"], re.I):
            return False
        if post["topic_tag"] != topic_tag(scene, post["keyword"]):
            return False
    except (ValueError, TypeError, KeyError):
        return False
    expected = match_products(scene, catalog, today)
    return bool(expected and post.get("id") == f"daily-{today}"
                and post.get("caption_source") == "taiwan-trend"
                and post.get("catalog_date") == catalog["verified_on"]
                and post.get("checked_on") == catalog.get("checked_on")
                and post.get("products") == expected)
