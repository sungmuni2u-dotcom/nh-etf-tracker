"""테마(산업)별 AI 해설 + 뉴스 논조 (하루 1회, 국내 갱신 뒤 모든 테마를 한 번에).

- 근거 자료만 사용: ① 사이트 수치(테마 판정·점수·가격·자금흐름) ② 테마에 연결한 거시 지표 ③ 최근 테마 뉴스 제목.
- 카드: 지금 상태 · 거시 연결고리 · 점검 포인트. '전망'·권유 표현은 쓰지 않는다(BANNED 검사).
- 뉴스 논조(2단계): 각 제목을 긍정(+1)/중립(0)/부정(-1)으로 판단 → 논조 = (긍정-부정)/건수 × 100.
  뉴스 점수 = 논조 × 관심도 가중치(관심도 배수 ÷ 2, 0.25~1, 기준이 아직 없으면 0.5). -100~+100.
  날마다 data/history/news_tone.json 에 쌓아 두고, 3단계(이후 테마 가격·자금흐름과의 관계 검증)에 쓴다.
"""
from __future__ import annotations

import json
import logging
import os

from .brief import BANNED, MODEL, now, series_facts
from . import brief
from .config import HISTORY

log = logging.getLogger(__name__)
FILE = HISTORY / "theme_ai.json"
TONE_FILE = HISTORY / "news_tone.json"
MAX_TITLES = 15

# 테마별로 함께 보는 거시 지표 (사이트 글로벌 지표 키)
MACRO = {
    "반도체": ["sox", "ndx", "usdkrw"],
    "AI·소프트웨어": ["ndx", "us10y"],
    "2차전지·전기차": ["us10y", "usdkrw", "ndx"],
    "방산": ["usdkrw", "wti"],
    "조선·해운": ["usdkrw", "wti"],
    "원전": ["us10y", "us3m"],
    "전력설비·인프라": ["us10y", "sp500"],
    "자동차": ["usdkrw", "jpykrw"],
    "화장품·뷰티": ["usdkrw", "kospi"],
    "여행·엔터": ["usdkrw", "kospi"],
    "바이오·헬스케어": ["us10y", "rut"],
    "친환경·수소": ["us10y", "wti"],
    "고배당": ["kospi", "us10y", "t10y2y"],
    "건설·산업재": ["us10y", "usdkrw"],
    "금융·증권·은행": ["us10y", "t10y2y", "kospi"],
    "금": ["gold", "dxy", "us10y"],
    "로봇·휴머노이드": ["ndx", "usdkrw"],
    "우주항공·드론": ["ndx", "usdkrw"],
    "해외 반도체": ["sox", "ndx", "usdkrw"],
    "해외 AI전력인프라": ["us10y", "sp500", "usdkrw"],
    "해외 로봇·AI": ["ndx", "usdkrw"],
    "해외 양자컴퓨팅": ["ndx", "us10y"],
    "해외 우주항공": ["ndx", "usdkrw"],
    "해외 AI·빅테크": ["ndx", "us10y", "usdkrw"],
    "해외 바이오": ["ndx", "us10y"],
    "해외 원자력": ["us10y", "sp500", "usdkrw"],
    "해외 사이버보안": ["ndx", "usdkrw"],
}
DEFAULT_MACRO = ["kospi", "usdkrw"]

SYSTEM = """당신은 한국 직장인 퇴직연금 가입자를 위한 시장 정보 사이트에서 '테마(산업)별 해설'을 씁니다.
테마마다 주어진 숫자·거시 지표·뉴스 제목만 근거로, 그 산업이 지금 어떤 상태인지와 거시 환경과의 연결을 쉽게 정리합니다.

규칙:
- 사실 서술만 합니다. 매수·매도·비중 조절·종목이나 ETF 추천, '기회', '유망', '사야/팔아야' 같은 권유 표현은 절대 쓰지 않습니다.
  수급을 말할 때는 '순매수/순매도'라는 단어만 씁니다.
- 전망(앞으로 오른다/내린다)은 쓰지 않습니다. 대신 '점검 포인트'로 앞으로 확인할 지표·일정·조건을 씁니다.
- 숫자는 입력에 있는 값만 씁니다. 새 숫자를 만들지 않습니다.
- 뉴스는 제목뿐이므로 단정하지 않고 '~라는 보도가 이어짐' 정도로 씁니다.
- 거시 연결고리는 입력한 거시 지표의 실제 움직임과 이 산업의 일반적인 연결(예: 원/달러 상승 → 수출 기업 원화 환산 매출 증가)을 함께 씁니다.
- 문장은 짧고 평이하게.
- 뉴스 논조(tone): 제목마다 그 테마 산업에 긍정적인 소식이면 1, 부정적이면 -1, 판단하기 어렵거나 중립이면 0.
  한국 기사 제목은 긍정 쪽으로 치우치기 쉬우니, 실적·수주·정책 등 구체적 사실이 있을 때만 1을 줍니다.
- 입력 숫자 뜻: status = 테마 판정(유입 확인/유입 초기/관찰/이탈), score = 테마 점수(0~100), chg_5d/20d = 테마 주가 1주/1개월 변화(%),
  value_ratio = 거래대금 지속 배수, excess = 4주 초과수익(%p), breadth = 종목 확산(%), flow_20d_eok = 외국인·기관 20일 순매수(억원),
  flow_rising = 순매수 누계가 20일 평균 위(유입 늘어나는 중), 거시 지표 chg_5d/20d/60d = 1주/1개월/3개월 변화(금리는 bp), trend = 추세."""

