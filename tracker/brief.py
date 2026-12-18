"""시황: 최종 갱신 자료로 주요 자산의 현재 상황·추이를 정리한다.

- 숫자(facts)는 갱신 때마다 다시 계산한다 (site/data/hist/*.json 의 장기 시세 사용).
- 해설 문장은 ANTHROPIC_API_KEY 가 있으면 Claude 가 쓰고, 없거나 실패하면 규칙으로 만든다.
- AI 해설은 비용을 줄이려고 하루 두 번만 새로 쓴다: 국내 장 마감 갱신(kr) 때, 미국 장 마감 뒤 첫 글로벌 갱신 때.
- 정보 제공용: 매수·매도를 권하는 표현은 금지하고, 걸리면 규칙 문장으로 바꾼다.
"""
from __future__ import annotations

import json
import logging
import os
import re
from datetime import datetime, timedelta, timezone

import numpy as np

from .config import HISTORY, SITE_DATA

log = logging.getLogger(__name__)
KST = timezone(timedelta(hours=9))
BRIEF_FILE = HISTORY / "brief.json"
MODEL = "claude-sonnet-5-5"

# 화면 카드 묶음: (키, 제목, 포함 시리즈)
GROUPS = [
    ("us", "미국 증시", ["sp500", "ndx", "sox", "rut", "vix"]),
    ("kr", "국내 증시", ["kospi", "kosdaq"]),
    ("fx", "환율 · 달러", ["usdkrw", "dxy", "jpykrw"]),
    ("rate", "미국 금리", ["us10y", "us2y", "t10y2y", "us3m"]),
    ("oil", "원유", ["wti"]),
    ("gold", "금", ["gold"]),
]
NAMES = {"sp500": "S&P500", "ndx": "나스닥100", "sox": "필라델피아 반도체", "rut": "러셀2000", "vix": "VIX",
         "kospi": "코스피", "kosdaq": "코스닥", "usdkrw": "원/달러", "dxy": "달러인덱스",
         "us10y": "미국 10년 금리", "wti": "원유(WTI)", "gold": "금",
         "jpykrw": "원/100엔", "cnykrw": "원/위안", "us2y": "미국 2년 금리",
         "t10y2y": "미국 금리차(10년-2년)", "us3m": "미국 3개월 금리"}
UNITS = {"usdkrw": "원", "us10y": "%", "wti": "달러", "gold": "달러", "jpykrw": "원", "cnykrw": "원",
         "us2y": "%", "t10y2y": "%p", "us3m": "%"}
BP = {"us10y", "us2y", "t10y2y", "us3m"}          # 변화를 %가 아니라 bp 로 보는 시리즈

BANNED = re.compile(r"(?<!순)매수(?!세)|(?<!순)매도(?!세)|사세요|파세요|팔아|사야|추천|비중\s*(확대|축소|을 늘|을 줄)|담아|유망|저가\s*매수|목표가|기회(입니다|다)")


def now() -> datetime:
    return datetime.now(KST)


# ───────────────────────── 숫자 ─────────────────────────
def _series(key: str) -> tuple[list[str], np.ndarray] | None:
    p = SITE_DATA / "hist" / f"{key}.json"
    if not p.exists():
        return None
    h = json.loads(p.read_text(encoding="utf-8"))
    d, v = h.get("d") or [], h.get("v") or []
    if len(v) < 30:
        return None
    return d, np.asarray(v, dtype=float)


def _r(x, n=2):
    return None if x is None or not np.isfinite(x) else round(float(x), n)


