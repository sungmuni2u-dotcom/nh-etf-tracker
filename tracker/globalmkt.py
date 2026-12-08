"""글로벌 시장 · 매크로 지표 (Yahoo Finance, FRED).

Yahoo 는 비공식 출처라 금리·환율·원유·VIX 는 FRED 값과 교차 확인한다.
"""
from __future__ import annotations

import io
import logging

import numpy as np
import pandas as pd
import requests

from . import store
from .themes import weeks_up

log = logging.getLogger(__name__)
FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={}"


def yahoo(symbols: list[str], period: str = "2y") -> pd.DataFrame:
    """long 형태: date, symbol, close, volume."""
    import yfinance as yf

    data = yf.download(symbols, period=period, interval="1d", auto_adjust=False,
                       group_by="ticker", progress=False, threads=True)
    rows = []
    for s in symbols:
        try:
            sub = data[s] if len(symbols) > 1 else data
        except KeyError:
            continue
        sub = sub.dropna(subset=["Close"])
        if sub.empty:
            continue
        rows.append(pd.DataFrame({
            "date": pd.to_datetime(sub.index).tz_localize(None).normalize(),
            "symbol": s,
            "close": sub["Close"].astype(float).to_numpy(),
            "volume": sub["Volume"].astype(float).fillna(0).to_numpy(),
        }))
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(columns=["date", "symbol", "close", "volume"])


def fred(series: str) -> pd.Series:
    r = requests.get(FRED_CSV.format(series), timeout=30, headers={"User-Agent": "nh-etf-tracker"})
    r.raise_for_status()
    df = pd.read_csv(io.StringIO(r.text))
    df.columns = ["date", "value"]
    df["date"] = pd.to_datetime(df["date"])
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    return df.dropna().set_index("date")["value"]


def _stats(close: pd.Series) -> dict:
    close = close.dropna()
    if len(close) < 2:
        return {}
    last = close.iloc[-1]

    def chg(n):
        return round((last / close.iloc[-n - 1] - 1) * 100, 2) if len(close) > n else None

    ma20 = close.rolling(20).mean().iloc[-1]
    ma60 = close.rolling(60).mean().iloc[-1]
    return {
        "last": round(float(last), 4),
        "chg_1d": chg(1),
        "chg_20d": chg(20),
        "above_ma20": bool(last > ma20) if pd.notna(ma20) else None,
        "above_ma60": bool(last > ma60) if pd.notna(ma60) else None,
        "asof": close.index[-1].strftime("%Y-%m-%d"),
        "spark": [round(float(x), 4) for x in close.iloc[-60:]],
    }


def collect(mk: dict, cfg: dict, errors: list[str]) -> dict:
    syms: set[str] = set()
    for x in mk["us_indices"]:
        syms.add(x["symbol"])
    for x in mk["macro"]:
        syms.add(x["yahoo"])
    for x in mk["countries"]:
        syms.add(x["symbol"])
    syms.add(mk["us_themes"]["benchmark"])
    for it in mk["us_themes"]["items"]:
        syms.update(it["symbols"])

    try:
        new = yahoo(sorted(syms))
        px = store.upsert("global", new, ["date", "symbol"], keep_dates=600)
    except Exception as e:  # noqa: BLE001
        errors.append(f"Yahoo 시세 수집 실패: {e}")
        px = store.load("global")
    if px.empty:
        return {}
    close = px.pivot_table(index="date", columns="symbol", values="close")
    vol = px.pivot_table(index="date", columns="symbol", values="volume")

    out: dict = {"indices": [], "macro": [], "countries": [], "us_themes": []}
    for x in mk["us_indices"]:
        if x["symbol"] in close:
            out["indices"].append({**x, **_stats(close[x["symbol"]])})

    for x in mk["macro"]:
        s = close.get(x["yahoo"])
        if s is None:
            continue
        s = s.dropna()
        if x["key"] == "us10y" and len(s) and s.iloc[-1] > 20:
            s = s / 10
        item = {**x, **_stats(s), "source": "Yahoo", "check": None}
        if x.get("fred"):
            try:
                f = fred(x["fred"])
                item["fred_last"] = round(float(f.iloc[-1]), 4)
                item["fred_asof"] = f.index[-1].strftime("%Y-%m-%d")
                common = s.index.intersection(f.index)
                if len(common):
                    d = common[-1]
                    a, b = float(s[d]), float(f[d])
                    if "tolerance_pct" in x:
                        bad = abs(a / b - 1) * 100 > x["tolerance_pct"]
                    else:
                        bad = abs(a - b) > x.get("tolerance_abs", 0)
                    item["check"] = "확인 필요" if bad else "일치"
                    item["check_date"] = d.strftime("%Y-%m-%d")
                # 20일 변화는 공식 출처(FRED) 기준으로도 계산
                if len(f) > 21:
                    item["fred_chg_20d"] = round(float(f.iloc[-1] - f.iloc[-21]), 4)
            except Exception as e:  # noqa: BLE001
                errors.append(f"FRED {x['fred']} 수집 실패: {e}")
        # 하루 변동이 비정상이면 표시
        if item.get("chg_1d") is not None and abs(item["chg_1d"]) > 8 and x["key"] in ("usdkrw", "us10y"):
            item["check"] = "이상값 의심"
        out["macro"].append(item)

    for x in mk["countries"]:
        if x["symbol"] in close:
            out["countries"].append({**x, **_stats(close[x["symbol"]])})

    t = cfg["theme"]
    bench = close.get(mk["us_themes"]["benchmark"])
    for it in mk["us_themes"]["items"]:
        cols = [c for c in it["symbols"] if c in close]
        if not cols or bench is None:
            continue
        c = close[cols]
        r20 = (c / c.shift(20) - 1).mean(axis=1)
        b20 = bench / bench.shift(20) - 1
        excess = (r20 - b20) * 100
        dollar = (close[cols] * vol[cols]).sum(axis=1, min_count=1).dropna()
        vr = dollar.rolling(20).mean() / dollar.rolling(60).mean()
        wu = weeks_up(dollar)
        above = (c > c.rolling(20).mean()).mean(axis=1) * 100
        crit = [
            bool(excess.dropna().iloc[-1] > 0) if excess.notna().any() else False,
            bool(vr.dropna().iloc[-1] >= t["value_ratio_min"]) if vr.notna().any() else False,
            bool(wu.iloc[-1] >= t["value_weeks_min"]) if len(wu) else False,
        ]
        ok_series = ((excess > 0) & (vr >= t["value_ratio_min"])).fillna(False)
        streak = 0
        for v in reversed(ok_series.tolist()):
            if v:
                streak += 1
            else:
                break
        out["us_themes"].append({
            "name": it["name"],
            "symbols": cols,
            "theme": it["theme"],
            "excess_20d": round(float(excess.dropna().iloc[-1]), 2) if excess.notna().any() else None,
            "value_ratio": round(float(vr.dropna().iloc[-1]), 2) if vr.notna().any() else None,
            "weeks_up": int(wu.iloc[-1]) if len(wu) else 0,
            "above_ma20_pct": round(float(above.iloc[-1]), 0) if pd.notna(above.iloc[-1]) else None,
            "streak_days": streak,
            "strong": sum(crit) >= 2,
            "asof": c.dropna(how="all").index[-1].strftime("%Y-%m-%d"),
        })
    out["us_themes"].sort(key=lambda r: (-(r["excess_20d"] or -999)))
    return out
