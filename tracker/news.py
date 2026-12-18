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
COUNTS = HISTORY / "news_counts.json"  # 테마별 하루 기사 수 누적 (뉴스 관심도 기준값용, 90일 보관)
COUNTS_MIN_START = "2026-12-12"  # 수집 방식(검색 1일·30건) 변경일: 이전 날짜는 하루 기사 수가 약 3배 적게 잡혀 섞으면 관심도가 틀어짐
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


def _catchup_days(base: int) -> int:
    """갱신이 멈췄다 다시 시작하면, 멈춘 기간만큼 검색 기간을 늘려 빠진 기사를 채운다 (최대 7일).
    그래서 갱신이 잠시 끊겨도 하루 기사 수(뉴스 관심도 기준)는 초기화되지 않고 이어진다."""
    try:
        last = json.loads(COUNTS.read_text(encoding="utf-8")).get("last_collect")
        gap_h = (datetime.now(KST) - datetime.strptime(last, "%Y-%m-%d %H:%M").replace(tzinfo=KST)).total_seconds() / 3600
    except Exception:  # noqa: BLE001
        return base
    return max(base, min(7, int(gap_h // 24) + 2)) if gap_h > 6 else base


def collect(mk: dict, errors: list[str]) -> dict:
    cfg = mk["news"]
    days, lim = cfg["days"], cfg["max_per_query"]
    cd = _catchup_days(days)
    if cd > days:
        log.info("뉴스 갱신 공백 → 최근 %d일치로 넓혀 다시 받음", cd)
        days, lim = cd, lim * cd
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
    # 설정에서 빠진 테마(옛 테마)의 지난 기사는 버린다
    old["themes"] = [n for n in old.get("themes", []) if n.get("theme") in cfg["theme_queries"]]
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
    update_counts(merged)
    return merged


def update_counts(merged: dict) -> dict:
    """테마별 · 날짜별 중복 제거 기사 수를 쌓는다. 14일 보관분에서 다시 세므로 같은 날은 늘기만 한다.
    start 이전(연속 수집 전) 날짜는 기사 일부만 잡혀 기준값을 왜곡하므로 세지 않는다."""
    today = datetime.now(KST).strftime("%Y-%m-%d")
    c = json.loads(COUNTS.read_text(encoding="utf-8")) if COUNTS.exists() else {}
    start = max(c.get("start") or today, COUNTS_MIN_START)
    days = {d: m for d, m in c.get("days", {}).items() if d >= start}
    new: dict[str, dict[str, int]] = {}
    for n in merged.get("themes", []):
        d = n["time"][:10]
        if start <= d <= today:
            new.setdefault(d, {}).setdefault(n["theme"], 0)
            new[d][n["theme"]] += 1
    for d, m in new.items():
        old = days.get(d, {})
        days[d] = {t: max(v, old.get(t, 0)) for t, v in {**old, **m}.items()}
    cut = (datetime.now(KST) - timedelta(days=90)).strftime("%Y-%m-%d")
    out = {"start": start, "last_collect": datetime.now(KST).strftime("%Y-%m-%d %H:%M"),
           "days": {d: days[d] for d in sorted(days) if d >= cut}}
    COUNTS.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return out


def attention(counts: dict, today: str, cfg: dict) -> dict:
    """테마별 뉴스 관심도: 최근 N일(오늘 제외) 하루 평균 기사 수 ÷ 그 이전 기간 하루 평균. 자기 평소와만 비교한다
    (테마마다 검색어 수가 달라 테마끼리 기사 수를 비교하지 않음). 기사 제목 수만 세며 내용 해석은 하지 않는다."""
    rd, bd, mn = cfg.get("recent_days", 3), cfg.get("base_days", 60), cfg.get("min_base_days", 5)
    days = counts.get("days", {})
    start = max(counts.get("start", today), COUNTS_MIN_START)
    full = [d for d in sorted(days) if start <= d < today]  # 오늘은 수집 중이라 제외
    themes = {t for m in days.values() for t in m}
    recent, base = full[-rd:], full[:-rd][-bd:]
    out = {}
    for t in sorted(themes):
        r = sum(days[d].get(t, 0) for d in recent) / len(recent) if recent else None
        b = sum(days[d].get(t, 0) for d in base) / len(base) if base else None
        ratio = round(r / b, 2) if (r is not None and b and len(base) >= mn) else None
        if ratio is None:
            level = "기준 쌓는 중"
        elif ratio >= cfg.get("high", 2.0):
            level = "크게 늘어남"
        elif ratio >= cfg.get("up", 1.3):
            level = "늘어남"
        elif ratio <= cfg.get("down", 0.7):
            level = "줄어듦"
        else:
            level = "평소 수준"
        last14 = [d for d in sorted(days) if start <= d <= today][-14:]
        out[t] = {"recent": None if r is None else round(r, 1), "base": None if b is None else round(b, 1),
                  "ratio": ratio, "level": level, "base_n": len(base), "min_base": mn,
                  "d": last14, "v": [days[d].get(t, 0) for d in last14]}
    return out