def series_facts(key: str) -> dict | None:
    s = _series(key)
    if not s:
        return None
    d, v = s
    last = v[-1]
    bp = key in BP

    def chg(n):
        if len(v) <= n:
            return None
        return _r((last - v[-n - 1]) * 100, 0) if bp else _r((last / v[-n - 1] - 1) * 100, 1)

    def ma(n):
        return v[-n:].mean() if len(v) >= n else None

    y = v[-250:]
    hi, lo = y.max(), y.min()
    rets = np.diff(np.log(v[-260:])) if not bp else np.diff(v[-260:])
    vol20 = rets[-20:].std() if len(rets) >= 20 else None
    vol1y = np.median([rets[i - 20:i].std() for i in range(20, len(rets) + 1)]) if len(rets) >= 60 else None
    m20, m60, m120 = ma(20), ma(60), ma(120)
    above = {k: (bool(last > m) if m is not None else None) for k, m in (("ma20", m20), ("ma60", m60), ("ma120", m120))}
    c20, c60 = chg(20), chg(60)
    if above["ma20"] and above["ma60"] and (c60 or 0) > 0:
        trend = "상승 추세"
    elif above["ma20"] is False and above["ma60"] is False and (c60 or 0) < 0:
        trend = "하락 추세"
    elif above["ma60"] and above["ma20"] is False:
        trend = "상승 중 조정"
    elif above["ma60"] is False and above["ma20"]:
        trend = "하락 중 반등"
    else:
        trend = "횡보"
    return {
        "key": key, "name": NAMES.get(key, key), "unit": UNITS.get(key, ""), "asof": d[-1], "last": _r(last, 2),
        "chg_1d": chg(1), "chg_5d": chg(5), "chg_20d": c20, "chg_60d": c60, "chg_250d": chg(250),
        "chg_unit": "bp" if bp else "%",
        **above, "trend": trend,
        "from_1y_high": _r((last - hi) * 100, 0) if bp else _r((last / hi - 1) * 100, 1),   # bp 시리즈는 bp 차이
        "from_1y_low": _r((last - lo) * 100, 0) if bp else _r((last / lo - 1) * 100, 1),
        "pos_1y": _r((last - lo) / (hi - lo) * 100 if hi > lo else 50, 0),   # 1년 범위 안 위치 (0=최저, 100=최고)
        "vol_ratio": _r(vol20 / vol1y, 2) if vol20 and vol1y else None,      # 최근 20일 변동성 ÷ 1년 보통 수준
        "spark": [_r(x, 4) for x in v[-120:]],
    }


def collect_facts(latest: dict) -> dict:
    series = {k: f for g in GROUPS for k in g[2] if (f := series_facts(k))}
    dom = latest.get("domestic") or {}
    gl = latest.get("global") or {}
    flows = {
        "foreign_20d_eok": _r((dom.get("foreign_20d") or 0) / 1e8, 0) if dom.get("foreign_20d") is not None else None,
        "inst_20d_eok": _r((dom.get("inst_20d") or 0) / 1e8, 0) if dom.get("inst_20d") is not None else None,
        "adr_kospi": dom.get("adr_kospi"), "adr_kosdaq": dom.get("adr_kosdaq"),
        "market_value_vs20_pct": dom.get("market_value_vs20"),
    }
    countries = [{"name": c["name"], "chg_1d": c.get("chg_1d"), "chg_20d": c.get("chg_20d"), "above_ma60": c.get("above_ma60")}
                 for c in gl.get("countries", [])]
    themes = [{"theme": t["theme"], "status": t["status"], "score": t.get("score")}
              for t in (latest.get("themes") or []) if not t.get("broad") and t.get("status") in ("유입 확인", "유입 초기", "이탈")][:10]
    reg = latest.get("regime") or {}
    return {
        "series": series, "flows": flows, "countries": countries, "themes": themes,
        "regime": {"label": reg.get("label"), "score": reg.get("score"), "parts": reg.get("parts")},
        "kr_asof": latest.get("kr_asof"), "global_updated": latest.get("global_updated"),
    }


# ───────────────────────── 규칙 문장 ─────────────────────────
def _fmt_chg(f, k):
    v = f.get(k)
    if v is None:
        return "–"
    return f"{v:+.0f}bp" if f["chg_unit"] == "bp" else f"{v:+.1f}%"


