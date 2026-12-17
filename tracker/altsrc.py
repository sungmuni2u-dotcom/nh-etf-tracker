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


# ── 해외 구성종목 → 미국 티커 · 전일 미국장 등락률 (야후 파이낸스) ──
_US_EX = {"NMS", "NYQ", "NGM", "NCM", "ASE", "PCX", "BTS", "NAS", "NYS", "PNK", "OQX", "OQB"}


def _clean_name(n: str) -> str:
    import re
    n = n.upper()
    n = re.sub(r"[-\s]+(SPON(SORED)?\s*ADR|ADR|CL(ASS)?\s*[A-C]|REG|NPV)\b.*$", "", n)
    n = re.sub(r"-\s*[A-C]$", "", n)
    return n.strip(" -.,")


def _strip_sfx(n: str) -> str:
    import re
    return re.sub(r"\b(INC|CORP|CORPORATION|CO|LTD|PLC|PBC|HOLDINGS?|GROUP|N\.?V\.?|S\.?A\.?|AG|SE|THE|COMPANY)\b\.?", "", n).replace(",", " ").strip()


def resolve_us_symbol(name: str) -> str | None:
    """'NVIDIA CORP' → 'NVDA'. 미국 거래소(장외 ADR 포함) 주식·ETF 중 첫 결과."""
    for q in dict.fromkeys([_clean_name(name), _strip_sfx(_clean_name(name))]):
        if not q:
            continue
        try:
            r = requests.get("https://query2.finance.yahoo.com/v1/finance/search",
                             params={"q": q, "quotesCount": 6, "newsCount": 0}, headers=UA, timeout=15)
            quotes = r.json().get("quotes", [])
        except Exception as e:  # noqa: BLE001
            log.warning("야후 티커 검색 실패 %s: %s", q, e)
            quotes = []
        for x in quotes:
            if x.get("exchange") in _US_EX and x.get("quoteType") in ("EQUITY", "ETF"):
                return x["symbol"]
        time.sleep(0.3)
    return None


def yahoo_quotes(symbols: list[str]) -> dict[str, dict]:
    """{sym: {chg: 직전 정규장 등락률(%), date: 미국 날짜}} — 20개씩 묶어서 요청."""
    out: dict[str, dict] = {}
    syms = sorted(set(s for s in symbols if s))
    for i in range(0, len(syms), 20):
        try:
            r = requests.get("https://query1.finance.yahoo.com/v7/finance/spark",
                             params={"symbols": ",".join(syms[i:i + 20]), "range": "5d", "interval": "1d"}, headers=UA, timeout=20)
            res = (r.json().get("spark") or {}).get("result") or []
        except Exception as e:  # noqa: BLE001
            log.warning("야후 시세 묶음 실패: %s", e)
            continue
        for x in res:
            m = ((x.get("response") or [{}])[0].get("meta") or {})
            chg, t = m.get("regularMarketChangePercent"), m.get("regularMarketTime")
            if chg is None or not t:
                continue
            d = pd.Timestamp(t, unit="s", tz="UTC").tz_convert("America/New_York").strftime("%Y-%m-%d")
            out[x["symbol"]] = {"chg": round(float(chg), 2), "date": d}
        time.sleep(0.5)
    return out


def refresh_ovs_quotes(history_dir) -> None:
    """ovs_holdings.json 의 해외 종목에 티커를 붙이고(한 번 찾으면 ovs_symbols.json 에 보관),
    전일 미국장 등락률을 ovs_quotes.json 에 저장."""
    import json
    import re
    hp, sp, qp = history_dir / "ovs_holdings.json", history_dir / "ovs_symbols.json", history_dir / "ovs_quotes.json"
    if not hp.exists():
        return
    hold = json.loads(hp.read_text(encoding="utf-8"))
    syms = json.loads(sp.read_text(encoding="utf-8")) if sp.exists() else {}
    for v in hold.values():
        for it in v.get("items", []):
            n = it.get("name", "")
            if n in syms or re.search("[가-힣]", n) or not re.search("[A-Za-z]", n):
                continue
            syms[n] = resolve_us_symbol(n)
    sp.write_text(json.dumps(syms, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    q = yahoo_quotes([s for s in syms.values() if s])
    if q:
        qp.write_text(json.dumps({"by_name": {n: q[s] for n, s in syms.items() if s in q}}, ensure_ascii=False, indent=1), encoding="utf-8")
