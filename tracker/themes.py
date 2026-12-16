"""테마 자금유입 판정.

테마 = 농협 매매가능 ETF 에 붙은 테마 이름 (data/universe.csv).
국내 테마는 ETF 구성종목(PDF)의 거래대금 · 외국인/기관 순매수 · 확산으로,
해외 전용 테마는 해당 ETF 들의 거래대금 · 확산으로 판단한다.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

SKIP_THEMES = {"시장대표지수", "국내 지수", "대형주·그룹주", "해외 지수", "기타"}   # 구성종목 보정·테마 순위에서 빠짐
INDEX_GROUPS = ("국내 지수형", "해외 지수형")   # settings.index_groups: 테마처럼 계산·표시만 (순위·ETF 판정에는 안 씀)


def weeks_up(value: pd.Series) -> pd.Series:
    """주간 거래대금이 직전 12주 평균을 넘은 연속 주 수를, 날짜별로 돌려준다."""
    if value.dropna().empty:
        return pd.Series(0, index=value.index)
    wk = value.resample("W-FRI").sum(min_count=1)
    base = wk.shift(1).rolling(12, min_periods=4).mean()
    up = (wk > base).astype(int)
    streak = up.groupby((up != up.shift()).cumsum()).cumsum() * up
    daily = streak.reindex(value.index, method="ffill")
    return daily.fillna(0).astype(int)


def consecutive_true(flags: pd.Series) -> int:
    n = 0
    for v in reversed(flags.tolist()):
        if v:
            n += 1
        else:
            break
    return n


def _ret(close: pd.DataFrame, days: int) -> pd.DataFrame:
    return close / close.shift(days) - 1


def _theme_price(close: pd.DataFrame, ohlc: dict | None = None) -> pd.DataFrame:
    """테마 주가 봉: ETF마다 첫날 종가를 1로 맞춘 시가·고가·저가·종가를 ETF끼리 평균 (o, h, l, c)."""
    close = close.dropna(axis=1, how="all").ffill().bfill()
    if close.empty:
        return pd.DataFrame(columns=["o", "h", "l", "c"])
    base = close.iloc[0]
    out = {"c": (close / base).mean(axis=1)}
    for k, src in (("o", "open"), ("h", "high"), ("l", "low")):
        tbl = (ohlc or {}).get(src)
        if tbl is None:
            out[k] = out["c"]
            continue
        x = tbl.reindex(index=close.index, columns=close.columns)
        x = x.where(x > 0).fillna(close)                # 거래 없던 날(0)·빈 값은 종가로
        out[k] = (x / base).mean(axis=1)
    df = pd.DataFrame(out)
    df["h"] = df[["o", "h", "l", "c"]].max(axis=1)
    df["l"] = df[["o", "h", "l", "c"]].min(axis=1)
    return df


def theme_series(
    *,
    theme: str,
    etfs: list[dict],
    etf_close: pd.DataFrame,
    etf_value: pd.DataFrame,
    pdf: pd.DataFrame,
    stock_close: pd.DataFrame,
    stock_value: pd.DataFrame,
    flow_net: pd.DataFrame,
    bench_dom: pd.Series,
    bench_ovs: pd.Series,
    cfg: dict,
    etf_ohlc: dict | None = None,
    etf_cr: pd.DataFrame | None = None,
) -> dict | None:
    """테마 하나의 지표 시계열과 최신 판정."""
    t = cfg["theme"]
    codes = [e["code"] for e in etfs if e["code"] in etf_close.columns]
    if not codes:
        return None
    dom_codes = [e["code"] for e in etfs if e["region"] == "국내" and e["code"] in etf_close.columns]

    stocks: dict[str, float] = {}
    if dom_codes and not pdf.empty:
        sub = pdf[pdf["code"].isin(dom_codes) & (pdf["weight"] >= t["min_constituent_weight"])]
        stocks = (sub.groupby("ticker")["weight"].sum() / len(dom_codes)).to_dict()
        stocks = {k: v for k, v in stocks.items() if k in stock_close.columns}

    use_stocks = len(stocks) >= 3 and not stock_close.empty
    fl = None
    idx = stock_close.index if use_stocks else etf_close.index

    if use_stocks:
        tick = list(stocks)
        value = stock_value[tick].sum(axis=1, min_count=1)
        sc = stock_close[tick]
        ma = sc.rolling(t["breadth_ma"], min_periods=t["breadth_ma"]).mean()
        breadth = (sc > ma).sum(axis=1) / sc.notna().sum(axis=1).replace(0, np.nan) * 100
        if not flow_net.empty:
            fl = flow_net.reindex(index=idx, columns=tick).fillna(0).sum(axis=1)
            fl_sum = fl.rolling(t["flow_days"], min_periods=5).sum()
            val_sum = value.rolling(t["flow_days"], min_periods=5).sum()
            flow = fl_sum / val_sum.replace(0, np.nan) * 100   # 거래대금 대비 순매수 비율(%)
            flow_5d = fl.rolling(5, min_periods=3).sum()
            flow_amt = fl_sum
            flow_available = flow_net.index.nunique() >= 5
        else:
            flow = flow_5d = flow_amt = None
            flow_available = False
        basis = "구성종목"
    else:
        value = etf_value[codes].sum(axis=1, min_count=1)
        ec = etf_close[codes]
        ma = ec.rolling(t["breadth_ma"], min_periods=t["breadth_ma"]).mean()
        breadth = (ec > ma).sum(axis=1) / ec.notna().sum(axis=1).replace(0, np.nan) * 100
        flow = flow_5d = flow_amt = None
        flow_available = False
        basis = "ETF"
        # 주식이 아닌 ETF(금 등)·해외 ETF: 상장좌수 변화 × NAV = 설정·환매 자금을 자금흐름으로 쓴다
        if etf_cr is not None and not etf_cr.empty:
            cr = etf_cr.reindex(index=idx, columns=codes)
            have = cr.notna().any(axis=1)
            if have.sum() >= 5:
                fl = cr.fillna(0).sum(axis=1).where(have)
                fl_sum = fl.rolling(t["flow_days"], min_periods=5).sum()
                val_sum = value.rolling(t["flow_days"], min_periods=5).sum()
                flow = fl_sum / val_sum.replace(0, np.nan) * 100
                flow_5d = fl.rolling(5, min_periods=3).sum()
                flow_amt = fl_sum
                flow_available = True

    value = value.dropna()
    if len(value) < 61:
        return None
    vr = value.rolling(20).mean() / value.rolling(60).mean()
    wu = weeks_up(value)
    value_pass = (vr >= t["value_ratio_min"]) & (wu >= t["value_weeks_min"])

    region_dom = bool(dom_codes)
    bench = bench_dom if region_dom else bench_ovs
    er_codes = dom_codes or codes
    theme_ret = _ret(etf_close[er_codes], t["excess_days"]).mean(axis=1)
    bench_ret = bench / bench.shift(t["excess_days"]) - 1
    excess = ((theme_ret - bench_ret) * 100).reindex(value.index)
    excess_pass = excess > 0

    breadth = breadth.reindex(value.index)
    breadth_pass = breadth >= t["breadth_min_pct"]

    crit = {"value_trend": value_pass.reindex(value.index).fillna(False),
            "excess_return": excess_pass.fillna(False),
            "breadth": breadth_pass.fillna(False)}
    if flow is not None and flow_available:
        flow = flow.reindex(value.index)
        crit["flow"] = (flow > 0).fillna(False) & (flow_5d.reindex(value.index) > 0).fillna(False)
    passes = sum(c.astype(int) for c in crit.values())
    need = math.ceil(t["pass_ratio"] * len(crit))
    ok = passes >= need

    streak = consecutive_true(ok)
    spike = value / value.rolling(20).mean()
    recent_spike = bool((spike.iloc[-3:] >= t["event_spike_x"]).any())
    was_ok_recent = bool(ok.iloc[-21:-1].any())

    if ok.iloc[-1] and streak >= t["confirm_days"]:
        status = "유입 확인"
    elif ok.iloc[-1]:
        status = "유입 초기"
    elif recent_spike and not value_pass.iloc[-1]:
        status = "이벤트성"
    elif was_ok_recent:
        status = "이탈"
    else:
        status = "관찰"

    last = value.index[-1]
    raw = {
        "value_trend": float(vr.iloc[-1]),
        "excess_return": float(excess.iloc[-1]) if pd.notna(excess.iloc[-1]) else None,
        "breadth": float(breadth.iloc[-1]) if pd.notna(breadth.iloc[-1]) else None,
        "flow": float(flow.iloc[-1]) if (flow is not None and flow_available and pd.notna(flow.iloc[-1])) else None,
    }
    return {
        "theme": theme,
        "basis": basis,
        "flow_src": "stock" if use_stocks else ("cr" if flow_available else None),
        "region": "국내" if region_dom else "해외",
        "etf_codes": codes,
        "n_stocks": len(stocks) if use_stocks else 0,
        "top_stocks": sorted(stocks, key=stocks.get, reverse=True)[:8] if use_stocks else [],
        "raw": raw,
        "value_ratio": round(raw["value_trend"], 2),
        "weeks_up": int(wu.iloc[-1]),
        "flow_amt": float(flow_amt.iloc[-1]) if flow_amt is not None and flow_available and pd.notna(flow_amt.iloc[-1]) else None,
        "excess": None if raw["excess_return"] is None else round(raw["excess_return"], 2),
        "breadth": None if raw["breadth"] is None else round(raw["breadth"], 1),
        "criteria": {k: bool(v.iloc[-1]) for k, v in crit.items()},
        "passes": int(passes.iloc[-1]),
        "n_criteria": len(crit),
        "streak_days": streak,
        "status": status,
        "spike_today": round(float(spike.iloc[-1]), 2) if pd.notna(spike.iloc[-1]) else None,
        "asof": last.strftime("%Y-%m-%d"),
        "value_series": value.iloc[-60:],
        "ok_series": ok,                 # 날마다 기준 통과 여부 (차트의 테마 진입·이탈 표시용, 저장 전 제거)
        # 그래프 기간 + 20일 (순매수 누계의 20일 이동평균을 첫날부터 그리기 위해)
        "flow_daily": fl.reindex(value.index).iloc[-(t.get("flow_chart_days", 20) + 20):] if (fl is not None and flow_available) else None,
        # 테마 주가 흐름: 테마 ETF 종가를 각각 첫날 1로 맞춘 뒤 평균 (순매수 누계 그래프와 겹쳐 보기용)
        "price_daily": _theme_price(etf_close[er_codes].reindex(value.index).iloc[-(t.get("flow_chart_days", 20) + 1):], etf_ohlc),
        # 테마 화면 기간 선택용: 순매수 자료가 있는 모든 날의 하루 순매수(원)와 테마 주가 봉 (저장 전 별도 파일로 뺀다)
        # 순매수 자료가 없는 테마(금 등): 거래대금 · 20/60일 평균 · 테마 주가 봉 (최근 60일)
        "vp_hist": None if flow_available else _value_hist(value, etf_close[er_codes], etf_ohlc),
        "flow_hist": (_flow_hist(flow_net, list(stocks), etf_close[er_codes], etf_ohlc) if use_stocks
                      else _series_hist(fl, etf_close[er_codes], etf_ohlc)) if flow_available else None,
    }


def _value_hist(value: pd.Series, close: pd.DataFrame, ohlc: dict | None) -> dict | None:
    """순매수 없는 테마의 기간 선택용 전체 이력: 하루 거래대금(억원)과 테마 주가 봉(첫날 종가 = 100)."""
    value = value.dropna()
    if len(value) < 2:
        return None
    px = _theme_price(close.reindex(value.index), ohlc)
    if len(px) != len(value):
        return None
    return {"d": [d.strftime("%Y-%m-%d") for d in value.index],
            "v": [round(float(x) / 1e8, 1) for x in value],
            "p": [[round(float(r[k]) * 100, 3) for k in ("o", "h", "l", "c")] for _, r in px.iterrows()]}


def _series_hist(f: pd.Series, close: pd.DataFrame, ohlc: dict | None) -> dict | None:
    """하루 자금흐름(원) 시리즈 → 기간 선택용 이력 (자료 있는 날만)."""
    f = f.dropna()
    f = f[f.index.isin(close.index)]
    if len(f) < 2:
        return None
    px = _theme_price(close.reindex(f.index), ohlc)
    return {"d": [d.strftime("%Y-%m-%d") for d in f.index],
            "f": [round(float(x) / 1e8, 1) for x in f],
            "p": [[round(float(r[k]) * 100, 3) for k in ("o", "h", "l", "c")] for _, r in px.iterrows()] if len(px) == len(f) else None}


def _flow_hist(flow_net: pd.DataFrame, tick: list, close: pd.DataFrame, ohlc: dict | None) -> dict | None:
    if not tick or flow_net.empty:
        return None
    sub = flow_net.reindex(columns=tick)
    sub = sub[sub.notna().any(axis=1)]
    sub = sub[sub.index.isin(close.index)]
    if len(sub) < 2:
        return None
    f = sub.fillna(0).sum(axis=1)
    px = _theme_price(close.reindex(f.index), ohlc)
    return {"d": [d.strftime("%Y-%m-%d") for d in f.index],
            "f": [round(float(x) / 1e8, 1) for x in f],
            "p": [[round(float(r[k]) * 100, 3) for k in ("o", "h", "l", "c")] for _, r in px.iterrows()] if len(px) == len(f) else None}


def score(results: list[dict], cfg: dict) -> list[dict]:
    """테마 간 백분위 순위로 0~100 점수. 순매수 자료가 없는 테마는 나머지 항목으로 비중을 다시 나눈다."""
    w = cfg["theme"]["weights"]
    keys = list(w)
    df = pd.DataFrame([{k: r["raw"].get(k) for k in keys} for r in results])
    pct = df.rank(pct=True)
    for i, r in enumerate(results):
        tot = wsum = 0.0
        for k in keys:
            v = pct.loc[i, k]
            if pd.notna(v):
                tot += v * w[k]
                wsum += w[k]
        r["score"] = round(tot / wsum * 100) if wsum else 0
    order = {"유입 확인": 0, "유입 초기": 1, "관찰": 2, "이벤트성": 3, "이탈": 4}
    results.sort(key=lambda r: (order.get(r["status"], 9), -r["score"]))
    for n, r in enumerate(results, 1):
        r["rank"] = n
    return results


def score_against(items: list[dict], base: list[dict], cfg: dict) -> list[dict]:
    """지수형처럼 순위 밖 묶음의 점수: 일반 테마들(base) 사이에 하나씩 넣어 본 백분위로 계산.
    (자기들끼리만 순위를 매기면 2개 중 높은 쪽이 무조건 높게 나오므로)"""
    w = cfg["theme"]["weights"]
    for r in items:
        tot = wsum = 0.0
        for k in w:
            v = r["raw"].get(k)
            if v is None or pd.isna(v):
                continue
            vals = pd.Series([b["raw"].get(k) for b in base] + [v], dtype="float64").dropna()
            tot += vals.rank(pct=True).iloc[-1] * w[k]
            wsum += w[k]
        r["score"] = round(tot / wsum * 100) if wsum else 0
        r["rank"] = None
    return items


def holdings_fix(uni: list[dict], pdf: pd.DataFrame, cfg: dict) -> dict[str, dict]:
    """구성종목(PDF)으로 이름 기준 테마를 보정한다.

    1) 테마 대표 종목: 이름으로 한 테마에만 속한 '순수 테마 ETF'들의 평균 비중이 min_weight% 이상이고,
       전체 국내 주식 ETF 평균 비중의 lift 배 이상인 종목 (삼성전자처럼 어디에나 많은 종목은 특정 테마 대표로 보지 않음)
    2) ETF의 테마 노출 = 그 테마 대표 종목 비중의 합(%)
    3) 이름으로 붙은 테마인데 노출이 min_exposure% 미만이면 그 테마에서 뺀다 (예: 'AI반도체' 이름이지만 반도체만 담음 → AI·소프트웨어 제외)
    4) 이름에 없는 테마 노출이 related_min% 이상이면 '구성종목상 관련 테마'로 표시만 한다 (판정에는 넣지 않음)
    """
    hc = cfg.get("theme", {}).get("holdings_fix", {})
    if not hc.get("enabled", True) or pdf is None or pdf.empty:
        return {}
    W = {c: g.groupby("ticker")["weight"].sum() for c, g in pdf.groupby("code")}
    W = {c: w / w.sum() * 100 for c, w in W.items() if w.sum() >= 20}
    dom = [u for u in uni if u["region"] == "국내" and u["code"] in W]
    if not dom:
        return {}
    pure: dict[str, list[str]] = {}
    for u in dom:
        th = [t for t in u["themes"] if t not in SKIP_THEMES]
        if len(th) == 1 and not u.get("theme_override"):
            pure.setdefault(th[0], []).append(u["code"])
    if not pure:
        return {}
    M = pd.DataFrame({t: pd.concat([W[c] for c in cs], axis=1).fillna(0).mean(axis=1) for t, cs in pure.items()}).fillna(0)
    allw = pd.concat([W[u["code"]] for u in dom], axis=1).fillna(0).mean(axis=1).reindex(M.index).fillna(0)
    member = (M >= hc.get("member_min_weight", 1.0)) & M.ge(hc.get("member_lift", 2.5) * allw, axis=0)
    out = {}
    for u in dom:
        w = W[u["code"]]
        m = member.reindex(w.index).fillna(0).astype(bool)
        exp = {t: round(float(w[m[t]].sum()), 1) for t in member.columns}
        if u.get("theme_override"):
            continue
        cur = [t for t in u["themes"] if t not in SKIP_THEMES]
        removed = [t for t in cur if t in exp and exp[t] < hc.get("min_exposure", 10)]
        related = [] if any(t in SKIP_THEMES for t in u["themes"] if t != "기타") else \
            [t for t, v in sorted(exp.items(), key=lambda x: -x[1]) if v >= hc.get("related_min", 40) and t not in u["themes"]]
        out[u["code"]] = {"exp": {t: exp[t] for t in cur if t in exp}, "removed": removed, "related": related[:3]}
    return out