def pos_words(pos) -> str | None:
    """1년 범위 안 위치(0=1년 최저 ~ 100=1년 최고)를 쉬운 말로. AI·규칙 문장 모두 숫자 대신 이 말을 쓴다."""
    if pos is None:
        return None
    return ("1년 중 가장 낮은 수준 근처" if pos <= 10 else "1년 중 낮은 편" if pos <= 35 else "1년 중 중간쯤" if pos < 65
            else "1년 중 높은 편" if pos < 90 else "1년 중 가장 높은 수준 근처")


def _line(f: dict) -> str:
    """규칙 문장: 숫자는 표에 있으니 추세·위치·변동성을 말로."""
    where = pos_words(f.get("pos_1y")) or "1년 범위 정보 없음"
    vol = f.get("vol_ratio")
    vtxt = ", 최근 흔들림이 평소보다 큼" if vol and vol >= 1.3 else ", 최근 흔들림이 평소보다 작음" if vol and vol <= 0.7 else ""
    return f"{f['name']}: {f['trend']}(한 달 {_fmt_chg(f, 'chg_20d')}), {where}에 있음{vtxt}."


def _flow(eok) -> str:
    if eok is None:
        return "–"
    a = abs(eok)
    amt = f"{a / 1e4:,.2f}조" if a >= 1e4 else f"{a:,.0f}억"
    return f"{amt} 순매수" if eok >= 0 else f"{amt} 순매도"


def rule_brief(facts: dict) -> dict:
    S = facts["series"]
    secs = []
    for key, title, keys in GROUPS:
        fs = [S[k] for k in keys if k in S]
        if not fs:
            continue
        text = " ".join(_line(f) for f in fs[:3])
        if key == "kr" and facts["flows"].get("foreign_20d_eok") is not None:
            fl = facts["flows"]
            text += f" 최근 20일 외국인 {_flow(fl['foreign_20d_eok'])}, 기관 {_flow(fl['inst_20d_eok'])}."
        secs.append({"key": key, "state": fs[0]["trend"], "text": text})
    reg = facts["regime"]
    summary = []
    for k in ("sp500", "kospi", "usdkrw", "us10y", "wti", "gold"):
        if k in S:
            f = S[k]
            summary.append(f"{f['name']}: {f['trend']}, 한 달 {_fmt_chg(f, 'chg_20d')}.")
    fl = facts["flows"]
    if fl.get("foreign_20d_eok") is not None:
        summary.append(f"최근 20일 외국인 {_flow(fl['foreign_20d_eok'])}, 기관 {_flow(fl['inst_20d_eok'])}.")
    us, kr = S.get("sp500"), S.get("kospi")
    head = [f"시장 국면 '{reg['label']}'({reg.get('score')}점)"] if reg.get("label") else []
    if us and kr:
        head.append(f"미국 증시 {us['trend']}, 국내 증시 {kr['trend']}")
    return {"headline": " · ".join(head) or "시장 요약", "summary": summary, "sections": secs,
            "links": [], "watch": []}


# ───────────────────────── AI 문장 ─────────────────────────
SYSTEM = """당신은 한국 직장인 퇴직연금 가입자를 위한 시장 정보 사이트의 '시황' 작성자입니다.
주어진 숫자와 뉴스 제목만 근거로, 지금 시장이 어떤 상태인지 쉽고 정확하게 한국어로 정리합니다.

규칙:
- 사실 서술만 합니다. 매수·매도·비중 조절·종목이나 ETF 추천, '기회', '유망', '사야/팔아야' 같은 권유 표현은 절대 쓰지 않습니다.
  수급을 말할 때는 '순매수/순매도'라는 단어만 씁니다.
- 앞으로의 가격을 단정하지 않습니다. '~할 것이다' 대신 '~로 이어지는지 지켜볼 부분' 정도로 씁니다.
- 숫자는 입력에 있는 값만 씁니다. 새 숫자를 만들거나 반올림 외로 바꾸지 않습니다.
- 뉴스 제목은 배경 설명으로만 쓰고, 출처가 제목뿐임을 감안해 단정하지 않습니다.
- 문장은 짧고 평이하게. 전문 용어는 한 번 풀어 씁니다(예: 'VIX(변동성 지수)').
- '위치 23', '1.3배' 같은 계산용 숫자는 쓰지 않습니다. 1년 중 수준은 level_1y 의 말(예: '1년 중 낮은 편')로, 흔들림은 '평소보다 크게/작게 흔들림'처럼 말로 씁니다.
- 입력 숫자 뜻: chg_5d/20d/60d/250d = 1주/1개월/3개월/1년 변화(금리는 bp), level_1y = 1년 최저~최고 사이 어디쯤인지(쉬운 말, 그대로 씀),
  vol_ratio = 최근 변동성 ÷ 1년 보통 수준, ma20/ma60/ma120 = 이동평균선 위(true)/아래(false), flows의 억 단위는 최근 20거래일 합계."""