SCHEMA = {
    "type": "object",
    "properties": {
        "themes": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "theme": {"type": "string"},
                "state": {"type": "string", "description": "2~10자 상태 표현 (예: 유입 초기·반등, 숨 고르기)"},
                "now": {"type": "string", "description": "지금 상태 2~3문장: 테마 수치·자금흐름·뉴스 흐름"},
                "links": {"type": "array", "items": {"type": "string"}, "description": "거시 연결고리 1~3줄"},
                "watch": {"type": "array", "items": {"type": "string"}, "description": "점검 포인트 2~3개 (앞으로 확인할 지표·일정·조건, 권유·전망 아님)"},
                "tone": {"type": "array", "items": {
                    "type": "object",
                    "properties": {"i": {"type": "integer"}, "t": {"type": "integer", "enum": [-1, 0, 1]}},
                    "required": ["i", "t"], "additionalProperties": False},
                    "description": "입력 뉴스 제목 번호(i)별 논조(t)"},
            },
            "required": ["theme", "state", "now", "links", "watch", "tone"], "additionalProperties": False}},
    },
    "required": ["themes"],
    "additionalProperties": False,
}


def _chg(p, k):
    if not p or len(p) <= k:
        return None
    return round(((1 + p[-1] / 100) / (1 + p[-1 - k] / 100) - 1) * 100, 2)


def _macro(keys: list[str], cache: dict) -> list[dict]:
    out = []
    for k in keys:
        if k not in cache:
            cache[k] = series_facts(k)
        f = cache[k]
        if f:
            out.append({**{x: f.get(x) for x in ("name", "last", "unit", "chg_5d", "chg_20d", "chg_60d", "chg_unit", "trend")},
                        "level_1y": brief.pos_words(f.get("pos_1y"))})   # '위치 23' 대신 쉬운 말
    return out


def collect(latest: dict) -> tuple[list[dict], dict[str, list[dict]]]:
    """테마별 입력 자료와 뉴스 제목(번호 붙임)."""
    news = (latest.get("news") or {}).get("themes") or []
    att = (latest.get("news") or {}).get("attention") or {}
    us = {}
    for u in (latest.get("global") or {}).get("us_themes") or []:
        us.setdefault(u["theme"], []).append({"name": u["name"], "excess_20d": u.get("excess_20d"), "strong": u.get("strong")})
    cache: dict = {}
    items, titles = [], {}
    for t in latest.get("themes") or []:
        if t.get("region") != "국내" or t.get("broad"):
            continue
        name = t["theme"]
        ns = sorted((n for n in news if n.get("theme") == name), key=lambda n: n.get("time", ""), reverse=True)[:MAX_TITLES]
        titles[name] = [{"i": i, "title": n.get("title", ""), "time": n.get("time", "")} for i, n in enumerate(ns)]
        fc, fm = t.get("flow_cum") or [], t.get("flow_cum_ma") or []
        a = att.get(name) or {}
        items.append({
            "theme": name, "status": t.get("status"), "score": t.get("score"), "streak_days": t.get("streak_days"),
            "chg_5d": _chg(t.get("price_pct"), 5), "chg_20d": _chg(t.get("price_pct"), 20),
            "value_ratio": t.get("value_ratio"), "excess": t.get("excess"), "breadth": t.get("breadth"),
            "flow_20d_eok": round(t["flow_amt"] / 1e8) if t.get("flow_amt") is not None else None,
            "flow_rising": (fc[-1] > fm[-1]) if fc and fm and fm[-1] is not None else None,
            "top_stocks": [x["name"] for x in (t.get("top_stocks") or [])[:5]],
            "us_etfs": us.get(name, []),
            "macro": _macro(MACRO.get(name, DEFAULT_MACRO), cache),
            "news_attention": {"level": a.get("level"), "ratio": a.get("ratio")},
            "news": [f"{x['i']}. [{x['time'][:10]}] {x['title']}" for x in titles[name]],
        })
    return items, titles


def tone_score(tone: list[dict], n_titles: int, ratio: float | None) -> dict | None:
    ts = [x["t"] for x in tone if isinstance(x.get("i"), int) and 0 <= x["i"] < n_titles and x.get("t") in (-1, 0, 1)]
    if len(ts) < 3:
        return None
    pos, neg = ts.count(1), ts.count(-1)
    t = round((pos - neg) / len(ts) * 100)
    w = 0.5 if ratio is None else max(0.25, min(1.0, ratio / 2))
    return {"n": len(ts), "pos": pos, "neg": neg, "neu": len(ts) - pos - neg, "tone": t, "weight": round(w, 2), "score": round(t * w)}


