"""글로벌 시장 · 매크로 지표 (Yahoo Finance, FRED).

Yahoo 는 비공식 출처라 금리·환율·원유·VIX 는 FRED 값과 교차 확인한다.
"""
from __future__ import annotations

import io
import json
import logging
import time

import numpy as np
import pandas as pd
import requests

from . import store
from .config import HISTORY, SITE_DATA
from .themes import weeks_up

log = logging.getLogger(__name__)
FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={}"


def yahoo(symbols: list[str], period: str = "2y") -> pd.DataFrame:
    """long 형태: date, symbol, close, volume. 빠진 기호는 한 번 더 받는다."""
    import yfinance as yf

    def _get(syms):
        return yf.download(syms, period=period, interval="1d", auto_adjust=False,
                           group_by="ticker", progress=False, threads=False)

    data = _get(symbols)
    missing = [s for s in symbols if s not in data.columns.get_level_values(0) or data[s]["Close"].dropna().empty]
    if missing:
        time.sleep(3)
        retry = _get(missing)
        frames = {s: data[s] for s in symbols if s not in missing}
        for s in missing:
            try:
                frames[s] = retry[s]
            except KeyError:
                if len(missing) == 1 and "Close" in retry.columns:
                    frames[s] = retry
        data = pd.concat(frames, axis=1) if frames else data
    rows = []
    for s in symbols:
        try:
            sub = data[s]
        except KeyError:
            continue
        sub = sub.dropna(subset=["Close"])
        if sub.empty:
            continue
        rows.append(pd.DataFrame({
            "date": pd.to_datetime(sub.index).tz_localize(None).normalize(),
            "symbol": s,
            "open": sub["Open"].astype(float).to_numpy() if "Open" in sub else float("nan"),
            "high": sub["High"].astype(float).to_numpy() if "High" in sub else float("nan"),
            "low": sub["Low"].astype(float).to_numpy() if "Low" in sub else float("nan"),
            "close": sub["Close"].astype(float).to_numpy(),
            "volume": sub["Volume"].astype(float).fillna(0).to_numpy(),
        }))
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(columns=["date", "symbol", "close", "volume"])


_FRED_DOWN = False  # 한 번 접속이 막히면 이번 실행에서는 나머지 FRED 요청을 건너뜀


TREASURY_CSV = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/"
                "{y}/all?type=daily_treasury_yield_curve&field_tdr_date_value={y}&page&_format=csv")


def treasury() -> pd.DataFrame:
    """미국 재무부 일별 국채 금리(만기별 열). 처음엔 약 10년치, 이후엔 올해(1월엔 작년도)만 받아 캐시에 합침."""
    old = store.load("treasury")
    y = pd.Timestamp.now().year
    years = range(y - 10, y + 1) if old.empty else ([y - 1, y] if pd.Timestamp.now().month == 1 else [y])
    parts = []
    for yy in years:
        r = requests.get(TREASURY_CSV.format(y=yy), timeout=30, headers={"User-Agent": "Mozilla/5.0 (nh-etf-tracker)"})
        r.raise_for_status()
        d = pd.read_csv(io.StringIO(r.text))
        d["date"] = pd.to_datetime(d["Date"], format="%m/%d/%Y")
        parts.append(d.drop(columns=["Date"]))
    new = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()
    df = store.upsert("treasury", new, ["date"])
    return df.set_index("date").sort_index()


def fred(series: str) -> pd.Series:
    global _FRED_DOWN
    if _FRED_DOWN:
        raise requests.ConnectionError("FRED 접속 지연으로 건너뜀")
    last = None
    for attempt in range(2):
        try:
            r = requests.get(FRED_CSV.format(series), timeout=15,
                             headers={"User-Agent": "Mozilla/5.0 (nh-etf-tracker)"})
            r.raise_for_status()
            break
        except requests.RequestException as e:
            last = e
            time.sleep(3)
    else:
        _FRED_DOWN = True
        raise last
    df = pd.read_csv(io.StringIO(r.text))
    df.columns = ["date", "value"]
    df["date"] = pd.to_datetime(df["date"])
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    return df.dropna().set_index("date")["value"]


LONG_DATES = 2700  # 확대 차트용 장기 시세 보관(약 10년)