SCHEMA = {
    "type": "object",
    "properties": {
        "headline": {"type": "string", "description": "지금 시장을 한 문장(40자 안팎)으로"},
        "summary": {"type": "array", "items": {"type": "string"}, "description": "핵심 3~5줄"},
        "sections": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "key": {"type": "string", "enum": [g[0] for g in GROUPS]},
                "state": {"type": "string", "description": "2~8자 상태 표현 (예: 상승 추세, 숨 고르기, 급등 뒤 조정)"},
                "text": {"type": "string", "description": "2~4문장: 현재 수준, 최근 추이, 배경"},
            },
            "required": ["key", "state", "text"], "additionalProperties": False}},
        "links": {"type": "array", "items": {"type": "string"},
                  "description": "자산 사이 연결이 지금 어떻게 나타나는지 2~4줄 (예: 금리 하락과 달러 약세가 같이 나타남)"},
        "watch": {"type": "array", "items": {"type": "string"}, "description": "앞으로 지켜볼 지표·변수 2~4개 (권유 아님)"},
        "changes": {"type": "array", "items": {"type": "string"},
                    "description": "직전 해설과 비교해 달라진 흐름 2~3줄. 직전 해설이 없으면 빈 배열"},
    },
    "required": ["headline", "summary", "sections", "links", "watch", "changes"],
    "additionalProperties": False,
}


def _news_lines(latest: dict) -> list[str]:
    n = latest.get("news") or {}
    out = []
    for x in (n.get("market") or [])[:15]:
        out.append(f"[시장·{x.get('time', '')[:10]}] {x.get('title_ko') or x.get('title')} ({x.get('source', '')})")
    for x in (n.get("people") or [])[:10]:
        out.append(f"[발언·{x.get('person', '')}·{x.get('time', '')[:10]}] {x.get('title_ko') or x.get('title')}")
    return out


def _compact(facts: dict) -> dict:
    f = json.loads(json.dumps(facts))
    for s in f["series"].values():
        s.pop("spark", None)
        s["level_1y"] = pos_words(s.pop("pos_1y", None))   # '위치 23' 같은 숫자 대신 쉬운 말만 넘긴다
    return f


def _bad(b: dict) -> str | None:
    txt = json.dumps(b, ensure_ascii=False)
    m = BANNED.search(txt)
    return m.group(0) if m else None


