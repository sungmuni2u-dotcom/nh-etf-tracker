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
    """ETF 구성종목 (PDF, KRX [13108]). 국내 주식 6자리 코드만 남긴다.
    pykrx 래퍼는 KRX 응답 칸이 조금만 달라도 실패하거나(칸 없음) 비중을 0으로 돌려줘서, 원본 응답을 직접 읽는다.
    비중(COMPST_RTO)이 비어 있으면 평가금액(VALU_AMT)·구성금액(COMPST_AMT)으로 비중을 다시 계산한다."""
    stock()  # 로그인
    from pykrx.website.krx.etx.core import PDF
    from pykrx.website.krx.etx.ticker import get_etx_isin

    raw = PDF().fetch(ymd(on), get_etx_isin(code))
    if raw is None or raw.empty:
        return pd.DataFrame()
    cd = next((c for c in raw.columns if c.endswith("ISU_CD")), None)
    if cd is None:
        log.warning("구성종목 응답 형식 다름 %s: %s", code, list(raw.columns)[:12])
        return pd.DataFrame()
    num = lambda c: (pd.to_numeric(raw[c].astype(str).str.replace(",", "").str.strip().replace({"-": None, "": None}), errors="coerce")  # noqa: E731
                     if c in raw else pd.Series(float("nan"), index=raw.index))
    tick = raw[cd].astype(str).str.strip().map(lambda x: (x[3:9] if x.startswith("KR7") else "") if len(x) == 12 else x)   # ISIN: 주식(KR7…)만, 현금·채권 등은 제외
    w = num("COMPST_RTO")
    how = "비중"
    if w.fillna(0).sum() < 1:
        for c in ("VALU_AMT", "COMPST_AMT"):
            amt = num(c)
            if amt.fillna(0).sum() > 0:
                w, how = amt / amt.fillna(0).sum() * 100, c
                break
    out = pd.DataFrame({"ticker": tick.to_numpy(), "weight": w.fillna(0).to_numpy()})
    out = out[out["ticker"].str.fullmatch(r"\d{6}")]
    if how != "비중" or out["weight"].sum() < 20:
        log.info("구성종목 %s: %d행(응답 %d행) · 비중 합 %.1f%% (%s 기준) · 칸 %s", code, len(out), len(raw), out["weight"].sum(), how, list(raw.columns)[:10])
    out.insert(0, "code", code)
    return out


def etf_pdf_foreign(code: str, on) -> pd.DataFrame:
    """해외 ETF 구성종목 (PDF): 종목명·비중. 현금·선물·예금 등은 뺀다 (화면 표시용, 판정에는 안 씀)."""
    stock()  # 로그인
    from pykrx.website.krx.etx.core import PDF
    from pykrx.website.krx.etx.ticker import get_etx_isin

    raw = PDF().fetch(ymd(on), get_etx_isin(code))
    if raw is None or raw.empty:
        return pd.DataFrame()
    nm = next((c for c in raw.columns if c.endswith("ISU_NM")), None) or next((c for c in raw.columns if c.endswith("_NM")), None)
    if nm is None:
        log.warning("해외 구성종목 응답 형식 다름 %s: %s", code, list(raw.columns)[:12])
        return pd.DataFrame()
    num = lambda c: (pd.to_numeric(raw[c].astype(str).str.replace(",", "").str.strip().replace({"-": None, "": None}), errors="coerce")  # noqa: E731
                     if c in raw else pd.Series(float("nan"), index=raw.index))
    w = num("COMPST_RTO")
    if w.fillna(0).sum() < 1:
        for c in ("VALU_AMT", "COMPST_AMT"):
            amt = num(c)
            if amt.fillna(0).sum() > 0:
                w = amt / amt.fillna(0).sum() * 100
                break
    # KRX는 해외 주식의 비중·금액을 '-'로 줌 → 일부만 있으면 비중이 틀어지므로(예: 국내 1종목 100%) 쓰지 않고 네이버로
    if w.isna().mean() > 0.1:
        log.info("해외 구성종목 %s: 비중 빠진 행 %.0f%% → KRX 자료 안 씀", code, w.isna().mean() * 100)
        return pd.DataFrame()
    log.info("해외 구성종목 %s 칸 %s 첫 행 %s", code, list(raw.columns)[:14], raw.iloc[0].tolist()[:8])
    out = pd.DataFrame({"name": raw[nm].astype(str).str.strip().to_numpy(), "weight": w.fillna(0).to_numpy()})
    junk = r"원화|현금|예금|CASH|Cash|USD|달러|선물|FUTURE|Future|설정현금|미수|미지급|기타"
    out = out[(out["weight"] > 0) & ~out["name"].str.contains(junk, regex=True) & (out["name"] != "")]
    return out.sort_values("weight", ascending=False).reset_index(drop=True)


def pdf_ok(df: pd.DataFrame) -> bool:
    """쓸 만한 구성종목인지: 국내 주식 비중 합이 20% 이상 (금·해외 ETF는 원래 여기 해당 안 됨)."""
    return not df.empty and df["weight"].sum() >= 20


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


def vkospi(start, end) -> pd.DataFrame:
    """코스피200 변동성지수(VKOSPI) 일별 종가. KRX 지수 그룹 1 · 코드 300.
    한 번에 받는 기간이 제한돼 1년씩 나눠 받는다."""
    from pykrx.website.krx.market.core import 개별지수시세
    stock()   # 로그인 확인
    a, end = pd.Timestamp(start), pd.Timestamp(end)
    out = []
    while a <= end:
        b = min(end, a + pd.Timedelta(days=364))
        df = 개별지수시세().fetch("300", "1", ymd(a), ymd(b))
        if df is not None and not df.empty:
            out.append(pd.DataFrame({"date": pd.to_datetime(df["TRD_DD"].str.replace("/", "-")),
                                     "close": pd.to_numeric(df["CLSPRC_IDX"].astype(str).str.replace(",", ""), errors="coerce")}))
        a = b + pd.Timedelta(days=1)
        time.sleep(0.5)
    if not out:
        return pd.DataFrame(columns=["date", "close"])
    df = pd.concat(out, ignore_index=True).dropna()
    return df[df["close"] > 0].drop_duplicates("date").sort_values("date").reset_index(drop=True)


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