def _long_store(px: pd.DataFrame, zs: set[str], warnings: list[str]) -> pd.DataFrame:
    """확대 차트(일·주·월봉)용 10년 시세. 처음 또는 모자란 기호만 10년치를 받고, 이후엔 최근 시세만 덧붙인다."""
    keys = ["date", "symbol"]
    long = store.load("global_long")
    cnt = long.groupby("symbol")["date"].nunique() if not long.empty else pd.Series(dtype=int)
    short = sorted(s for s in zs if cnt.get(s, 0) < 1500)
    if short:
        try:
            long = store.upsert("global_long", yahoo(short, "10y"), keys, keep_dates=LONG_DATES)
        except Exception as e:  # noqa: BLE001
            warnings.append(f"장기 시세(10년) 수집 실패: {type(e).__name__}")
    recent = px[px["symbol"].isin(zs)]
    if not recent.empty:
        long = store.upsert("global_long", recent, keys, keep_dates=LONG_DATES)
    return long


def _write_hist(key: str, h: dict) -> None:
    d = SITE_DATA / "hist"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{key}.json").write_text(json.dumps(h, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def _hist(close: pd.Series, ohlc: dict | None = None, n: int = 500) -> dict:
    """확대 차트용: 최근 n거래일 날짜·종가, 받을 수 있으면 시가·고가·저가(캔들)."""
    c = close.dropna().iloc[-n:]
    out = {"d": [d.strftime("%Y-%m-%d") for d in c.index], "v": [round(float(x), 4) for x in c]}
    if ohlc:
        cols = {k: s.reindex(c.index) for k, s in ohlc.items() if s is not None}
        if len(cols) == 3 and all(v.notna().mean() > 0.8 for v in cols.values()):
            for k, v in cols.items():
                out[k] = [None if pd.isna(x) else round(float(x), 4) for x in v]
    return out


def _stats(close: pd.Series, bp: bool = False) -> dict:
    """bp=True: 금리·스프레드처럼 %로 표시되는 값은 변화를 bp(0.01%p)로도 준다."""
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
        **({"chg_1d_bp": round(float(last - close.iloc[-2]) * 100, 1),
            "chg_20d_bp": round(float(last - close.iloc[-21]) * 100, 1) if len(close) > 20 else None} if bp else {}),
    }


def collect(mk: dict, cfg: dict, errors: list[str], warnings: list[str] | None = None) -> dict:
    warnings = errors if warnings is None else warnings
    syms: set[str] = set()
    for x in mk["us_indices"]:
        syms.add(x["symbol"])
    for x in mk["macro"]:
        syms.add(x["yahoo"])
        if x.get("cross"):
            syms.add(x["cross"])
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
    # 확대 차트용 장기 시세 → site/data/hist/키.json (화면에서 카드를 누를 때만 받음)
    zs = {x["symbol"] for x in mk["us_indices"]} | {x["yahoo"] for x in mk["macro"]} | {x["cross"] for x in mk["macro"] if x.get("cross")}
    long = _long_store(px, zs, warnings)
    lc = long.pivot_table(index="date", columns="symbol", values="close") if not long.empty else close
    lpiv = {k: long.pivot_table(index="date", columns="symbol", values=c)
            for k, c in (("o", "open"), ("h", "high"), ("l", "low")) if not long.empty and c in long and long[c].notna().any()}

    def hist(key, sym, scale=1.0):
        if sym not in lc:
            return False
        o = {k: (t[sym] * scale if sym in t else None) for k, t in lpiv.items()} if len(lpiv) == 3 else None
        _write_hist(key, _hist(lc[sym] * scale, o, n=LONG_DATES))
        return True

    out: dict = {"indices": [], "macro": [], "countries": [], "us_themes": []}
    for x in mk["us_indices"]:
        if x["symbol"] in close:
            out["indices"].append({**x, **_stats(close[x["symbol"]]), "hist": hist(x["key"], x["symbol"])})

    for x in mk["macro"]:
        if x.get("cross"):  # 교차 환율: cross ÷ yahoo (예: 원/위안 = 원/달러 ÷ 위안/달러)
            if x["cross"] not in close or x["yahoo"] not in close:
                continue
            s = (close[x["cross"]] / close[x["yahoo"]]).dropna()
            hok = False
            if x["cross"] in lc and x["yahoo"] in lc:
                _write_hist(x["key"], _hist((lc[x["cross"]] / lc[x["yahoo"]]).dropna(), None, n=LONG_DATES))
                hok = True
            out["macro"].append({**x, **_stats(s), "hist": hok, "source": "Yahoo", "check": None})
            continue
        s = close.get(x["yahoo"])
        if s is None:
            continue
        s = s.dropna()
        scale = float(x.get("scale", 1.0))  # 예: 엔화는 100엔 기준
        s = s * scale
        if x["key"] == "us10y" and len(s) and s.iloc[-1] > 20:
            s, scale = s / 10, 0.1
        item = {**x, **_stats(s, bp=x.get("unit") == "%"), "hist": hist(x["key"], x["yahoo"], scale), "source": "Yahoo", "check": None}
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
                warnings.append(f"FRED {x['fred']} 교차 확인 생략(접속 지연): {type(e).__name__}")
                item["check"] = "교차 확인 못 함"
        # 하루 변동이 비정상이면 표시
        if item.get("chg_1d") is not None and abs(item["chg_1d"]) > 8 and x["key"] in ("usdkrw", "us10y"):
            item["check"] = "이상값 의심"
        out["macro"].append(item)

    # FRED 전용 금리·신용 지표: 공식 출처 그대로, 확대 차트용 장기 시세도 함께
    # 미국 재무부 공식 국채 금리: 2년, 10년-2년 금리차, 3개월
    if mk.get("treasury_series"):
        try:
            tr = treasury()
            for x in mk["treasury_series"]:
                if x["col"] not in tr:
                    continue
                f = pd.to_numeric(tr[x["col"]], errors="coerce")
                if x.get("minus"):
                    f = f - pd.to_numeric(tr[x["minus"]], errors="coerce")
                f = f.dropna().round(4)
                if len(f) < 2:
                    continue
                _write_hist(x["key"], _hist(f, None, n=LONG_DATES))
                out["macro"].append({**x, **_stats(f, bp=True), "hist": True, "source": "Treasury", "check": None})
        except Exception as e:  # noqa: BLE001
            warnings.append(f"미국 재무부 금리 수집 실패: {type(e).__name__}")

    try:
        prev = {m["key"]: m for m in json.loads((HISTORY / "global_latest.json").read_text(encoding="utf-8")).get("macro", [])}
    except Exception:  # noqa: BLE001
        prev = {}
    for x in mk.get("fred_series", []):
        try:
            f = fred(x["fred"])
        except Exception as e:  # noqa: BLE001
            warnings.append(f"FRED {x['fred']} 수집 생략(접속 지연, 직전 값 유지): {type(e).__name__}")
            if x["key"] in prev:  # 접속이 막혀도 직전에 받은 값은 계속 보여줌
                out["macro"].append(prev[x["key"]])
            continue
        if len(f) < 2:
            continue
        _write_hist(x["key"], _hist(f, None, n=LONG_DATES))
        out["macro"].append({**x, **_stats(f, bp=True), "hist": True, "source": "FRED", "check": None})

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
    try:
        g = gld_holdings()
        if g:
            out["gld"] = g
    except Exception as e:  # noqa: BLE001
        warnings.append(f"GLD 금 보유량 수집 실패: {type(e).__name__}")
    return out


