"""저장된 결과(data/history/*.json)를 합쳐 site/data/latest.json 을 만든다."""
from __future__ import annotations

import csv
import hashlib
import json
import re
from datetime import datetime, timedelta, timezone

from .config import DATA, HISTORY, SITE_DATA, calendar, markets, settings, universe
from . import news

KST = timezone(timedelta(hours=9))
EARLY = ("유입 초기", "유입 확인")


def _read(p):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def _after_effect(series: dict[str, float], when: str) -> dict:
    """뉴스가 나온 뒤 첫 거래일부터의 테마 거래대금 변화 (뉴스 직전 20거래일 평균 대비 %).
    장 마감(15:30) 뒤 기사는 그날 거래가 기사보다 먼저 끝났으므로 다음 거래일부터 센다."""
    day = when[:10]
    after_close = len(when) >= 16 and when[11:16] >= "15:30"
    dates = sorted(series)
    before = [series[d] for d in dates if (d <= day if after_close else d < day)][-20:]
    after = [series[d] for d in dates if (d > day if after_close else d >= day)]
    if len(before) < 5 or not after:
        return {}
    base = sum(before) / len(before)
    out = {"d1": round(after[0] / base * 100 - 100, 1)}
    if len(after) >= 5:
        out["w1"] = round(sum(after[:5]) / 5 / base * 100 - 100, 1)
    return out


