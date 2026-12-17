"""국내 공포·탐욕 지수 (자체 산출).

6개 항목을 각각 최근 window 거래일 값 중 어디쯤인지(백분위) 0~100으로 바꾼 뒤 평균한다.
0 = 극단적 공포, 100 = 극단적 탐욕. 시장 심리 상태를 보여주는 참고 정보이며 매수·매도 판단 기준이 아니다.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

# 항목: (이름, 설명, 높을수록 공포인가)
ITEMS = {
    "mom": ("모멘텀", "코스피 ÷ 125일선", False),
    "adr": ("시장 폭 (ADR)", "코스피+코스닥 20일", False),
    "flow": ("외국인·기관 수급", "20일 순매수 합계 (추적 ETF 구성종목)", False),
    "vol": ("변동성 (VKOSPI)", "코스피200 변동성지수 (높을수록 공포)", True),
    "hl": ("가격 강도", "52주 종가 신고가 ÷ (신고가+신저가) 종목, 10일 합계", False),
    "psy": ("투자 심리도", "최근 10일 중 오른 날", False),
    "fx": ("환율 압력", "원/달러 20일 변화 (오를수록 공포)", True),
}
ZONES = [(25, "극단적 공포"), (45, "공포"), (55, "중립"), (75, "탐욕"), (100, "극단적 탐욕")]


def zone(v: float) -> str:
    return next(lbl for e, lbl in ZONES if v <= e)


def _pct_rank(s: pd.Series, window: int, min_n: int) -> pd.Series:
    """각 날의 값이 직전 window 거래일(그날 포함) 값 중 몇 % 위치인지 (같은 값은 절반)."""
    def pr(w):
        w = w[~np.isnan(w)]
        if len(w) < min_n:
            return np.nan
        last, prev = w[-1], w[:-1]
        return ((prev < last).mean() + (prev == last).mean() / 2) * 100
    return s.rolling(window, min_periods=min_n).apply(pr, raw=True)


def adr_abs(adr: pd.Series, anchors=(50, 75, 100, 120, 140)) -> pd.Series:
    """ADR 절대 기준 점수: 50→0 · 75(침체)→25 · 100(중립)→50 · 120(과열)→75 · 140→100, 사이는 직선."""
    return pd.Series(np.interp(adr, list(anchors), [0, 25, 50, 75, 100]), index=adr.index).where(adr.notna())


def components(kospi: pd.Series, usdkrw: pd.Series, breadth: pd.DataFrame, flows: pd.DataFrame,
               vkospi: pd.Series | None = None, hilo: pd.DataFrame | None = None) -> pd.DataFrame:
    """항목별 원래 값 (날짜 = ADR 이 있는 국내 거래일)."""
    b = breadth.groupby("date")[["up", "down"]].sum().sort_index()
    adr = b["up"].rolling(20).sum() / b["down"].rolling(20).sum().clip(lower=1) * 100
    idx = adr.index
    kospi = kospi.dropna().sort_index()
    r = kospi.pct_change()
    c = pd.DataFrame(index=idx)
    c["mom"] = ((kospi / kospi.rolling(125).mean() - 1) * 100).reindex(idx, method="ffill")
    c["adr"] = adr
    if not flows.empty:
        fl = flows.groupby("date")[["foreign", "inst"]].sum().sum(axis=1).sort_index()
        c["flow"] = (fl.rolling(20).sum() / 1e12).reindex(idx)
    else:
        c["flow"] = np.nan
    if vkospi is not None and len(vkospi.dropna()) >= 130:
        c["vol"] = vkospi.dropna().sort_index().reindex(idx, method="ffill")
    else:   # VKOSPI 를 못 받으면 코스피 20일 실현 변동성으로 대신
        c["vol"] = (r.rolling(20).std() * np.sqrt(252) * 100).reindex(idx, method="ffill")
    if hilo is not None and not hilo.empty:
        h = hilo.assign(date=pd.to_datetime(hilo["date"])).set_index("date").sort_index()
        hs, ls = h["high"].rolling(10).sum(), h["low"].rolling(10).sum()
        c["hl"] = (hs / (hs + ls).replace(0, np.nan) * 100).reindex(idx)
    else:
        c["hl"] = np.nan
    c["psy"] = ((r > 0).rolling(10).sum() * 10).reindex(idx, method="ffill")
    c["fx"] = (usdkrw.dropna().sort_index().pct_change(20) * 100).reindex(idx, method="ffill")
    return c


def compute(kospi, usdkrw, breadth, flows, cfg: dict | None = None, vkospi=None, hilo=None) -> dict | None:
    cfg = cfg or {}
    window, min_n = int(cfg.get("window", 750)), int(cfg.get("min_samples", 120))
    if breadth is None or breadth.empty or kospi is None or len(kospi) < 130:
        return None
    breadth = breadth.assign(date=pd.to_datetime(breadth["date"]))
    flows = flows.assign(date=pd.to_datetime(flows["date"])) if flows is not None and not flows.empty else pd.DataFrame()
    raw = components(kospi, usdkrw, breadth, flows, vkospi, hilo)
    vk_ok = vkospi is not None and len(vkospi.dropna()) >= 130
    sc = pd.DataFrame(index=raw.index)
    for k, (_, _, inv) in ITEMS.items():
        p = _pct_rank(raw[k], window, min_n)
        sc[k] = 100 - p if inv else p
    # ADR 은 지난 3년이 약세 편향(평균 88)이라 백분위만 쓰면 과장된다 → 절대 기준(100 = 중립)과 섞는다
    w = float(cfg.get("adr_abs_weight", 0.5))
    sc["adr"] = w * adr_abs(raw["adr"], tuple(cfg.get("adr_anchors", (50, 75, 100, 120, 140)))) + (1 - w) * sc["adr"]
    # 빠진 항목(자료 없음·과거 자료가 아직 덜 쌓임)은 나머지로 평균. 4개 미만이면 계산 안 함
    ok = sc.notna().sum(axis=1) >= 4
    fg = sc.mean(axis=1)[ok].dropna()
    if fg.empty:
        return None
    sc, raw = sc.loc[fg.index], raw.loc[fg.index]
    n = len(fg)
    now = float(fg.iloc[-1])
    ago = lambda k: round(float(fg.iloc[max(0, n - 1 - k)]), 1)
    ks = kospi.reindex(fg.index, method="ffill")
    f = lambda x: None if pd.isna(x) else round(float(x), 2)
    return {
        "date": fg.index[-1].strftime("%Y-%m-%d"),
        "now": round(now, 1), "zone": zone(now),
        "cmp": {"1주 전": ago(5), "1개월 전": ago(21), "3개월 전": ago(63), "1년 전": ago(250)},
        "items": [{"key": k, "name": nm if (k != "vol" or vk_ok) else "변동성",
                   "desc": ds if (k != "vol" or vk_ok) else "코스피 20일 실현 변동성 (높을수록 공포, VKOSPI 대신)", "raw": f(raw[k].iloc[-1]),
                   "score": None if pd.isna(sc[k].iloc[-1]) else round(float(sc[k].iloc[-1])),
                   "zone": None if pd.isna(sc[k].iloc[-1]) else zone(float(sc[k].iloc[-1]))}
                  for k, (nm, ds, _) in ITEMS.items()],
        "hist": {"d": [d.strftime("%Y-%m-%d") for d in fg.index], "v": [round(float(x), 1) for x in fg],
                 "kospi": [f(x) for x in ks]},
        "window": window,
    }
