"""One Pick (기술적 신호 맨 위 카드): 3개월 안에 +20%에 닿을 확률이 과거 자료에서 가장 높았던 규칙.

조건(이평 정배열 · 종가 20일선 위 · RSI·이격도 과열 아님)을 통과한 ETF 중 최근 60일 변동성 1위 1종목.
12.19 사용자 요청으로 추가 (50가지 규칙 비교: 고르는 법 5 × 사는 때 5 × 손절 2 중 1위).
정보 제공용이며 매수·매도 권유가 아니다. 국내 자료 날짜나 설정이 바뀔 때만 다시 계산한다.
"""
from __future__ import annotations

import hashlib
import json
import logging

import numpy as np
import pandas as pd

from .config import CACHE, HISTORY

log = logging.getLogger(__name__)
FILE = HISTORY / "onepick.json"
BIG = 10 ** 9


def _regime(dates: list[str], kb_above: np.ndarray, r: dict) -> np.ndarray:
    """사이트 '시장 국면'(6개 기준)을 과거 날짜마다 다시 계산. 미국 자료는 한국 날짜의 전날 값만 쓴다."""
    g = pd.read_csv(CACHE / "global_long.csv.gz")
    gp = g.pivot_table(index="date", columns="symbol", values="close", aggfunc="last").sort_index()

    def us(sym, f):
        if sym not in gp:
            return np.full(len(dates), np.nan)
        s = f(gp[sym].dropna())
        return s.reindex(sorted(set(s.index) | set(dates))).ffill().shift(1).reindex(dates).to_numpy(dtype=float)

    fx = us("KRW=X", lambda s: (s / s.shift(20) - 1) * 100)
    rt = us("^TNX", lambda s: (s - s.shift(20)) * 100)
    vx = us("^VIX", lambda s: s)
    sp = us("^GSPC", lambda s: (s > s.rolling(60).mean()).astype(float))
    try:
        fl = pd.read_csv(CACHE / "flows.csv.gz", usecols=["date", "foreign"])
        fr = fl.groupby("date").foreign.sum().rolling(20).sum().reindex(dates).to_numpy(dtype=float)
    except Exception:  # noqa: BLE001
        fr = np.full(len(dates), np.nan)
    fxp, bp = r["usdkrw_20d_change_pct"], r["us10y_20d_change_bp"]
    with np.errstate(invalid="ignore"):
        sc = (np.where(fx > fxp, -1, np.where(fx < -fxp, 1, 0)) + np.where(rt > bp, -1, np.where(rt < -bp, 1, 0))
              + np.where(vx >= r["vix_high"], -1, np.where(vx <= r["vix_low"], 1, 0)) + np.where(sp == 1, 1, -1)
              + np.where(kb_above, 1, -1) + np.where(np.isnan(fr), 0, np.where(fr > 0, 1, -1)))
    return np.where(sc >= r["attack_score"], "공격", np.where(sc <= r["defend_score"], "방어", "중립"))