def ai_call(items: list[dict]) -> dict | None:
    try:
        import anthropic
    except ImportError:
        log.warning("anthropic 패키지가 없어 테마 해설 생략")
        return None
    client = anthropic.Anthropic(timeout=300.0)
    user = ("오늘 날짜(한국): " + now().strftime("%Y-%m-%d %H:%M") + "\n\n[테마별 자료]\n"
            + json.dumps(items, ensure_ascii=False)
            + f"\n\n위 {len(items)}개 테마를 모두, 입력 순서대로 정리하세요. tone 은 각 테마의 news 번호마다 하나씩 답합니다.")
    note = ""
    for _ in range(2):
        try:
            resp = client.beta.messages.create(
                model=MODEL, max_tokens=32000,
                betas=["server-side-fallback-2026-07-01"], fallbacks="default",
                output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
                system=SYSTEM, messages=[{"role": "user", "content": user + note}],
            )
        except anthropic.APIStatusError as e:
            log.warning("테마 AI 호출 실패 (%s): %s", e.status_code, e.message)
            return None
        except anthropic.APIConnectionError as e:
            log.warning("테마 AI 연결 실패: %s", e)
            return None
        if resp.stop_reason in ("refusal", "max_tokens"):
            log.warning("테마 AI 응답 중단: %s", resp.stop_reason)
            return None
        text = next((b.text for b in resp.content if b.type == "text"), "")
        try:
            b = json.loads(text)
        except json.JSONDecodeError:
            log.warning("테마 AI 응답 형식 오류")
            return None
        txt = json.dumps([{k: x.get(k) for k in ("state", "now", "links", "watch")} for x in b.get("themes", [])], ensure_ascii=False)
        m = BANNED.search(txt)
        if not m:
            b["model"] = resp.model
            return b
        log.warning("테마 AI 문장에 권유성 표현(%s) — 다시 요청", m.group(0))
        note = f"\n\n주의: 직전 답에 '{m.group(0)}' 같은 권유성 표현이 있었습니다. 사실 서술로만 다시 쓰세요."
    return None


def _due(prev: dict, mode: str, kr_asof: str | None) -> bool:
    """국내 갱신(kr/all) 때, 이전 해설이 쓴 국내 자료 날짜(kr_asof)가 지금과 다르면 새로 쓴다.
    작성 시각의 날짜로 비교하면, 자정 넘어 늦게 돈 전날 자료 해설 때문에 그날 저녁 새 자료 해설을 건너뛰었음 (12.18)."""
    if mode not in ("kr", "all"):
        return False
    return not prev.get("themes") or prev.get("kr_asof") != kr_asof


def update(mode: str, latest: dict, warnings: list[str] | None = None) -> dict:
    prev = json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {}
    if not _due(prev, mode, latest.get("kr_asof")) or not os.environ.get("ANTHROPIC_API_KEY"):
        return prev
    items, titles = collect(latest)
    if not items:
        return prev
    b = ai_call(items)
    out = dict(prev)
    if b:
        att = (latest.get("news") or {}).get("attention") or {}
        themes = {}
        for x in b.get("themes", []):
            name = x.get("theme")
            if name not in titles:
                continue
            tl = titles[name]
            tm = {y["i"]: y["t"] for y in x.get("tone", []) if isinstance(y.get("i"), int)}
            themes[name] = {
                "state": x.get("state"), "now": x.get("now"), "links": x.get("links") or [], "watch": x.get("watch") or [],
                "macro": MACRO.get(name, DEFAULT_MACRO),
                "news": tone_score(x.get("tone", []), len(tl), (att.get(name) or {}).get("ratio")),
                "titles": [{"title": y["title"], "time": y["time"], "t": tm.get(y["i"])} for y in tl],
            }
        out = {"time": now().strftime("%Y-%m-%d %H:%M"), "kr_asof": latest.get("kr_asof"), "model": b.get("model"), "themes": themes}
        _save_tone(themes)
    else:
        out["fail_since"] = prev.get("fail_since") or now().strftime("%Y-%m-%d %H:%M")
        if warnings is not None:
            warnings.append("테마 AI 해설을 만들지 못해 이전 해설을 표시")
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out


def _save_tone(themes: dict) -> None:
    """뉴스 점수를 날짜별로 쌓는다 (3단계 검증용, 최근 400일)."""
    h = json.loads(TONE_FILE.read_text(encoding="utf-8")) if TONE_FILE.exists() else {"days": {}}
    day = now().strftime("%Y-%m-%d")
    h["days"][day] = {k: v["news"] for k, v in themes.items() if v.get("news")}
    h["days"] = dict(sorted(h["days"].items())[-400:])
    TONE_FILE.write_text(json.dumps(h, ensure_ascii=False), encoding="utf-8")