def ai_brief(facts: dict, latest: dict, prev_ai: dict | None = None) -> dict | None:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return None
    try:
        import anthropic
    except ImportError:
        log.warning("anthropic 패키지가 없어 규칙 시황으로 대체")
        return None
    client = anthropic.Anthropic(timeout=240.0)
    user = ("오늘 날짜(한국): " + now().strftime("%Y-%m-%d %H:%M") + "\n\n[숫자]\n"
            + json.dumps(_compact(facts), ensure_ascii=False) + "\n\n[최근 뉴스 제목]\n" + "\n".join(_news_lines(latest))
            + ("\n\n[직전 해설 · " + str(prev_ai.get("time", "")) + "]\n" + json.dumps(
                {"headline": prev_ai.get("headline"), "summary": prev_ai.get("summary"),
                 "sections": [{"key": x.get("key"), "state": x.get("state")} for x in prev_ai.get("sections") or []]},
                ensure_ascii=False) if prev_ai else "\n\n[직전 해설 없음]")
            + "\n\n위 자료로 시황을 정리하세요. changes 에는 직전 해설과 비교해 달라진 흐름을 씁니다. sections 는 " + ", ".join(f"{g[0]}({g[1]})" for g in GROUPS) + " 를 모두 다룹니다.")
    note = ""
    for attempt in range(2):
        try:
            resp = client.beta.messages.create(
                model=MODEL, max_tokens=16000,
                betas=["server-side-fallback-2026-07-01"], fallbacks="default",
                output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
                system=SYSTEM,
                messages=[{"role": "user", "content": user + note}],
            )
        except anthropic.APIStatusError as e:
            log.warning("시황 AI 호출 실패 (%s): %s", e.status_code, e.message)
            return None
        except anthropic.APIConnectionError as e:
            log.warning("시황 AI 연결 실패: %s", e)
            return None
        if resp.stop_reason in ("refusal", "max_tokens"):
            log.warning("시황 AI 응답 중단: %s", resp.stop_reason)
            return None
        text = next((b.text for b in resp.content if b.type == "text"), "")
        try:
            b = json.loads(text)
        except json.JSONDecodeError:
            log.warning("시황 AI 응답 형식 오류")
            return None
        bad = _bad(b)
        if not bad:
            b["model"] = resp.model
            return b
        log.warning("시황 AI 문장에 권유성 표현(%s) — 다시 요청", bad)
        note = f"\n\n주의: 직전 답에 '{bad}' 같은 권유성 표현이 있었습니다. 사실 서술로만 다시 쓰세요."
    return None


# ───────────────────────── 갱신 ─────────────────────────
def _ai_due(prev: dict, mode: str) -> bool:
    """AI 해설을 새로 쓸 때인지: 국내 갱신(kr/all) 때, 또는 미국 장 마감(06:30 KST) 뒤 첫 글로벌 갱신 때."""
    if mode in ("kr", "all"):
        return True
    if mode != "global":
        return False
    t = now()
    if t.hour * 60 + t.minute < 6 * 60 + 30:
        return False
    last = (prev.get("ai") or {}).get("time")
    cut = t.replace(hour=6, minute=30, second=0, microsecond=0).strftime("%Y-%m-%d %H:%M")
    return not last or last < cut


def update(mode: str, latest: dict, warnings: list[str] | None = None) -> dict:
    prev = json.loads(BRIEF_FILE.read_text(encoding="utf-8")) if BRIEF_FILE.exists() else {}
    facts = collect_facts(latest)
    out = {"updated": now().strftime("%Y-%m-%d %H:%M"), "facts": facts, "rule": rule_brief(facts), "ai": prev.get("ai"),
           "archive": prev.get("archive") or []}
    if prev.get("ai_fail_since"):
        out["ai_fail_since"] = prev["ai_fail_since"]
    if _ai_due(prev, mode):
        b = ai_brief(facts, latest, prev.get("ai"))
        if b:
            old = prev.get("ai")
            if old and old.get("time"):   # 지난 해설은 7일(최대 14개)만 보관: 제목·요약만
                out["archive"] = ([{"time": old["time"], "headline": old.get("headline"), "summary": old.get("summary")}]
                                  + out["archive"])[:14]
            out["ai"] = {**b, "time": now().strftime("%Y-%m-%d %H:%M"), "kr_asof": facts.get("kr_asof")}
            out.pop("ai_fail_since", None)
        elif os.environ.get("ANTHROPIC_API_KEY"):
            out["ai_fail_since"] = prev.get("ai_fail_since") or now().strftime("%Y-%m-%d %H:%M")   # 화면 상단 안내용
        if not b and os.environ.get("ANTHROPIC_API_KEY") and warnings is not None:
            warnings.append("시황 AI 해설을 만들지 못해 이전 해설(또는 규칙 문장)을 표시")
    BRIEF_FILE.parent.mkdir(parents=True, exist_ok=True)
    BRIEF_FILE.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out
