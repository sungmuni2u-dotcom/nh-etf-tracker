"""뉴스 · 주요 인사 발언 수집 (Google 뉴스 RSS). 제목 · 출처 · 시각 · 링크만 저장한다. 해석은 하지 않는다."""
from __future__ import annotations

import json
import logging
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote

import requests

from .config import HISTORY

log = logging.getLogger(__name__)
RSS = {
    "ko": "https://news.google.com/rss/search?q={q}+when:{d}d&hl=ko&gl=KR&ceid=KR:ko",
    "en": "https://news.google.com/rss/search?q={q}+when:{d}d&hl=en-US&gl=US&ceid=US:en",
}
FILE = HISTORY / "news.json"
KST = timezone(timedelta(hours=9))


def fetch(q: str, lang: str, days: int, limit: int) -> list[dict]:
    url = RSS[lang].format(q=quote(q), d=days)
    for attempt in range(3):
        time.sleep(1.0)  # 요청 간격 (과도한 요청 차단 방지)
        r = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0 (nh-etf-tracker)"})
        if r.status_code != 429:
            break
        time.sleep(15 * (attempt + 1))
    r.raise_for_status()
    root = ET.fromstring(r.content)
    items = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        src_el = it.find("source")
        source = (src_el.text or "").strip() if src_el is not None else ""
        if source and title.endswith(" - " + source):
            title = title[: -len(source) - 3]
        try:
            ts = parsedate_to_datetime(it.findtext("pubDate")).astimezone(KST)
        except Exception:  # noqa: BLE001
            continue
        items.append({"title": title, "source": source, "link": it.findtext("link"),
                      "time": ts.strftime("%Y-%m-%d %H:%M"), "lang": lang})
        if len(items) >= limit:
            break
    return items


GT = "https://translate.googleapis.com/translate_a/single"


def _translate(text: str) -> str | None:
    """영문 제목 → 한글 (구글 번역 무료 엔드포인트). 실패하면 None: 화면은 원문 제목을 그대로 보여준다."""
    try:
        r = requests.get(GT, params={"client": "gtx", "sl": "en", "tl": "ko", "dt": "t", "q": text},
                         timeout=10, headers={"User-Agent": "Mozilla/5.0 (nh-etf-tracker)"})
        r.raise_for_status()
        out = "".join(seg[0] for seg in r.json()[0] if seg and seg[0]).strip()
        return out or None
    except Exception:  # noqa: BLE001
        return None


def translate_titles(merged: dict, max_new: int = 200) -> int:
    """영문 기사에 title_ko 를 붙인다. 이미 번역한 제목은 다시 요청하지 않는다. 연속 실패하면 멈춘다."""
    done, fails = 0, 0
    for rows in merged.values():
        for n in rows:
            if n.get("lang") != "en" or n.get("title_ko") or done >= max_new or fails >= 5:
                continue
            ko = _translate(n["title"])
            if ko:
                n["title_ko"], done, fails = ko, done + 1, 0
            else:
                fails += 1
            time.sleep(0.3)
    return done


def _norm(t: str) -> str:
    return re.sub(r"\W+", "", t.lower())[:60]


def collect(mk: dict, errors: list[str]) -> dict:
    cfg = mk["news"]
    days, lim = cfg["days"], cfg["max_per_query"]
    out = {"themes": [], "market": [], "people": []}
    for theme, qs in cfg["theme_queries"].items():
        for q in qs:
            try:
                for n in fetch(q, "ko", days, lim):
                    out["themes"].append({**n, "theme": theme, "kind": "국내"})
            except Exception as e:  # noqa: BLE001
                errors.append(f"뉴스 수집 실패({q}): {e}")
    for m in cfg["market_queries"]:
        try:
            for n in fetch(m["q"], m["lang"], days, lim):
                out["market"].append({**n, "label": m["label"], "kind": "국내" if m["lang"] == "ko" else "해외"})
        except Exception as e:  # noqa: BLE001
            errors.append(f"뉴스 수집 실패({m['q']}): {e}")
    for p in cfg["people"]:
        for q in p["queries"]:
            try:
                for n in fetch(q["q"], q["lang"], days, lim):
                    out["people"].append({**n, "person": p["name"]})
            except Exception as e:  # noqa: BLE001
                errors.append(f"발언 수집 실패({q['q']}): {e}")

    # 중복 제거 + 이전 수집분과 합쳐 14일 보관
    old = json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {}
    cutoff = (datetime.now(KST) - timedelta(days=14)).strftime("%Y-%m-%d")
    merged = {}
    for k in out:
        seen, rows = set(), []
        for n in sorted(out[k] + old.get(k, []), key=lambda x: x["time"], reverse=True):
            key = (_norm(n["title"]), n.get("theme") or n.get("person") or n.get("label"))
            if key in seen or n["time"][:10] < cutoff:
                continue
            seen.add(key)
            rows.append(n)
        merged[k] = rows
    # 지난 수집분의 번역을 이어받고, 새 영문 제목만 번역
    ko = {(_norm(n["title"])): n["title_ko"] for k in old for n in old.get(k, []) if n.get("title_ko")}
    for rows in merged.values():
        for n in rows:
            if n.get("lang") == "en" and not n.get("title_ko") and _norm(n["title"]) in ko:
                n["title_ko"] = ko[_norm(n["title"])]
    n_tr = translate_titles(merged)
    if n_tr:
        log.info("영문 제목 %d건 번역", n_tr)
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps(merged, ensure_ascii=False, indent=1), encoding="utf-8")
    return merged
