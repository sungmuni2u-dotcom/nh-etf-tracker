"""KRX에서 못 받을 때 쓰는 대체 자료원.

- 시세: 야후 파이낸스 차트 API ({code}.KS / .KQ) — NAV·상장좌수는 없음(빈 값)
- 해외 ETF 구성종목: 네이버 증권 ETF 분석 (상위 10종목)
"""
from __future__ import annotations

import logging
import time

import pandas as pd
import requests

log = logging.getLogger(__name__)
UA = {"User-Agent": "Mozilla/5.0"}


def yahoo_ohlcv(code: str, start, end) -> pd.DataFrame:
    p1 = int(pd.Timestamp(start).timestamp())
    p2 = int((pd.Timestamp(end) + pd.Timedelta(days=1)).timestamp())
    for suf in (".KS", ".KQ"):
        try:
            r = requests.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{code}{suf}",
                             params={"period1": p1, "period2": p2, "interval": "1d"}, headers=UA, timeout=20)
            res = (r.json().get("chart") or {}).get("result") or []
        except Exception as e:  # noqa: BLE001
            log.warning("야후 시세 실패 %s%s: %s", code, suf, e)
            continue
        if not res or not res[0].get("timestamp"):
            continue
        q = res[0]["indicators"]["quote"][0]
        ts = pd.to_datetime(res[0]["timestamp"], unit="s", utc=True).tz_convert("Asia/Seoul").tz_localize(None).normalize()
        out = pd.DataFrame({"date": ts, "code": code, "open": q.get("open"), "high": q.get("high"), "low": q.get("low"),
                            "close": q.get("close"), "volume": q.get("volume")})
        out = out.dropna(subset=["close"])
        out["value"] = out["close"] * out["volume"]   # 거래대금 근사 (종가 × 거래량)
        out["nav"] = float("nan")
        out["shares"] = float("nan")
        for c in ("open", "high", "low", "close", "volume", "value", "nav", "shares"):
            out[c] = out[c].astype(float)
        return out.drop_duplicates("date", keep="last").sort_values("date").reset_index(drop=True)
    return pd.DataFrame()


def naver_holdings(code: str) -> list[dict]:
    """[{name, w}] 상위 10종목. 비중을 안 주면 w=None."""
    items = []
    for _ in range(3):
        try:
            r = requests.get(f"https://m.stock.naver.com/api/stock/{code}/etfAnalysis", headers=UA, timeout=20)
            items = r.json().get("etfTop10MajorConstituentAssets") or []
        except Exception as e:  # noqa: BLE001
            log.warning("네이버 구성종목 실패 %s: %s", code, e)
        if items:
            break
        time.sleep(1.5)
    out = []
    for x in items:
        nm = (x.get("itemName") or "").strip()
        if not nm or any(k in nm for k in ("원화", "현금", "예금", "CASH", "선물")):
            continue
        w = pd.to_numeric(str(x.get("etfWeight", "")).replace("%", "").replace(",", ""), errors="coerce")
        out.append({"name": nm, "w": (round(float(w), 2) if pd.notna(w) else None)})
    return out