def build() -> dict:
    cfg = settings()
    kr = _read(HISTORY / "kr_latest.json")
    gl = _read(HISTORY / "global_latest.json")
    nw = _read(HISTORY / "news.json")
    status = _read(HISTORY / "status.json")
    uni = universe()
    today = datetime.now(KST).strftime("%Y-%m-%d")

    from .regime import judge as regime_judge

    regime = regime_judge(gl, kr.get("domestic", {}), cfg)

    themes = kr.get("themes", [])
    series = {t["theme"]: t.pop("value_series", {}) for t in themes}
    us_by_theme: dict[str, list[dict]] = {}
    for u in gl.get("us_themes", []):
        us_by_theme.setdefault(u["theme"], []).append(u)
    flow_hist: dict = {}
    for t in themes:
        lead = [u for u in us_by_theme.get(t["theme"], []) if u["strong"]]
        t["us_lead"] = [u["name"] for u in lead]
        t["spark"] = [round(v / 1e8) for v in list(series.get(t["theme"], {}).values())[-40:]]
        # 외국인·기관 순매수 누계 (최근 N거래일, 억원). 0에서 시작해 날마다 더한다.
        # 누계의 20일 이동평균을 첫날부터 그리려고 앞쪽 20일을 더 받아 같은 기준(기간 시작 = 0)으로 맞춘다.
        n = cfg["theme"].get("flow_chart_days", 20)
        ma_n = cfg["theme"].get("flow_ma_days", 20)
        fh = t.pop("flow_hist", None)
        if fh:
            flow_hist[t["theme"]] = fh
        vh = t.pop("vp_hist", None)      # 순매수 없는 테마(금 등): 전체는 theme_flow.json, 화면 첫 표시용 최근 130일만 여기에
        if vh:
            flow_hist[t["theme"]] = {**vh, "kind": "value"}
            t["vp_hist"] = {k: vh[k][-130:] for k in ("d", "v", "p")}
        fdd = t.pop("flow_daily", None) or {}
        allf = list(fdd.values())
        fd = allf[-n:]
        if fd:
            cum_all = [0.0] + list(__import__("itertools").accumulate(allf))
            st = len(cum_all) - (len(fd) + 1)               # 기간 시작 전날 위치
            t["flow_cum"] = [round((x - cum_all[st]) / 1e8) for x in cum_all[st:]]
            t["flow_ma_days"] = ma_n
            t["flow_cum_ma"] = [round((sum(cum_all[k - ma_n + 1:k + 1]) / ma_n - cum_all[st]) / 1e8) if k >= ma_n - 1 else None
                                for k in range(st, len(cum_all))]
        else:
            t["flow_cum"] = t["flow_cum_ma"] = None
        # 같은 기간 테마 주가 봉(%) : 기간 시작 전날 종가 = 0%
        pdd = t.pop("price_daily", None) or {}
        pdates = list(pdd)[-(len(fd) + 1):] if fd else []
        if fd and len(pdates) == len(fd) + 1 and pdates[1:] == list(fdd)[-n:]:
            row = lambda d: pdd[d] if isinstance(pdd[d], list) else [pdd[d]] * 4   # 예전 형식(종가만) 호환
            c0 = row(pdates[0])[3]
            t["price_ohlc"] = [[round((x / c0 - 1) * 100, 2) for x in row(d)] for d in pdates]
            t["price_pct"] = [r[3] for r in t["price_ohlc"]]
            t["flow_dates"] = pdates
        else:
            t["price_pct"] = t["price_ohlc"] = t["flow_dates"] = None
    th_of = {e["code"]: e.get("themes", []) for e in kr.get("etfs", [])}   # 구성종목 보정 뒤 테마
    for x in uni:
        x["themes"] = th_of.get(x["code"], x["themes"])
    for u in gl.get("us_themes", []):
        u["nh_etfs"] = sum(1 for x in uni if u["theme"] in x["themes"])

    # 결론 ②: 새로 떠오르는 테마 = 유입 초기 우선, 그다음 유입 확인 중 오래되지 않은 것
    rising = [t for t in themes if t["status"] == "유입 초기" and not t.get("broad")]
    rising += [t for t in themes if t["status"] == "유입 확인" and not t.get("broad")]
    rising = rising[:5]

    # 결론 ③: 진입 신호 ETF (테마 전제조건 충족)
    etfs = kr.get("etfs", [])
    # 해외 ETF 구성종목: 전일 미국장 등락률 (글로벌 갱신 때마다 새로 받음)
    usq = (_read(HISTORY / "ovs_quotes.json") or {}).get("by_name", {})
    for e in etfs:
        h = e.get("holdings") or {}
        if not h.get("ovs"):
            continue
        ds = set()
        for it in h.get("items", []):
            q = usq.get(it.get("name"))
            if q and not it.get("kr"):
                it["chg"], it["us"] = q["chg"], True
                ds.add(q["date"])
        h["us_date"] = max(ds) if ds else None
    for e in etfs:
        only_broad = all(t in ("시장대표지수", "국내 지수", "대형주·그룹주", "해외 지수", "기타") for t in e["themes"])
        e["theme_ok"] = (e.get("theme_status") in EARLY) or (only_broad and regime["label"] == "공격")
    picks = sorted([e for e in etfs if e.get("verdict") == "진입 신호" and e["theme_ok"]],
                   key=lambda e: (-e["level"], e.get("disparity") or 999))

    # 뉴스: 테마 거래대금 사후 변화 붙이기
    # 테마별 키워드: 테마 이름 조각 + 뉴스 검색어 + 주요 구성종목 이름. 발언·시장 뉴스 제목에 들어 있으면 그 테마에 연결
    stop = {"투자", "수출", "수주", "판매", "발사", "운임", "기술수출", "ETF", "밸류업", "소비", "인프라", "헬스케어", "소프트웨어", "기타"}
    queries = (markets().get("news") or {}).get("theme_queries", {})
    kw = {}
    for t in themes:
        words = set(t["theme"].split("·")) | {w for q in queries.get(t["theme"], []) for w in q.split()}
        words |= {x["name"] for x in (t.get("top_stocks") or [])[:6]}
        kw[t["theme"]] = sorted(w for w in words if len(w) >= 2 and w not in stop)

    def tag(n):
        title = n.get("title", "")
        hits = {th: [w for w in ws if w in title] for th, ws in kw.items()}
        n["themes"] = {th: h[0] for th, h in hits.items() if h}
        return n

    # 테마 뉴스는 테마마다 최근 25건까지 (한 테마가 전체를 차지하지 않게)
    # 관련성: 제목에 테마 이름 조각·검색어·주요 구성종목·관련 단어가 하나도 없으면 숨김 (검색 결과에 섞인 무관 기사 제거)
    extra = (markets().get("news") or {}).get("theme_extra_keywords", {})
    rel_stop = {"투자", "수출", "판매", "발사", "소비", "인프라", "헬스케어", "소프트웨어", "기타", "ETF"}
    rel_kw = {}
    for t in themes:
        ws = set(t["theme"].split("·")) | {w for q in queries.get(t["theme"], []) for w in q.split()}
        ws |= set(extra.get(t["theme"], [])) | {x["name"] for x in (t.get("top_stocks") or [])}
        rel_kw[t["theme"]] = {w.lower() for w in ws if len(w) >= 2 and w not in rel_stop}

    def relevant(n):
        ws = rel_kw.get(n["theme"])
        return not ws or any(w in n.get("title", "").lower() for w in ws)

    # 이름이 바뀐/합쳐진 테마의 지난 기사는 새 테마 이름으로 (12.16)
    def renamed(n):
        th = n.get("theme")
        if th == "배당·밸류업":
            th = "고배당"
        elif th == "화장품·소비":
            th = "여행·엔터" if re.search(r"여행|항공|카지노|면세|엔터|K-?팝|K-?POP|하이브|JYP|SM|YG|미디어|게임", n.get("title", ""), re.I) else "화장품·뷰티"
        return {**n, "theme": th} if th != n.get("theme") else n

    per, picked = {}, []
    for n in map(renamed, nw.get("themes", [])):
        if not relevant(n):
            continue
        if per.get(n["theme"], 0) < 25:
            per[n["theme"]] = per.get(n["theme"], 0) + 1
            picked.append(n)
    news_themes = []
    for n in picked:
        n = dict(n)
        n["after"] = _after_effect(series.get(n["theme"], {}), n["time"])
        n["nh_etfs"] = sum(1 for x in uni if n["theme"] in x["themes"])
        news_themes.append(n)
    people = []
    names = {p["name"] for p in (markets().get("news") or {}).get("people", [])}
    for n in nw.get("people", [])[:200]:
        if n.get("person") in names:  # 설정에서 빠진 인물(예: 전 연준 의장)의 지난 기사는 숨김
            people.append(tag(dict(n)))
    market_news = [tag(dict(n)) for n in nw.get("market", [])[:60]]

    # 뉴스 관심도 (테마별 보도량을 자기 평소와 비교)
    acfg = (markets().get("news") or {}).get("attention", {})
    attn = news.attention(_read(news.COUNTS), today, acfg) if news.COUNTS.exists() else {}
    acfg = {**acfg, "start": max(_read(news.COUNTS).get("start", today), news.COUNTS_MIN_START)}

    events = [e for e in calendar() if str(e.get("date", "")) >= today]
    events.sort(key=lambda e: str(e["date"]))

    # 농협 목록 상태
    asof = max((u["asof"] for u in uni), default="")
    stale_days = (datetime.strptime(today, "%Y-%m-%d") - datetime.strptime(asof, "%Y-%m-%d")).days if asof else None
    changes = []
    p = DATA / "universe_changes.csv"
    if p.exists():
        with p.open(encoding="utf-8-sig") as f:
            changes = [dict(zip(["date", "change", "code", "name"], r)) for r in csv.reader(f)][-30:]
    counts = {}
    for u in uni:
        counts[u["region"]] = counts.get(u["region"], 0) + 1

    try:                                  # One Pick (기술적 신호 맨 위 카드): 국내 자료 날짜가 바뀔 때만 다시 계산
        from . import onepick
        op = onepick.build(cfg, etfs, kr.get("asof"))
    except Exception:  # noqa: BLE001
        op = {}
    out = {
        "generated": datetime.now(KST).strftime("%Y-%m-%d %H:%M"),
        "kr_asof": kr.get("asof"), "kr_updated": kr.get("updated"),
        "global_updated": gl.get("updated"),
        "status": status,
        "regime": regime,
        "rising": [{k: t[k] for k in ("theme", "status", "weeks_up", "streak_days", "value_ratio", "us_lead", "score", "region")} for t in rising],
        "picks": picks[:8],
        "domestic": kr.get("domestic", {}),
        "global": {**{k: gl.get(k, []) for k in ("indices", "macro", "countries", "us_themes")}, "gld": gl.get("gld")},
        "themes": themes,
        "etfs": sorted(etfs, key=lambda e: (-e.get("level", 0), e.get("disparity") or 999)),
        "news": {"attention": attn, "attention_cfg": acfg, "themes": news_themes, "market": market_news, "people": people, "theme_kw": kw},
        "events": events[:20],
        "universe": {"asof": asof, "count": len(uni), "by_region": counts, "stale_days": stale_days,
                     "stale": stale_days is not None and stale_days > cfg["data"]["universe_stale_days"],
                     "changes": changes},
        "backtest": kr.get("backtest", {}),
        "onepick": op,
        "settings": cfg,
        "brief": _read(HISTORY / "brief.json"),
        "theme_ai": _read(HISTORY / "theme_ai.json"),
    }
    SITE_DATA.mkdir(parents=True, exist_ok=True)
    # 테마 화면 기간 선택용 긴 순매수 이력 (테마 화면을 열 때만 받는다)
    (SITE_DATA / "theme_flow.json").write_text(json.dumps(flow_hist, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (SITE_DATA / "latest.json").write_text(json.dumps(out, ensure_ascii=False, default=str), encoding="utf-8")
    return out


if __name__ == "__main__":
    build()


def bust_cache() -> None:
    """화면 파일이 바뀌면 브라우저가 예전 파일을 쓰지 않도록 index.html 의 주소에 버전을 붙인다."""
    site = SITE_DATA.parent
    idx = site / "index.html"
    if not idx.exists():
        return
    html = idx.read_text(encoding="utf-8")
    for name in ("app.js", "chart.js", "guide.js", "style.css"):
        v = hashlib.md5((site / name).read_bytes()).hexdigest()[:8]
        html = re.sub(rf'{re.escape(name)}(\?v=\w+)?"', f'{name}?v={v}"', html)
    idx.write_text(html, encoding="utf-8")