def _calc(cfg: dict, etfs: list[dict]) -> dict:
    o, sg = cfg["onepick"], cfg["signal"]
    meta = {e["code"]: e for e in etfs}
    df = pd.read_csv(CACHE / "etf_prices.csv.gz", dtype={"code": str}, usecols=["date", "code", "close"])
    px = df[df.code.isin(set(meta) | {"069500"})].pivot_table(index="date", columns="code", values="close", aggfunc="last").sort_index()
    codes = [c for c in px.columns if c in meta]
    X = px[codes]
    dates = [str(d) for d in px.index]
    N, P = len(dates), X.to_numpy(dtype=float)

    def ma(n):
        return X.rolling(n, min_periods=n).mean().to_numpy(dtype=float)

    ms, mm, ml = (ma(n) for n in o["ma"])
    md = ma(sg["disparity_ma"])
    per = sg.get("rsi_period", 14)
    dl = X.diff()
    up = dl.clip(lower=0).ewm(alpha=1 / per, min_periods=per, adjust=False).mean()
    dn = (-dl.clip(upper=0)).ewm(alpha=1 / per, min_periods=per, adjust=False).mean()
    rsi = (100 - 100 / (1 + up / dn)).to_numpy(dtype=float)
    vol = ((X / X.shift(1) - 1).rolling(o["vol_days"], min_periods=o["vol_days"]).std() * np.sqrt(252) * 100).to_numpy(dtype=float)
    ret60 = ((X / X.shift(60) - 1) * 100).to_numpy(dtype=float)
    with np.errstate(invalid="ignore", divide="ignore"):
        disp = P / md * 100
        c_arr = (ms > mm) & (mm > ml)
        c_up = P > ms
        c_rsi = rsi < o["rsi_max"]
        c_disp = disp < o["disp_max"]
        ok = c_arr & c_up & c_rsi & c_disp & ~np.isnan(vol)
    pick = np.where(ok.any(axis=1), np.where(ok, vol, -np.inf).argmax(axis=1), -1)

    # 과거 검증: 매 거래일을 시작일로 3개월(63거래일) 안에서, 조건이 처음 맞는 날 다음 날 종가에 샀다고 가정
    H, tp = o["days"], o["target"] / 100
    kb = (px["069500"] > px["069500"].rolling(60).mean()).to_numpy() if "069500" in px else np.zeros(N, bool)
    reg = _regime(dates, kb, cfg["regime"])
    start = next((i for i, t in enumerate(dates) if t >= o["backtest_from"]), N)
    last = N - H - 2
    nxt = np.full(N + 1, N)
    for j in range(N - 1, -1, -1):
        nxt[j] = j if pick[j] >= 0 else nxt[j + 1]

    def run(sl):
        rows = []
        for i in range(start, last):
            end, j = i + H, nxt[i]
            if j > end - 6:                       # 기간 안에 조건이 안 맞으면 사지 않음 (수익 0)
                rows.append((i, False, 0.0))
                continue
            c = pick[j]
            e = P[j + 1, c]
            path = P[j + 2:end + 1, c] / e - 1
            path = path[~np.isnan(path)]
            if np.isnan(e) or not len(path):
                rows.append((i, False, 0.0))
                continue
            hit = np.flatnonzero(path >= tp)
            th = hit[0] if len(hit) else BIG
            stop = np.flatnonzero(path <= sl) if sl is not None else np.array([], int)
            ts = stop[0] if len(stop) else BIG
            rows.append((i, True, float(path[th])) if th < ts else (i, False, float(path[ts] if ts < BIG else path[-1])))
        return rows

    def stat(rows, want=None):
        r = [x for x in rows if want is None or reg[x[0]] == want]
        if not r:
            return None
        rr = np.array([x[2] for x in r])
        return {"hit": round(float(np.mean([x[1] for x in r])) * 100, 1), "loss": round(float((rr < 0).mean()) * 100, 1),
                "mean": round(float(rr.mean()) * 100, 1), "worst": round(float(rr.min()) * 100, 1), "n": len(r)}

    stats = {"from": dates[start] if start < N else None, "to": dates[last - 1] if last > start else None, "windows": max(last - start, 0)}
    for key, sl in (("nostop", None), ("stop", o["stop"] / 100)):
        rows = run(sl)
        stats[key] = {"all": stat(rows), **{g: stat(rows, g) for g in ("공격", "중립", "방어")}}

    i = N - 1

    def row(c):
        return {"code": codes[c], "name": meta[codes[c]]["name"], "region": meta[codes[c]].get("region"),
                "vol": round(float(vol[i, c]), 1), "rsi": round(float(rsi[i, c])), "disp": round(float(disp[i, c]), 1),
                "ret60": None if np.isnan(ret60[i, c]) else round(float(ret60[i, c]), 1)}

    cands = sorted(np.flatnonzero(ok[i]), key=lambda c: -vol[i, c])
    have = ~np.isnan(vol[i]) & ~np.isnan(ml[i])
    counts = {"total": int(have.sum()), "arr": int((c_arr[i] & have).sum()), "up": int((c_up[i] & have).sum()),
              "rsi": int((c_rsi[i] & have).sum()), "disp": int((c_disp[i] & have).sum())}
    # 다음 후보: 정배열(오르는 흐름)은 맞고 짧은 조건(20일선 · RSI · 이격도) 하나만 모자란 ETF
    near = []
    for c in np.flatnonzero(have & c_arr[i] & ~ok[i]):
        miss = [m for m, bad in (("종가가 20일선 아래", not c_up[i, c]), (f"RSI {rsi[i, c]:.0f} ({o['rsi_max']} 이상)", not c_rsi[i, c]),
                                 (f"이격도 {disp[i, c]:.0f} ({o['disp_max']} 이상 · 과열)", not c_disp[i, c])) if bad]
        if len(miss) == 1:
            near.append({**row(c), "miss": miss[0]})
    near.sort(key=lambda x: -x["vol"])
    return {"asof": dates[-1], "pick": row(cands[0]) if cands else None, "cands": [row(c) for c in cands[:5]],
            "n_cands": len(cands), "counts": counts, "near": near[:5], "regime_hist": str(reg[-1]), "stats": stats}


def build(cfg: dict, etfs: list[dict], kr_asof: str | None) -> dict:
    """국내 자료 날짜·설정·추적 ETF가 그대로면 저장된 결과를 쓰고, 바뀌었으면 다시 계산한다."""
    if not cfg.get("onepick") or not etfs:
        return {}
    key = hashlib.md5(json.dumps([cfg["onepick"], cfg["regime"], cfg["signal"].get("disparity_ma"), cfg["signal"].get("rsi_period"),
                                  sorted(e["code"] for e in etfs)], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]
    try:
        old = json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {}
    except Exception:  # noqa: BLE001
        old = {}
    if old.get("key") == key and old.get("kr_asof") == kr_asof:
        return old
    try:
        out = {**_calc(cfg, etfs), "key": key, "kr_asof": kr_asof}
    except Exception:  # noqa: BLE001
        log.exception("One Pick 계산 실패")
        return old
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out
