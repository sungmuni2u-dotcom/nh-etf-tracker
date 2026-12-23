"""실행 진입점.

  python -m tracker.run kr       # 국내: KRX 수집 + 테마/신호 분석 (매일 저녁)
  python -m tracker.run global   # 글로벌: 미국·매크로·뉴스 (매일 아침)
  python -m tracker.run site     # 저장된 결과로 대시보드 데이터만 다시 만들기
"""
from __future__ import annotations

import json
import logging
import sys
import time as _t
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pandas as pd

from . import altsrc, brief, build_site, trend, fear_greed, theme_ai, globalmkt, indicators, krx, news, notify, store, themes
from .config import HISTORY, SITE_DATA, markets, settings, universe

log = logging.getLogger("tracker")
KST = timezone(timedelta(hours=9))
KR_FILE = HISTORY / "kr_latest.json"
GL_FILE = HISTORY / "global_latest.json"
STATUS_FILE = HISTORY / "status.json"


def now_kst() -> str:
    return datetime.now(KST).strftime("%Y-%m-%d %H:%M")


MKTCAP_FILE = HISTORY / "etf_mktcap.json"


def read_json(p):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def write_json(p, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=1, default=_json_default), encoding="utf-8")


def _json_default(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return None if np.isnan(o) else float(o)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    if isinstance(o, (pd.Timestamp, date)):
        return o.strftime("%Y-%m-%d")
    raise TypeError(type(o))


# ───────────────────────── 국내 수집 ─────────────────────────
def collect_kr(cfg, mk, uni, errors, warnings=None):
    warnings = warnings if warnings is not None else []
    sleep = lambda: krx._sleep(cfg)  # noqa: E731
    bench = mk["benchmarks"]["domestic"]
    hl_days = cfg["data"].get("hilo_history_bdays", 750)
    bdays = krx.business_days(bench, max(400, int(cfg["data"]["flow_history_bdays"] * 1.5), int((hl_days + 255) * 1.5)))
    # 장중(또는 마감 직후 자료가 확정되기 전)에 돌면 오늘 값은 아직 종가가 아니므로 직전 거래일까지만 쓴다
    now = datetime.now(KST)
    if len(bdays) > 1 and bdays[-1].date() == now.date() and now.hour * 60 + now.minute < 16 * 60 + 30:
        log.info("장 마감 자료 확정 전(%s) → 오늘(%s)은 빼고 직전 거래일까지", now.strftime("%H:%M"), bdays[-1].date())
        bdays = bdays[:-1]
    latest = bdays[-1]
    log.info("최근 거래일 %s", latest.date())

    # ETF 시세
    prices = store.load("etf_prices")
    last_by_code = prices.groupby("code")["date"].max().to_dict() if not prices.empty else {}
    hist_start = latest - pd.Timedelta(days=cfg["data"]["etf_history_days"])
    ohlc_ok = set()
    if not prices.empty and "open" in prices:
        ohlc_ok = set(prices.groupby("code")["open"].apply(lambda s: s.notna().all()).loc[lambda s: s].index)
    # 상장좌수(설정·환매 추적용)가 없던 예전 자료도 처음부터 다시 받는다
    if not prices.empty and "shares" in prices:
        ohlc_ok &= set(prices.groupby("code")["shares"].apply(lambda s: s.notna().mean() > 0.9).loc[lambda s: s].index)
    elif not prices.empty:
        ohlc_ok = set()
    codes = sorted({u["code"] for u in uni} | {bench, mk["benchmarks"]["overseas"]})
    # 보관 기간을 늘리면(예: 주봉·월봉용 5년) 종목마다 한 번만 처음부터 다시 받는다
    bf_file = HISTORY / "etf_backfill.json"
    backfill = read_json(bf_file)
    want = cfg["data"]["etf_history_days"]
    new = []
    # 과거분 다시 받기는 실행당 시간 한도 안에서만 (넘으면 다음 실행에서 이어서)
    bf_until = _t.monotonic() + cfg["data"].get("etf_backfill_minutes", 8) * 60
    for code in codes:
        start = last_by_code.get(code)
        start = (start - pd.Timedelta(days=7)) if start is not None else hist_start
        if (code not in ohlc_ok or backfill.get(code, 0) < want) and (start == hist_start or _t.monotonic() < bf_until):
            start = hist_start  # 예전 자료가 짧거나 시가·고가·저가가 없으면 처음부터
        try:
            try:
                df = krx.etf_ohlcv(code, start, latest)
            except Exception as e:  # noqa: BLE001
                log.warning("KRX 시세 실패 %s: %s → 야후 파이낸스로 대체", code, e)
                df = pd.DataFrame()
            if df.empty:   # KRX에서 못 받으면 야후 파이낸스 (NAV·상장좌수 없음)
                df = altsrc.yahoo_ohlcv(code, start, latest)
                if not df.empty:
                    warnings.append(f"ETF 시세 KRX 대신 야후 파이낸스 사용: {code}")
            if df.empty:
                errors.append(f"ETF 시세 없음: {code}")
            elif start == hist_start:
                backfill[code] = want
            new.append(df)
        except Exception as e:  # noqa: BLE001
            errors.append(f"ETF 시세 수집 실패 {code}: {e}")
        sleep()
    prices = store.upsert("etf_prices", pd.concat(new, ignore_index=True) if new else pd.DataFrame(),
                          ["date", "code"])
    prices = prices[prices["date"] >= hist_start]
    store.save("etf_prices", prices)
    write_json(bf_file, backfill)

    # 구성종목 (국내 ETF)
    # 오늘 자료가 비거나 비중이 이상하면 → 전 거래일 → 이전에 저장해 둔 구성종목 순으로 대신 쓴다
    old_pdf = store.load("pdf")
    pdf_rows = []
    prev_day = bdays[-2] if len(bdays) >= 2 else None
    ovs_file = HISTORY / "ovs_holdings.json"   # 해외 ETF 구성종목(종목명·비중) — 화면 표시용
    ovs_hold = read_json(ovs_file)
    for u in uni:
        if u["region"] == "해외":
            for day in (latest, prev_day):
                if day is None:
                    continue
                try:
                    fh = krx.etf_pdf_foreign(u["code"], day)
                except Exception as e:  # noqa: BLE001
                    log.warning("해외 구성종목 수집 실패 %s %s: %s", u["code"], day, e)
                    fh = pd.DataFrame()
                sleep()
                if not fh.empty and fh["weight"].sum() >= 20:
                    ovs_hold[u["code"]] = {"date": str(day)[:10], "n": int(len(fh)), "src": "KRX",
                                           "items": [{"name": r.name, "w": round(float(r.weight), 2)} for r in fh.head(10).itertuples()]}
                    break
            else:   # KRX에서 못 받으면 네이버 증권 상위 10종목
                nv = altsrc.naver_holdings(u["code"])
                if nv:
                    ovs_hold[u["code"]] = {"date": str(latest)[:10], "n": len(nv), "src": "네이버", "items": nv}
            continue
        if u["region"] != "국내":
            continue
        got = pd.DataFrame()
        for day in (latest, prev_day):
            if day is None:
                continue
            try:
                got = krx.etf_pdf(u["code"], day)
            except Exception as e:  # noqa: BLE001
                log.warning("구성종목 수집 실패 %s %s: %s", u["code"], day, e)
                got = pd.DataFrame()
            sleep()
            if krx.pdf_ok(got):
                break
        if not krx.pdf_ok(got) and not old_pdf.empty:
            prev = old_pdf[old_pdf["code"] == u["code"]].drop(columns=["date"], errors="ignore")
            if krx.pdf_ok(prev):
                got = prev
                warnings.append(f"구성종목 새로 받지 못해 이전 자료 사용: {u['code']} {u['name']}")
        if not got.empty:
            pdf_rows.append(got)
        elif "주식" in (u.get("nh_category") or ""):
            warnings.append(f"구성종목 자료 없음: {u['code']} {u['name']}")
    write_json(ovs_file, ovs_hold)
    try:
        altsrc.refresh_ovs_quotes(HISTORY)   # 해외 구성종목 전일 미국장 등락률
    except Exception as e:  # noqa: BLE001
        warnings.append(f"해외 구성종목 등락률 수집 실패: {e}")
    pdf = pd.concat(pdf_rows, ignore_index=True) if pdf_rows else pd.DataFrame()
    if not pdf.empty:
        pdf.insert(0, "date", latest)
        store.save("pdf", pdf)
    else:
        pdf = old_pdf

    # 전 종목 시세 (확산 · ADR · 거래대금)
    n = cfg["data"]["stock_history_bdays"]
    stocks = store.load("stocks")
    have = set(stocks["date"]) if not stocks.empty else set()
    need = [d for d in bdays[-n:] if d not in have] + ([latest] if latest in have else [])
    rows = []
    for d in need:
        for m in ("KOSPI", "KOSDAQ"):
            try:
                rows.append(krx.market_day(d, m))
            except Exception as e:  # noqa: BLE001
                errors.append(f"종목 시세 수집 실패 {d.date()} {m}: {e}")
            sleep()
    stocks = store.upsert("stocks", pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(),
                          ["date", "ticker"], keep_dates=n)

    # 시장 폭(상승·하락 종목 수 · 거래대금) 일별 요약. 전 종목 시세보다 훨씬 작아 3년치를 보관한다 (ADR · 거래대금 차트)
    nb = cfg["data"].get("breadth_history_bdays", 750)
    breadth = store.load("breadth")
    have = (set(breadth["date"]) if not breadth.empty else set()) | (set(stocks["date"]) if not stocks.empty else set())
    need = [d for d in bdays[-nb:] if d not in have]
    rows = [_breadth(stocks)] if not stocks.empty else []
    br_until = _t.monotonic() + cfg["data"].get("breadth_backfill_minutes", 25) * 60
    fails = 0
    for k, d in enumerate(reversed(need)):
        if _t.monotonic() > br_until or fails >= 6:
            log.info("시장 폭 과거분 %d일 남음 → 다음 실행에서 이어서", len(need) - k)
            break
        day = []
        for m in ("KOSPI", "KOSDAQ"):
            try:
                day.append(krx.market_day(d, m))
                fails = 0
            except Exception as e:  # noqa: BLE001
                fails += 1
                log.warning("시장 폭 과거분 수집 실패 %s %s: %s", d.date(), m, e)
            sleep()
        day = [x for x in day if not x.empty]
        if len(day) == 2:
            rows.append(_breadth(pd.concat(day, ignore_index=True)))
    if rows:
        store.upsert("breadth", pd.concat(rows, ignore_index=True), ["date", "market"], keep_dates=nb)

    # 외국인 · 기관 순매수
    n = cfg["data"]["flow_history_bdays"]
    flows = store.load("flows")
    have = set(flows["date"]) if not flows.empty else set()
    need = [d for d in bdays[-n:] if d not in have] + ([latest] if latest in have else [])
    rows = []
    # 최근 날짜부터 받고, 과거분 채우기는 실행당 시간 한도 안에서만 (남으면 다음 실행에서 이어서)
    fl_until = _t.monotonic() + cfg["data"].get("flow_backfill_minutes", 25) * 60
    for k, d in enumerate(reversed(need)):
        if k >= 3 and _t.monotonic() > fl_until:
            log.info("순매수 과거분 %d일 남음 → 다음 실행에서 이어서", len(need) - k)
            break
        for m in ("KOSPI", "KOSDAQ"):
            try:
                rows.append(krx.flows_day(d, m))
            except Exception as e:  # noqa: BLE001
                errors.append(f"순매수 수집 실패 {d.date()} {m}: {e}")
            sleep()
    flows = store.upsert("flows", pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(),
                         ["date", "ticker"], keep_dates=n)
    # 저장 용량: 최근 90거래일은 전 종목(시장 합계용), 그 이전은 추적 ETF 구성종목만
    if not flows.empty and not pdf.empty:
        cut = bdays[-90] if len(bdays) >= 90 else bdays[0]
        flows = flows[(flows["date"] >= cut) | flows["ticker"].isin(set(pdf["ticker"]))]
        store.save("flows", flows)
    # VKOSPI (공포·탐욕 지수 변동성 항목). 처음엔 약 4년치, 그다음부터는 최근분만
    try:
        vk = store.load("vkospi")
        start = (vk["date"].max() - pd.Timedelta(days=10)) if not vk.empty else latest - pd.Timedelta(days=1500)
        new = krx.vkospi(start, latest)
        if not new.empty:
            store.upsert("vkospi", new, ["date"])
    except Exception as e:  # noqa: BLE001
        warnings.append(f"VKOSPI 수집 실패(지난 값 사용): {type(e).__name__}")
    # 52주(250거래일) 종가 신고가·신저가 종목 수 (공포·탐욕 지수 가격 강도 항목)
    try:
        _hilo(cfg, bdays, stocks, sleep)
    except Exception as e:  # noqa: BLE001
        warnings.append(f"신고가·신저가 계산 실패: {type(e).__name__}: {e}")
    # ETF 시가총액 (테마 화면 정렬·표시용). 실패해도 지난 값을 그대로 쓴다
    try:
        cap = krx.etf_mktcap(latest)
        if cap:
            write_json(MKTCAP_FILE, {"date": latest.strftime("%Y-%m-%d"),
                                     "cap": {c: cap[c] for c in codes if c in cap}})
    except Exception as e:  # noqa: BLE001
        errors.append(f"ETF 시가총액 수집 실패(지난 값 사용): {type(e).__name__}")
    sleep()
    return prices, pdf, stocks, flows


HILO_VER = 2   # 계산 기준이 바뀌면 올린다 (과거분 다시 계산)


def _hilo_counts(closes: pd.DataFrame, dates, lb: int = 250) -> pd.DataFrame:
    """closes(date·ticker·close·chg·value)로 각 날짜의 250일 종가 신고가·신저가 종목 수.
    - 액면분할·병합·권리락: KRX 등락률(기준가 대비)로 과거 종가를 보정해 가짜 신고가·신저가를 막는다.
    - 직전 250일 최고 종가를 '넘으면' 신고가, 최저 종가를 '밑돌면' 신저가 (같으면 안 셈).
    - 그날 거래가 없는 종목(거래정지 등)은 빼고, 앞 자료가 200일 이상인 종목만 센다."""
    w = closes.pivot_table(index="date", columns="ticker", values="close").sort_index()
    if "chg" in closes and closes["chg"].notna().any():
        ch = closes.pivot_table(index="date", columns="ticker", values="chg").reindex_like(w)
        base = w / (1 + ch / 100)                    # 오늘 기준으로 본 전일 가격
        f = (base / w.ffill().shift(1))              # 1 이 아니면 분할·병합·권리락
        g = f.where((f - 1).abs() > 0.005).fillna(1.0)
        # 그날 이전 가격에 곱할 누적 보정값 (마지막 날 기준)
        m = g[::-1].cumprod()[::-1].shift(-1).fillna(1.0)
        w = w * m
    vol = (closes.pivot_table(index="date", columns="ticker", values="value").reindex_like(w)
           if "value" in closes and closes["value"].notna().any() else None)
    have = list(w.index)
    pos = {d: i for i, d in enumerate(have)}
    prev_hi = w.shift(1).rolling(lb, min_periods=200).max()
    prev_lo = w.shift(1).rolling(lb, min_periods=200).min()
    rows = []
    for d in dates:
        i = pos.get(d)
        if i is None or i < lb:
            continue
        c, hi, lo = w.iloc[i], prev_hi.iloc[i], prev_lo.iloc[i]
        ok = c.notna() & hi.notna()
        if vol is not None:
            ok &= vol.iloc[i].fillna(0) > 0
        rows.append({"date": d, "high": int((c[ok] > hi[ok]).sum()), "low": int((c[ok] < lo[ok]).sum()),
                     "n": int(ok.sum()), "ver": HILO_VER})
    return pd.DataFrame(rows, columns=["date", "high", "low", "n", "ver"])


def _hilo(cfg, bdays, stocks, sleep) -> None:
    """신고가·신저가 종목 수를 hilo 에 쌓는다. 과거분은 전 종목 하루 시세를 hilo_raw 에 임시로 모아
    (실행당 시간 한도 안에서, 남으면 다음 실행에서 이어서) 다 모이면 계산하고 임시 자료는 지운다."""
    n, lb = cfg["data"].get("hilo_history_bdays", 750), 250
    target = bdays[-n:]
    hilo = store.load("hilo")
    if not hilo.empty and ("ver" not in hilo or (hilo["ver"].fillna(0) < HILO_VER).any()):
        hilo = hilo.iloc[0:0]   # 기준이 바뀌어 과거분부터 다시 계산
        store.save("hilo", hilo)
    done = set(hilo["date"]) if not hilo.empty else set()
    todo = [d for d in target if d not in done]
    if not todo:
        return
    raw = store.load("hilo_raw")
    cols = ["date", "ticker", "close", "chg", "value"]
    st = stocks[cols] if not stocks.empty else pd.DataFrame(columns=cols)
    have = set(st["date"]) | (set(raw["date"]) if not raw.empty else set())
    first = bdays.index(todo[0]) if todo[0] in bdays else 0
    need = [d for d in bdays[max(0, first - lb):] if d not in have]
    until = _t.monotonic() + cfg["data"].get("hilo_backfill_minutes", 25) * 60
    rows, fails = [], 0
    for k, d in enumerate(reversed(need)):
        if _t.monotonic() > until or fails >= 6:
            log.info("신고가·신저가 과거분 %d일 남음 → 다음 실행에서 이어서", len(need) - k)
            break
        for m in ("KOSPI", "KOSDAQ"):
            try:
                x = krx.market_day(d, m)
                if not x.empty:
                    rows.append(x[cols])
                fails = 0
            except Exception as e:  # noqa: BLE001
                fails += 1
                log.warning("신고가·신저가 과거분 수집 실패 %s %s: %s", d.date(), m, e)
            sleep()
    if rows:
        raw = pd.concat([raw] + rows, ignore_index=True) if not raw.empty else pd.concat(rows, ignore_index=True)
        for k in ("close", "chg", "value"):
            raw[k] = raw[k].astype("float32")
    closes = pd.concat([raw, st], ignore_index=True) if not raw.empty else st
    if closes.empty:
        return
    closes = closes.assign(date=pd.to_datetime(closes["date"])).drop_duplicates(["date", "ticker"], keep="last")
    new = _hilo_counts(closes, todo, lb)
    if not new.empty:
        hilo = store.upsert("hilo", new, ["date"], keep_dates=n)
    left = [d for d in target if d not in set(hilo["date"] if not hilo.empty else [])]
    # 다 계산됐으면 임시 자료는 지운다 (그 뒤 최근분은 stocks 260거래일 보관분으로 계산)
    if not raw.empty:
        store.save("hilo_raw", raw.iloc[0:0] if not left else raw)


def _breadth(stocks: pd.DataFrame) -> pd.DataFrame:
    g = stocks.groupby(["date", "market"])
    return pd.DataFrame({"up": g["chg"].apply(lambda s: int((s > 0).sum())),
                         "down": g["chg"].apply(lambda s: int((s < 0).sum())),
                         "n": g["chg"].size(),
                         "value": g["value"].sum()}).reset_index()


# ───────────────────────── 국내 분석 ─────────────────────────
def _spark(s: pd.Series, n=60):
    return [round(float(x), 2) for x in s.dropna().iloc[-n:]]


def analyze_kr(cfg, mk, uni, prices, pdf, stocks, flows, glob_prev):
    mktcap = read_json(MKTCAP_FILE).get("cap", {})
    # 구성종목으로 이름 기준 테마 보정: 이름엔 있지만 실제로 그 테마 종목을 거의 안 담은 테마는 뺀다
    tfix = themes.holdings_fix(uni, pdf, cfg)
    uni = [dict(u) for u in uni]
    for u in uni:
        f = tfix.get(u["code"])
        if f and f["removed"]:
            u["themes_name"] = u["themes"]
            u["themes"] = [t for t in u["themes"] if t not in f["removed"]] or ["기타"]
    etf_close = prices.pivot_table(index="date", columns="code", values="close").sort_index()
    etf_value = prices.pivot_table(index="date", columns="code", values="value").sort_index()
    ohlc = {k: prices.pivot_table(index="date", columns="code", values=k).sort_index()
            for k in ("open", "high", "low") if k in prices}
    etf_nav = prices.pivot_table(index="date", columns="code", values="nav").sort_index() if "nav" in prices else pd.DataFrame()
    # ETF 설정·환매 자금(원) = 상장좌수 변화 × NAV(없으면 종가). 좌수 자료가 없는 날은 비워 둔다
    etf_cr = pd.DataFrame()
    if "shares" in prices and prices["shares"].notna().any():
        sh = prices.pivot_table(index="date", columns="code", values="shares").sort_index()
        nav = prices.pivot_table(index="date", columns="code", values="nav").sort_index() if "nav" in prices else pd.DataFrame()
        px = nav.reindex_like(sh).where(lambda x: x > 0).fillna(etf_close.reindex_like(sh)) if not nav.empty else etf_close.reindex_like(sh)
        etf_cr = sh.diff() * px
    if not stocks.empty:
        stock_close = stocks.pivot_table(index="date", columns="ticker", values="close").sort_index()
        stock_value = stocks.pivot_table(index="date", columns="ticker", values="value").sort_index()
    else:
        stock_close = stock_value = pd.DataFrame()
    if not flows.empty:
        f = flows.assign(net=flows["foreign"] + flows["inst"])
        flow_net = f.pivot_table(index="date", columns="ticker", values="net").sort_index()
    else:
        flow_net = pd.DataFrame()
    names = {}
    if not flows.empty and "name" in flows:
        names = flows.dropna(subset=["name"]).drop_duplicates("ticker", keep="last").set_index("ticker")["name"].to_dict()

    # 구성종목(비중 순) + 당일 등락률
    hold = {}
    if not pdf.empty:
        chg = {}
        if not stocks.empty and "chg" in stocks:
            last = stocks[stocks["date"] == stocks["date"].max()]
            chg = last.set_index("ticker")["chg"].to_dict()
        for code, g in pdf[pdf["date"] == pdf["date"].max()].groupby("code"):
            g = g.groupby("ticker")["weight"].sum().sort_values(ascending=False)
            g = g[g > 0]
            hold[code] = {"n": int(len(g)), "items": [
                {"t": t, "name": names.get(t, t), "w": round(float(w), 2),
                 "chg": (round(float(chg[t]), 2) if t in chg and pd.notna(chg[t]) else None)}
                for t, w in g.head(10).items()]}

    # 해외 ETF: 수집해 둔 종목명·비중 (당일 등락률 없음)
    rev = {n: t for t, n in names.items()}
    kchg = {}
    if not stocks.empty and "chg" in stocks:
        lastk = stocks[stocks["date"] == stocks["date"].max()]
        kchg = lastk.set_index("ticker")["chg"].to_dict()
    for code, v in (read_json(HISTORY / "ovs_holdings.json") or {}).items():
        if code not in hold and v.get("items"):
            def _kc(n):   # 해외 ETF 안의 국내 주식은 당일 등락률
                t = rev.get(n)
                return round(float(kchg[t]), 2) if t in kchg and pd.notna(kchg[t]) else None
            hold[code] = {"n": v.get("n", len(v["items"])), "ovs": True, "date": v.get("date"), "src": v.get("src"),
                          "items": [{"t": rev.get(x["name"], ""), "name": x["name"], "w": x["w"], "chg": _kc(x["name"]),
                                     "kr": x["name"] in rev} for x in v["items"]]}

    bench_dom = etf_close[mk["benchmarks"]["domestic"]]
    bench_ovs = etf_close[mk["benchmarks"]["overseas"]]

    # 테마
    by_theme: dict[str, list[dict]] = {}
    for u in uni:
        for t in u["themes"]:
            by_theme.setdefault(t, []).append(u)
    # 지수형 묶음 (설정에서 지정한 대표 지수 ETF)
    for g, cs in (cfg.get("index_groups") or {}).items():
        by_theme[g] = [u for u in uni if u["code"] in cs]
    results = []
    for t, etfs in by_theme.items():
        if t in themes.SKIP_THEMES or not etfs:
            continue
        try:
            r = themes.theme_series(theme=t, etfs=etfs, etf_close=etf_close, etf_value=etf_value, pdf=pdf,
                                    stock_close=stock_close, stock_value=stock_value, flow_net=flow_net,
                                    bench_dom=bench_dom, bench_ovs=bench_ovs, cfg=cfg, etf_ohlc=ohlc, etf_cr=etf_cr)
        except Exception as e:  # noqa: BLE001
            log.exception("테마 계산 실패 %s", t)
            r = None
        if r:
            r["top_stocks"] = [{"ticker": x, "name": names.get(x, x)} for x in r["top_stocks"]]
            r["value_series"] = {d.strftime("%Y-%m-%d"): float(v) for d, v in r["value_series"].items()}
            r["price_daily"] = {d.strftime("%Y-%m-%d"): [round(float(x), 6) for x in row]
                                for d, row in r["price_daily"][["o", "h", "l", "c"]].dropna().iterrows()}
            if r.get("flow_daily") is not None:
                r["flow_daily"] = {d.strftime("%Y-%m-%d"): float(v) for d, v in r["flow_daily"].fillna(0).items()}
            results.append(r)
    theme_ev = {}
    for r in results:
        ok = r.pop("ok_series").astype(bool)
        prev = ok.shift(1, fill_value=False).astype(bool)
        if r["theme"] not in themes.INDEX_GROUPS:   # 묶음은 개별 차트 유입·이탈 표시에 쓰지 않음
            theme_ev[r["theme"]] = {"theme_in": list(ok.index[ok & ~prev]), "theme_out": list(ok.index[~ok & prev])}
    # 지수·대형주 묶음은 테마처럼 계산해 보여주되, 테마 순위와 ETF 테마 판정에는 넣지 않는다
    broad = [r for r in results if r["theme"] in themes.INDEX_GROUPS]
    results = themes.score([r for r in results if r["theme"] not in themes.INDEX_GROUPS], cfg)
    theme_status = {r["theme"]: r["status"] for r in results}
    if broad:
        broad = themes.score_against(broad, results, cfg)
        for r in broad:
            r["broad"] = True
            r["rank"] = None
        results = results + sorted(broad, key=lambda r: themes.INDEX_GROUPS.index(r["theme"]))

    # ETF 신호
    sc = cfg["signal"]
    etf_rows = []
    gaps = {}   # 시장 신고가 비율용: ETF별 250일 고점 대비 %
    for u in uni:
        if u["code"] not in etf_close:
            continue
        df = pd.DataFrame({"close": etf_close[u["code"]], "value": etf_value[u["code"]]}).dropna()
        if df.empty:
            continue
        ind = indicators.compute(df, sc)
        j = indicators.judge(ind, sc)
        for k, tbl in ohlc.items():
            if u["code"] in tbl:
                ind[k] = tbl[u["code"]].reindex(ind.index)
        gaps[u["code"]] = ind["high_gap"]
        fl = etf_flow(u["code"], pdf, flow_net)
        fl_kind = "stock" if fl is not None else "none"
        if fl is None and u["code"] in etf_cr and etf_cr[u["code"]].notna().sum() >= 5:   # 금·해외 등: 설정·환매
            fl, fl_kind = etf_cr[u["code"]].dropna(), "cr"
        write_etf_chart(u, ind, sc, theme_ev, fl, flow_kind=fl_kind)
        # 주식이 아닌 ETF(금·해외 등): 괴리율 = 종가 ÷ NAV - 1 (%) — 사려는 수요가 몰리면 +(프리미엄)
        prem = None
        if fl_kind != "stock" and "주식" not in (u.get("nh_category") or "") and u["code"] in etf_nav:   # 주식형은 구성종목을 못 받아도 괴리율 카드 대상 아님
            ps = (df["close"] / etf_nav[u["code"]].reindex(df.index).where(lambda x: x > 0) - 1).mul(100).dropna()
            if len(ps) >= 20:
                ps = ps.iloc[-1250:]
                (SITE_DATA / "prem").mkdir(parents=True, exist_ok=True)
                (SITE_DATA / "prem" / f"{u['code']}.json").write_text(json.dumps(
                    {"d": [d.strftime("%Y-%m-%d") for d in ps.index], "v": [round(float(x), 3) for x in ps]},
                    separators=(",", ":")), encoding="utf-8")
                prem = {"now": round(float(ps.iloc[-1]), 2), "avg20": round(float(ps.iloc[-20:].mean()), 2),
                        "spark": [round(float(x), 3) for x in ps.iloc[-60:]]}
        st = [theme_status.get(t) for t in u["themes"] if t in theme_status]
        etf_rows.append({
            "code": u["code"], "name": u["name"], "region": u["region"], "grade": u["risk_grade"],
            "themes": u["themes"], "tags": u["tags"],
            **({"theme_override": u.get("themes_name", [])} if u.get("theme_override") else {}),
            **({"theme_fix": {**tfix[u["code"]], "name_themes": u.get("themes_name", u["themes"])}} if u["code"] in tfix and (tfix[u["code"]]["removed"] or tfix[u["code"]]["related"]) else {}),
            "theme_status": next((s for s in ("유입 확인", "유입 초기") if s in st), st[0] if st else None),
            "chg_1d": round(float(df["close"].iloc[-1] / df["close"].iloc[-2] * 100 - 100), 2) if len(df) > 1 else None,
            "spark": _spark(df["close"]),
            "asof": df.index[-1].strftime("%Y-%m-%d"),
            "mktcap": mktcap.get(u["code"]),
            **({"holdings": hold[u["code"]]} if u["code"] in hold else {}),
            **({"premium": prem} if prem else {}),
            **{k: v for k, v in j.items()},
        })

    # 국내 시장 요약
    dom = {}
    if gaps:
        gp = pd.DataFrame(gaps).iloc[-500:]
        cnt = gp.notna().sum(axis=1)
        ok = cnt >= max(10, int(len(gaps) * 0.5))
        newh = ((gp >= -0.01).sum(axis=1) / cnt * 100)[ok]
        near = ((gp >= -sc.get("near_high_pct", 10)).sum(axis=1) / cnt * 100)[ok]
        if len(newh):
            ph = {}
            for e in etf_rows:
                if e.get("phase"):
                    ph[e["phase"]] = ph.get(e["phase"], 0) + 1
            dom["highs"] = {
                "total": int(cnt.iloc[-1]), "new": int((gp.iloc[-1] >= -0.01).sum()),
                "near": int((gp.iloc[-1] >= -sc.get("near_high_pct", 10)).sum()),
                "new_pct": round(float(newh.iloc[-1]), 1), "near_pct": round(float(near.iloc[-1]), 1),
                "near_pct_20d": round(float(near.iloc[-21]), 1) if len(near) > 20 else None,
                "phases": ph, "near_high_pct": sc.get("near_high_pct", 10),
                "hist": {"d": [d.strftime("%Y-%m-%d") for d in near.index],
                         "v": [round(float(x), 1) for x in near], "v2": [round(float(x), 1) for x in newh]},
            }
    b = indicators.compute(pd.DataFrame({"close": bench_dom, "value": etf_value[mk["benchmarks"]["domestic"]]}).dropna(), sc)
    dom["benchmark"] = {"name": "KODEX 200", "last": float(b["close"].iloc[-1]),
                        "above_ma60": bool(b["close"].iloc[-1] > b["ma60"].iloc[-1]),
                        "chg_20d": round(float(b["close"].iloc[-1] / b["close"].iloc[-21] * 100 - 100), 2),
                        "spark": _spark(b["close"])}
    if not flows.empty:
        daily = flows.groupby("date")[["foreign", "inst"]].sum().sort_index()
        dom["foreign_20d"] = float(daily["foreign"].iloc[-20:].sum())
        dom["inst_20d"] = float(daily["inst"].iloc[-20:].sum())
        dom["foreign_spark"] = [round(float(x) / 1e8) for x in daily["foreign"].rolling(20, min_periods=1).sum().iloc[-60:]]
        fr = daily["foreign"].rolling(20).sum().dropna()
        ins = daily["inst"].rolling(20).sum().reindex(fr.index)
        dom["foreign_hist"] = {"d": [pd.Timestamp(d).strftime("%Y-%m-%d") for d in fr.index],
                               "v": [round(float(x) / 1e8) for x in fr], "v2": [round(float(x) / 1e8) for x in ins]}
    if not stocks.empty:
        br = store.load("breadth")
        if br.empty:
            br = _breadth(stocks)
        else:   # 보관 요약 + 이번 시세(최신일 값 우선)
            br = pd.concat([br, _breadth(stocks)]).drop_duplicates(["date", "market"], keep="last")
        for m in ("KOSPI", "KOSDAQ"):
            x = br[br["market"] == m].sort_values("date")
            if len(x) >= 20:
                dom[f"adr_{m.lower()}"] = round(float(x["up"].iloc[-20:].sum() / max(1, x["down"].iloc[-20:].sum()) * 100), 1)
        tot = br.groupby("date")["value"].sum().sort_index()
        dom["market_value"] = float(tot.iloc[-1])
        dom["market_value_vs20"] = round(float(tot.iloc[-1] / tot.iloc[-20:].mean() * 100 - 100), 1)
        dom["market_value_spark"] = [round(float(x) / 1e12, 2) for x in tot.iloc[-60:]]
        dom["market_value_hist"] = {"d": [pd.Timestamp(d).strftime("%Y-%m-%d") for d in tot.index],
                                    "v": [round(float(x) / 1e12, 2) for x in tot]}
        adr = {}
        for m in ("KOSPI", "KOSDAQ"):
            x = br[br["market"] == m].set_index("date").sort_index()
            r = (x["up"].rolling(20).sum() / x["down"].rolling(20).sum().clip(lower=1) * 100).dropna()
            adr[m] = r
        if len(adr["KOSPI"]):
            k = adr["KOSPI"]
            dom["adr_hist"] = {"d": [pd.Timestamp(d).strftime("%Y-%m-%d") for d in k.index],
                               "v": [round(float(x), 1) for x in k],
                               "v2": [None if pd.isna(x) else round(float(x), 1) for x in adr["KOSDAQ"].reindex(k.index)]}

    # 국내 공포·탐욕 지수 (자체 산출): 코스피·원달러는 글로벌 보관 시세, ADR·수급은 국내 보관 자료
    try:
        gl = store.load("global_long")
        if not gl.empty:
            gl = gl.assign(date=pd.to_datetime(gl["date"])).pivot_table(index="date", columns="symbol", values="close").sort_index()
            brf = br if not stocks.empty else store.load("breadth")
            vk = store.load("vkospi")
            vk = vk.assign(date=pd.to_datetime(vk["date"])).set_index("date")["close"] if not vk.empty else None
            # 수급: 날짜마다 같은 종목 범위로 합산 (90일 이전은 추적 ETF 구성종목만 보관하므로 전 기간 구성종목 기준)
            ffl = flows[flows["ticker"].isin(set(pdf["ticker"]))] if not flows.empty and not pdf.empty else flows
            fg = fear_greed.compute(gl.get("^KS11"), gl.get("KRW=X"), brf, ffl, cfg.get("fear_greed"),
                                    vkospi=vk, hilo=store.load("hilo"))
            if fg:
                dom["fear_greed"] = fg
    except Exception as e:  # 지수 하나 때문에 국내 분석 전체가 멈추지 않게
        print("fear_greed 계산 실패:", e)

    # 백테스트: 신호별로 발생 뒤 5·10·20일 수익률
    bt_rows = []
    for u in uni:
        if u["code"] not in etf_close:
            continue
        df = pd.DataFrame({"close": etf_close[u["code"]], "value": etf_value[u["code"]]}).dropna()
        if len(df) < 200:
            continue
        ind = indicators.compute(df, sc)
        for key, idxs in indicators.signal_dates(ind, sc).items():
            for i in idxs:
                row = {"code": u["code"], "signal": key, "date": ind.index[i].strftime("%Y-%m-%d")}
                for h in (5, 10, 20):
                    row[f"r{h}"] = float(ind["close"].iloc[i + h] / ind["close"].iloc[i] * 100 - 100) if i + h < len(ind) else None
                bt_rows.append(row)
        # 기준선: 신호 판단이 가능한 모든 날에 샀다고 가정
        close = ind["close"].to_numpy()
        for i in range(sc["disparity_ma"], len(close)):
            row = {"code": u["code"], "signal": "_base"}
            for h in (5, 10, 20):
                row[f"r{h}"] = float(close[i + h] / close[i] * 100 - 100) if i + h < len(close) else None
            bt_rows.append(row)
    bt = pd.DataFrame(bt_rows)
    backtest = {"period_from": etf_close.index[0].strftime("%Y-%m-%d"),
                "period_to": etf_close.index[-1].strftime("%Y-%m-%d"), "types": []}
    # 표본 점검: 같은 날 여러 ETF에서 함께 난 신호는 사실상 한 번의 시장 움직임이므로 '신호 난 날 수'를 따로 센다.
    # 시장 국면: 신호 날 KODEX 200 종가가 120일선 위면 상승장, 아래면 하락장 (한쪽 국면에만 몰린 표본인지 보기)
    bclose = bench_dom.dropna()
    up_mkt = (bclose > bclose.rolling(120).mean()).where(bclose.rolling(120).count() >= 120)
    up_mkt.index = up_mkt.index.strftime("%Y-%m-%d")
    min_days = cfg.get("backtest", {}).get("min_signal_days", 30)
    min_n = cfg.get("backtest", {}).get("min_samples", 100)
    for key, name in [("_base", "기준: 아무 날에나 샀을 때"), *indicators.SIGNAL_NAMES.items()]:
        sub = bt[bt["signal"] == key] if not bt.empty else bt
        item = {"key": key, "name": name, "kind": "기준" if key == "_base" else "이탈" if key in indicators.EXIT else "진입",
                "signals": int(len(sub)), "horizons": {}}
        if key != "_base" and not sub.empty:
            reg = sub["date"].map(up_mkt)
            n20 = int(sub["r20"].notna().sum())
            item["sample"] = {
                "days": int(sub["date"].nunique()), "etfs": int(sub["code"].nunique()),
                "up": int((reg == True).sum()), "down": int((reg == False).sum()),  # noqa: E712
                "up_r20": round(float(sub.loc[reg == True, "r20"].mean()), 2) if sub.loc[reg == True, "r20"].notna().any() else None,  # noqa: E712
                "down_r20": round(float(sub.loc[reg == False, "r20"].mean()), 2) if sub.loc[reg == False, "r20"].notna().any() else None,  # noqa: E712
            }
            item["sample"]["low"] = item["sample"]["days"] < min_days or n20 < min_n
        for h in (5, 10, 20):
            col = f"r{h}"
            if not sub.empty and sub[col].notna().any():
                x = sub[col].dropna()
                item["horizons"][f"{h}일"] = {"n": int(len(x)), "avg": round(float(x.mean()), 2),
                                             "median": round(float(x.median()), 2),
                                             "win": round(float((x > 0).mean() * 100), 1)}
        backtest["types"].append(item)

    return {
        "asof": etf_close.index[-1].strftime("%Y-%m-%d"),
        "updated": now_kst(),
        "themes": results,
        "etfs": etf_rows,
        "domestic": dom,
        "backtest": backtest,
    }


def _theme_events(u: dict, tail: pd.DataFrame, theme_ev: dict) -> list[dict]:
    """이 ETF가 속한 테마의 자금흐름 기준 통과 시작(진입) · 종료(이탈) 날짜를 차트 위치로."""
    pos = {d: i for i, d in enumerate(tail.index)}
    out = []
    for t in u["themes"]:
        for kind, dates in theme_ev.get(t, {}).items():
            out += [{"i": pos[d], "type": kind, "theme": t} for d in dates if d in pos]
    return sorted(out, key=lambda e: e["i"])


def etf_flow(code: str, pdf: pd.DataFrame, flow_net: pd.DataFrame) -> pd.Series | None:
    """이 ETF 구성종목의 외국인+기관 순매수(원)를 ETF 안 비중으로 가중해 더한 하루 값."""
    if pdf.empty or flow_net.empty:
        return None
    w = pdf[pdf["code"] == code].groupby("ticker")["weight"].sum() / 100
    w = w[w.index.isin(flow_net.columns)]
    if w.sum() < 0.2:  # 국내 주식 비중이 작으면(금·해외·채권 등) 의미 없음
        return None
    have = flow_net[w.index].notna().any(axis=1)
    return (flow_net[w.index].fillna(0) @ w)[have]


def write_etf_chart(u: dict, ind: pd.DataFrame, sc: dict, theme_ev: dict | None = None, flow: pd.Series | None = None,
                    days: int | None = None, flow_kind: str = "stock") -> None:
    """ETF 상세 화면용 차트 데이터 (site/data/etf/코드.json). 보관 기간 전체(약 5년): 화면에서 기간·일/주/월을 고른다."""
    ev = indicators.events(ind, sc)
    tail = ind.iloc[-days:] if days else ind
    off = len(ind) - len(tail)

    def col(name, d=2):
        if name not in tail:
            return []
        return [None if pd.isna(x) else round(float(x), d) for x in tail[name]]

    def ohlc(name):
        # 거래가 없던 날은 시가·고가·저가가 0으로 오므로 종가로 채운다
        if name not in tail:
            return []
        s = tail[name].where(tail[name] > 0)
        return [None if pd.isna(x) else round(float(x), 2) for x in s.fillna(tail["close"])]

    out = {
        "code": u["code"], "name": u["name"], "themes": u["themes"],
        "dates": [d.strftime("%Y-%m-%d") for d in tail.index],
        "open": ohlc("open"), "high": ohlc("high"), "low": ohlc("low"),
        "close": col("close", 2), "value": [None if pd.isna(x) else round(float(x) / 1e8, 1) for x in tail["value"]],
        **{f"ma{m}": col(f"ma{m}") for m in [*sc.get("chart_ma", [20, 60]), sc["disparity_ma"]]},
        "chart_ma": sc.get("chart_ma", [20, 60]), "high250": col("high250"), "high_gap": col("high_gap", 1),
        "high_runs": [{"from": max(0, r["from"] - off), "to": r["to"] - off} for r in indicators.high_runs(ind, sc) if r["to"] >= off],
        "traps": [{**t, "from": t["from"] - off, "to": t["to"] - off} for t in indicators.high_traps(ind, sc) if t["to"] >= off],
        "disparity": col("disparity", 1), "rsi": col("rsi", 1), "macd": col("macd", 4), "macd_signal": col("macd_signal", 4),
        "events": {k: [int(i - off) for i in np.flatnonzero(v) if i >= off] for k, v in ev.items()},
        "ma_long": sc["disparity_ma"],
        "disparity_base": sc["disparity_base"], "disparity_break": sc["disparity_break"],
        "disp_level": col("disp_level", 1), "disparity_band": sc.get("disparity_band", 1),
        "disp_level_n": int(ind["disp_level_n"].iloc[-1]), "disp_level_auto": bool(ind["disp_level_auto"].iloc[-1]),
        "disp_sup": col("disp_sup", 1), "disp_sup_n": int(ind["disp_sup_n"].iloc[-1]), "disp_sup_auto": bool(ind["disp_sup_auto"].iloc[-1]),
        "rsi_overbought": sc["rsi_overbought"], "rsi_oversold": sc["rsi_oversold"],
        "theme_events": _theme_events(u, tail, theme_ev or {}),
        "div_lines": [{**d, "pt": [i - off for i in d["pt"]], "price": [i - off for i in d["price"]], "at": d["at"] - off}
                      for d in indicators.swing_divergences(ind, sc) if min(d["price"][0], d["pt"][0]) >= off],
        "trend": trend.chart(trend.analyze(ind["close"], sc), ind.index, off),
        "trend_w": trend.weekly_lines(ind["close"], sc),          # 주봉·월봉 차트용 추세선
        "trend_long": trend.long_line(ind["close"]),              # 장기 하락 추세선(검은 선)
    }
    if flow is not None and len(flow):
        fl = flow.reindex(tail.index)
        out["flow"] = [None if pd.isna(x) else round(float(x) / 1e8, 1) for x in fl]
        out["flow_kind"] = flow_kind
    path = SITE_DATA / "etf" / f"{u['code']}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def kr_alerts(prev: dict, cur: dict, cfg: dict) -> list[str]:
    n = cfg["notify"]
    out = []
    if not prev.get("etfs") or not any("signals" in e for e in prev["etfs"]):   # 처음이거나 기준이 바뀐 직후
        core = sum(1 for e in cur["etfs"] if e["verdict"] == "진입 신호")
        early = sum(1 for t in cur["themes"] if t["status"] in ("유입 초기", "유입 확인"))
        return [f"✅ 첫 분석 완료 ({cur['asof']}) · 유입 테마 {early}개 · 강세 전환 {core}개. 다음부터는 바뀐 것만 알립니다."]
    prev_etf = {e["code"]: e for e in prev.get("etfs", [])}
    prev_th = {t["theme"]: t["status"] for t in prev.get("themes", [])}
    if n["theme_status"]:
        for t in cur["themes"]:
            p = prev_th.get(t["theme"])
            if t["status"] != p and t["status"] in ("유입 초기", "유입 확인", "이탈"):
                out.append(f"📊 테마 [{t['theme']}] {p or '-'} → {t['status']} (점수 {t['score']}, 거래대금 {t['value_ratio']}배)")
    for e in cur["etfs"]:
        p = prev_etf.get(e["code"], {})
        new_sig = [x for x in e.get("signals", []) if x not in (p.get("signals") or [])]
        if not p or not new_sig:
            continue
        exits = [x for x in new_sig if x.startswith("③")]
        entries = [x for x in new_sig if not x.startswith("③")]
        info = f"이격도100 {e['disparity']} · RSI {e['rsi']} · 테마 {e['theme_status'] or '-'}"
        if n.get("entry_signal", True) and entries:
            out.append(f"🟦 강세 전환 | {e['name']} ({e['code']})\n   {' · '.join(entries)}\n   {info}")
        if n.get("exit_signal", True) and exits:
            out.append(f"🟧 과열 경계 | {e['name']} ({e['code']})\n   {' · '.join(exits)}\n   {info}")
    return out


# ───────────────────────── 실행 ─────────────────────────
def _kr_current(kr: dict) -> bool:
    """국내 자료 기준일이 최근 거래일(평일, 18시 이전이면 전 거래일)과 같거나 이후면 True. 공휴일은 무시(보수적으로 False 쪽)."""
    from datetime import datetime, timedelta
    asof = (kr or {}).get("asof")
    if not asof:
        return False
    now = datetime.now(timezone(timedelta(hours=9)))
    d = now.date() if now.hour >= 18 else now.date() - timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return str(asof)[:10] >= d.isoformat()


def main(mode: str) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg, mk, uni = settings(), markets(), universe()
    status = read_json(STATUS_FILE)
    prev_ok = status.get(mode, {}).get("ok", True)
    errors: list[str] = []
    warnings: list[str] = []
    alerts: list[str] = []
    ok = True

    if mode in ("global", "all"):
        try:
            g = globalmkt.collect(mk, cfg, errors, warnings)
            g["updated"] = now_kst()
            write_json(GL_FILE, g)
            try:
                altsrc.refresh_ovs_quotes(HISTORY)   # 미국장 마감 뒤 해외 구성종목 등락률 갱신
            except Exception as e:  # noqa: BLE001
                warnings.append(f"해외 구성종목 등락률 수집 실패: {e}")
        except Exception as e:  # noqa: BLE001
            log.exception("글로벌 수집 실패")
            errors.append(f"글로벌 수집 실패: {e}")
            ok = False
        news.collect(mk, errors)

    if mode == "news":          # 15분마다: 뉴스 · 주요 인사 발언만
        news.collect(mk, errors)

    if mode in ("kr", "all"):
        try:
            prev = read_json(KR_FILE)
            data = collect_kr(cfg, mk, uni, errors, warnings)
            cur = analyze_kr(cfg, mk, uni, *data, read_json(GL_FILE))
            alerts += kr_alerts(prev, cur, cfg)
            write_json(KR_FILE, cur)
        except Exception as e:  # noqa: BLE001
            log.exception("국내 수집 실패")
            if _kr_current(read_json(KR_FILE)):
                # 주말·늦게 도착한 예약 실행 등: 최근 거래일 자료는 이미 있으므로 화면에 실패로 띄우지 않음
                warnings.append(f"국내 재수집 실패(최근 거래일 자료는 이미 있음): {e}")
                # 테마 분류 등 설정 변경은 저장된 자료로 다시 계산해 반영
                try:
                    data = tuple(store.load(k) for k in ("etf_prices", "pdf", "stocks", "flows"))
                    write_json(KR_FILE, analyze_kr(cfg, mk, uni, *data, read_json(GL_FILE)))
                except Exception:  # noqa: BLE001
                    log.exception("저장 자료로 국내 재계산 실패")
            else:
                errors.append(f"국내 수집 실패: {e}")
                ok = False
        if mode == "kr":
            news.collect(mk, errors)

    status = {k: v for k, v in status.items() if not (mode == "all" and k in ("kr", "global"))}
    if mode == "kr" or mode == "global":
        status.pop("all", None)
    status[mode] = {"time": now_kst(), "ok": ok, "errors": errors[:50], "warnings": warnings[:50]}
    write_json(STATUS_FILE, status)
    latest = build_site.build()
    if mode in ("kr", "global", "all"):      # 시장분석: 숫자는 매번, AI 해설은 하루 두 번
        try:
            brief.update(mode, latest, warnings)
        except Exception as e:  # noqa: BLE001
            log.exception("시장분석 생성 실패")
            warnings.append(f"시장분석 생성 실패: {e}")
        try:
            theme_ai.update(mode, latest, warnings)   # 테마별 AI 해설 · 뉴스 논조 (하루 1회, 국내 갱신 때)
        except Exception as e:  # noqa: BLE001
            log.exception("테마 해설 생성 실패")
            warnings.append(f"테마 해설 생성 실패: {e}")
        status[mode]["warnings"] = warnings[:50]
        write_json(STATUS_FILE, status)
        build_site.build()

    # 매시간 도는 글로벌은 실패가 처음 생길 때만 알린다
    if not ok and cfg["notify"]["data_error"] and (mode != "global" or prev_ok):
        crit = [e for e in errors if "실패" in e and "FRED" not in e] or errors
        alerts.insert(0, f"⚠️ 데이터 갱신 실패 ({mode}): " + "; ".join(crit[:3]))
    notify.send(alerts)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "all"))
