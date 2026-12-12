"""KRX 데이터 수집 (pykrx).

2026-02-27 부터 KRX 데이터 이용에 로그인이 필요하다.
pykrx 는 환경 변수 KRX_ID, KRX_PW 가 있으면 자동으로 로그인한다.
GitHub 저장소의 Secrets 에 KRX_ID, KRX_PW 를 넣어 둔다.
"""
from __future__ import annotations

import logging
import os
import time
from datetime import date, datetime, timedelta

import pandas as pd

log = logging.getLogger(__name__)

_stock = None


def stock():
    global _stock
    if not os.getenv("KRX_ID") or not os.getenv("KRX_PW"):
        raise RuntimeError("KRX 계정이 등록되지 않았습니다. 저장소 Settings → Secrets and variables → Actions 에 KRX_ID, KRX_PW 를 등록하세요.")
    if _stock is None:
        from pykrx import stock as s  # 가져올 때 로그인한다

        _stock = s
    return _stock


def ymd(d) -> str:
    return pd.Timestamp(d).strftime("%Y%m%d")


def _sleep(cfg: dict) -> None:
    time.sleep(cfg["data"]["request_sleep_sec"])


def business_days(benchmark: str, calendar_days: int = 400, end: date | None = None) -> list[pd.Timestamp]:
    """벤치마크 ETF 시세가 있는 날 = 거래일."""
    end = end or date.today()
    df = stock().get_etf_ohlcv_by_date(ymd(end - timedelta(days=calendar_days)), ymd(end), benchmark)
    if df is None or df.empty:
        raise RuntimeError("KRX에서 거래일을 받지 못했습니다. KRX 아이디·비밀번호가 맞는지, KRX 사이트에서 비밀번호 변경 요구가 없는지 확인하세요.")
    return [pd.Timestamp(x) for x in df.index]


def _col(df: pd.DataFrame, *names: str) -> str | None:
    for n in names:
        if n in df.columns:
            return n
    return None


def etf_ohlcv(code: str, start, end) -> pd.DataFrame:
    """ETF 일별 시세 + NAV + 상장좌수 (KRX [13103] 개별종목 시세 추이, 요청 1번)."""
    stock()  # 로그인
    from pykrx.website.krx.etx.core import 개별종목시세_ETF
    from pykrx.website.krx.etx.ticker import get_etx_isin

    df = 개별종목시세_ETF().fetch(ymd(start), ymd(end), get_etx_isin(code))
    if df is None or df.empty or "TRD_DD" not in df:
        return pd.DataFrame()
    num = lambda c: pd.to_numeric(df[c].astype(str).str.replace(",", ""), errors="coerce") if c in df else float("nan")  # noqa: E731
    out = pd.DataFrame({
        "date": pd.to_datetime(df["TRD_DD"].astype(str).str.replace("/", "-")),
        "code": code,
        "open": num("TDD_OPNPRC"), "high": num("TDD_HGPRC"), "low": num("TDD_LWPRC"), "close": num("TDD_CLSPRC"),
        "volume": num("ACC_TRDVOL"), "value": num("ACC_TRDVAL"), "nav": num("LST_NAV"),
        "shares": num("LIST_SHRS"),
    })
    out = out.dropna(subset=["close"]).sort_values("date").reset_index(drop=True)
    for c in ("open", "high", "low", "close", "volume", "value", "nav", "shares"):
        out[c] = out[c].astype(float)
    return out


def etf_pdf(code: str, on) -> pd.DataFrame:
    """ETF 구성종목 (PDF). 국내 주식 6자리 코드만 남긴다."""
    df = stock().get_etf_portfolio_deposit_file(code, ymd(on))
    if df is None or df.empty:
        return pd.DataFrame()
    df = df.copy()
    df.index = df.index.astype(str)
    wcol = _col(df, "비중")
    if wcol is None:
        amt = _col(df, "금액", "평가금액")
        if amt is None:
            return pd.DataFrame()
        total = df[amt].astype(float).sum()
        df["비중"] = df[amt].astype(float) / total * 100 if total else 0
        wcol = "비중"
    out = pd.DataFrame({"ticker": df.index, "weight": df[wcol].astype(float).to_numpy()})
    out = out[out["ticker"].str.fullmatch(r"\d{6}")]
    out.insert(0, "code", code)
    return out


def market_day(on, market: str) -> pd.DataFrame:
    """하루치 전 종목 시세."""
    df = stock().get_market_ohlcv_by_ticker(ymd(on), market=market)
    if df is None or df.empty:
        return pd.DataFrame()
    out = pd.DataFrame({
        "date": pd.Timestamp(on),
        "ticker": df.index.astype(str),
        "market": market,
        "close": df[_col(df, "종가")].astype(float).to_numpy(),
        "value": df[_col(df, "거래대금")].astype(float).to_numpy(),
        "chg": df[_col(df, "등락률")].astype(float).to_numpy(),
    })
    return out[out["close"] > 0]


def etf_mktcap(on) -> dict[str, float]:
    """그날 ETF 전종목의 시가총액(원). KRX [13101] 전종목 시세 표의 MKTCAP."""
    stock()  # 로그인
    from pykrx.website.krx.etx.core import 전종목시세_ETF

    df = 전종목시세_ETF().fetch(ymd(on))
    if df is None or df.empty or "MKTCAP" not in df:
        return {}
    cap = pd.to_numeric(df["MKTCAP"].astype(str).str.replace(",", ""), errors="coerce")
    return {str(c): float(v) for c, v in zip(df["ISU_SRT_CD"].astype(str), cap) if pd.notna(v) and v > 0}


def flows_day(on, market: str) -> pd.DataFrame:
    """하루치 종목별 외국인·기관 순매수 거래대금(원)."""
    parts = {}
    names = {}
    for investor, key in (("외국인", "foreign"), ("기관합계", "inst")):
        df = stock().get_market_net_purchases_of_equities(ymd(on), ymd(on), market, investor)
        if df is None or df.empty:
            parts[key] = pd.Series(dtype=float)
            continue
        df.index = df.index.astype(str)
        parts[key] = df[_col(df, "순매수거래대금")].astype(float)
        nm = _col(df, "종목명")
        if nm:
            names.update(df[nm].to_dict())
    out = pd.DataFrame(parts).fillna(0.0)
    out.index.name = "ticker"
    out = out.reset_index()
    out.insert(0, "date", pd.Timestamp(on))
    out["market"] = market
    out["name"] = out["ticker"].map(names)
    return out


def ticker_name(ticker: str) -> str:
    try:
        return stock().get_market_ticker_name(ticker)
    except Exception:  # noqa: BLE001
        return ticker


def today_str() -> str:
    return datetime.now().strftime("%Y-%m-%d")
