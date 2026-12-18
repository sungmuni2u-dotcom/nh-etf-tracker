"""N파동 추세 판정 (정보 표시용, 매수·매도 신호 아님).

하락 추세 → 상승 전환: ① 저점이 더 낮아지지 않음 → ② 반등 뒤 눌림이 직전 저점 위에서 멈춤(저점 높아짐) → ③ 반등 고점 종가 돌파
상승 추세 → 하락 전환: ① 고점이 더 높아지지 않음 → ② 반락 뒤 반등이 직전 고점 아래에서 멈춤(고점 낮아짐) → ③ 눌림 저점 종가 이탈
고점·저점(꼭지)은 종가가 직전 꼭지에서 일정 폭(변동성 비례, 하한·상한) 이상 되돌아올 때 확정한다.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def threshold(close: np.ndarray, cfg: dict) -> float:
    """꼭지 인정 폭: 20일 변동성 × 배수, 하한·상한으로 자름 (조용한 ETF는 작게, 거친 ETF는 크게)."""
    r = np.diff(np.log(close[-250:]))
    vol = float(np.nanstd(r) * np.sqrt(20)) if len(r) > 20 else 0.0
    return float(min(cfg.get("trend_th_max", 12), max(cfg.get("trend_th_min", 5), vol * 100 * cfg.get("trend_vol_mult", 1.2))) / 100)


def pivots(c: np.ndarray, th: float) -> tuple[list[tuple[int, str, int]], int, int]:
    """[(꼭지 위치, 'H'|'L', 확정된 날)], 진행 중인 꼭지 위치, 진행 방향(1 오름·-1 내림·0 미정)."""
    out, d, ext = [], 0, 0
    lo = hi = 0
    for i in range(1, len(c)):
        if d == 0:
            if c[i] > c[hi]:
                hi = i
            if c[i] < c[lo]:
                lo = i
            if c[i] >= c[lo] * (1 + th):
                out.append((lo, "L", i)); d, ext = 1, i
                for j in range(lo, i + 1):
                    if c[j] > c[ext]:
                        ext = j
            elif c[i] <= c[hi] * (1 - th):
                out.append((hi, "H", i)); d, ext = -1, i
                for j in range(hi, i + 1):
                    if c[j] < c[ext]:
                        ext = j
        elif d == 1:
            if c[i] > c[ext]:
                ext = i
            elif c[i] <= c[ext] * (1 - th):
                out.append((ext, "H", i)); d, ext = -1, i
        else:
            if c[i] < c[ext]:
                ext = i
            elif c[i] >= c[ext] * (1 + th):
                out.append((ext, "L", i)); d, ext = 1, i
    return out, ext, d


def analyze(close: pd.Series, cfg: dict) -> dict | None:
    """추세 상태 · 확정 판정 이력 · 꼭지. 위치는 close 의 정수 위치."""
    s = close.dropna()
    if len(s) < 120:
        return None
    c = s.to_numpy(dtype=float)
    th = threshold(c, cfg)
    piv, ext, d = pivots(c, th)
    if len(piv) < 2:
        return None
    # 시작 추세: 첫 두 꼭지 방향 (고점 → 저점이면 하락 중)
    state = "down" if piv[0][1] == "H" else "up"
    ref = piv[0][0]          # 하락: 기준 저점① / 상승: 기준 고점①
    events = []
    k = 0
    conf: list[tuple[int, str]] = []
    for i in range(len(c)):
        while k < len(piv) and piv[k][2] <= i:
            conf.append(piv[k][:2]); k += 1
        if not conf:
            continue
        if state == "down":
            lows = [j for j, t in conf if t == "L" and j >= ref]
            if lows:
                l1 = min(lows, key=lambda j: c[j])                       # 이번 하락의 가장 낮은 저점
                hs = [j for j, t in conf if t == "H" and j > l1]
                l2s = [j for j, t in conf if t == "L" and j > l1 and c[j] > c[l1]]
                ph = [j for j, t in conf if t == "H" and j < l1]                  # 하락 중 마지막 고점 (V자 반등 판정용)
                done = False
                if hs and l2s:
                    l2 = l2s[-1]
                    h = max((j for j in hs if j < l2), key=lambda j: c[j], default=None)   # 저점①과 저점② 사이 반등 고점
                    if h is not None and c[i] > c[h]:
                        events.append({"i": i, "type": "상승 전환", "p1": l1, "p2": h, "p3": l2})
                        state, ref, done = "up", l2, True
                if not done and ph and c[i] > c[ph[-1]]:                          # 눌림 없이 하락 중 마지막 고점을 넘음 (V자)
                    events.append({"i": i, "type": "상승 전환", "p1": l1, "p2": ph[-1], "p3": None})
                    state, ref = "up", l1
        else:
            highs = [j for j, t in conf if t == "H" and j >= ref]
            if highs:
                h1 = max(highs, key=lambda j: c[j])
                ls = [j for j, t in conf if t == "L" and j > h1]
                h2s = [j for j, t in conf if t == "H" and j > h1 and c[j] < c[h1]]
                pl = [j for j, t in conf if t == "L" and j < h1]                  # 상승 중 마지막 저점 (역V자 판정용)
                done = False
                if ls and h2s:
                    h2 = h2s[-1]
                    lo = min((j for j in ls if j < h2), key=lambda j: c[j], default=None)
                    if lo is not None and c[i] < c[lo]:
                        events.append({"i": i, "type": "하락 전환", "p1": h1, "p2": lo, "p3": h2})
                        state, ref, done = "down", h2, True
                if not done and pl and c[i] < c[pl[-1]]:                          # 반등 없이 상승 중 마지막 저점을 깸 (역V자)
                    events.append({"i": i, "type": "하락 전환", "p1": h1, "p2": pl[-1], "p3": None})
                    state, ref = "down", h1
    # 현재 단계
    n = len(c) - 1
    lows = [j for j, t, _ in piv if t == "L" and j >= ref]
    highs = [j for j, t, _ in piv if t == "H" and j >= ref]
    if state == "down":
        cand = lows + ([ext] if d == -1 else [])
        l1 = min(cand, key=lambda j: c[j]) if cand else ref
        if d == -1 and ext == l1:
            stage = "하락 지속"
        elif d == -1:
            stage = "대기②"                                      # 반등 뒤 눌림이 저점① 위
        else:
            stage = "대기②" if lows and lows[-1] != l1 and c[lows[-1]] > c[l1] else "대기①"
    else:
        cand = highs + ([ext] if d == 1 else [])
        h1 = max(cand, key=lambda j: c[j]) if cand else ref
        if d == 1 and ext == h1:
            stage = "상승 지속"
        elif d == 1:
            stage = "대기②"
        else:
            stage = "대기②" if highs and highs[-1] != h1 and c[highs[-1]] < c[h1] else "대기①"
    labels = {("down", "대기①"): "하락 멈춤", ("down", "대기②"): "저점 높아짐",
              ("up", "대기①"): "상승 둔화", ("up", "대기②"): "고점 낮아짐"}
    idx = s.index
    last = events[-1] if events else None
    ups = [e for e in events if e["type"] == "상승 전환"]   # 화면에는 하락 → 상승 전환만 표시
    lu = ups[-1] if ups else None
    return {
        "state": state, "stage": stage, "note": labels.get((state, stage)),
        "last": {"type": last["type"], "date": idx[last["i"]].strftime("%Y-%m-%d"), "days": n - last["i"]} if last else None,
        "last_up": {"date": idx[lu["i"]].strftime("%Y-%m-%d"), "days": n - lu["i"]} if lu else None,
        "th": round(th * 100, 1),
        "_piv": [(j, t) for j, t, _ in piv] + ([(ext, "H" if d == 1 else "L")] if d else []),
        "_events": events, "_index": idx, "_ongoing": bool(d),
    }


def public(t: dict | None) -> dict | None:
    """화면 목록용 요약 (꼭지·이력 제외)."""
    if not t:
        return None
    return {k: v for k, v in t.items() if not k.startswith("_")}


def chart(t: dict | None, index: pd.Index, off: int) -> dict | None:
    """개별 차트용: 꼭지·전환 지점(차트 기간 안 위치)."""
    if not t:
        return None
    pos = {d: i for i, d in enumerate(index)}
    m = lambda j: pos.get(t["_index"][j], None)
    piv = [[m(j) - off, tp] for j, tp in t["_piv"] if m(j) is not None and m(j) >= off]
    ev = []
    for e in t["_events"]:
        p = [m(e[k]) if e[k] is not None else None for k in ("i", "p1", "p2", "p3")]
        q = [x for x in p if x is not None]
        if len(q) < 3 or min(q) < off:
            continue
        if e["type"] != "상승 전환":   # 하락 전환은 차트에 그리지 않음
            continue
        ev.append({"type": e["type"], "at": p[0] - off, "pts": [None if x is None else x - off for x in p[1:]]})
    return {"piv": piv, "ev": ev, "ongoing": t["_ongoing"]}