GLD_URL = "https://api.spdrgoldshares.com/api/v1/historical-archive?product=gld&exchange=NYSE&lang=en"
GLD_FILE = HISTORY / "gld.json"


def gld_holdings(min_hours: float = 6) -> dict | None:
    """세계 최대 금 ETF(SPDR Gold Shares, GLD)의 금 보유량(톤). 운용사 공식 일별 자료, 6시간에 한 번만 받는다."""
    prev = json.loads(GLD_FILE.read_text(encoding="utf-8")) if GLD_FILE.exists() else {}
    if prev.get("fetched") and time.time() - prev["fetched"] < min_hours * 3600 and prev.get("d"):
        d, v = prev["d"], prev["v"]
    else:
        r = requests.get(GLD_URL, timeout=60, headers={"User-Agent": "Mozilla/5.0"})
        r.raise_for_status()
        x = pd.read_excel(io.BytesIO(r.content), sheet_name="US GLD Historical Archive")
        dcol = next(c for c in x.columns if str(c).strip().lower() == "date")
        tcol = next(c for c in x.columns if "tonnes" in str(c).lower())
        s = pd.Series(pd.to_numeric(x[tcol], errors="coerce").to_numpy(),
                      index=pd.to_datetime(x[dcol], errors="coerce", format="mixed")).dropna()
        s = s[s.index.notna() & (s > 0)].sort_index()
        s = s[~s.index.duplicated(keep="last")].iloc[-LONG_DATES:]
        if len(s) < 30:
            return None
        d, v = [t.strftime("%Y-%m-%d") for t in s.index], [round(float(t), 2) for t in s]
        GLD_FILE.write_text(json.dumps({"fetched": time.time(), "d": d, "v": v}, separators=(",", ":")), encoding="utf-8")
    _write_hist("gld_tonnes", {"d": d, "v": v})
    ch = lambda k: round(v[-1] - v[-1 - k], 2) if len(v) > k else None  # noqa: E731
    return {"tonnes": v[-1], "asof": d[-1], "chg5": ch(5), "chg20": ch(20), "chg60": ch(60), "spark": v[-60:]}

