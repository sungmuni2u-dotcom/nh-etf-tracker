"""기술적 지표와 진입 신호 판정.

진입 기준 (config/settings.yaml 의 signal 항목):
  필수 1. 120일 이격도 <= 110  (넘으면 과열, 진입 금지)
  필수 2. MACD 0선 위
  핵심 ★  0선 위에서 눌림(MACD가 시그널 아래로 내려감) 후 MACD선이 시그널선을 상향 돌파
  보조    20·60일선 위 / RSI 50~65 / 거래대금 5일 평균 > 10일 또는 20일 평균
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def rsi(close: pd.Series, period: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    out = 100 - 100 / (1 + rs)
    out = out.where(avg_loss != 0, 100.0)
    return out.where(avg_gain.notna())


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    ema_fast = close.ewm(span=fast, adjust=False).mean()
    ema_slow = close.ewm(span=slow, adjust=False).mean()
    line = ema_fast - ema_slow
    sig = line.ewm(span=signal, adjust=False).mean()
    return pd.DataFrame({"macd": line, "macd_signal": sig, "macd_hist": line - sig})


def compute(df: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """df: index=date, columns 에 close, value(거래대금) 필요."""
    out = df.copy()
    close = out["close"].astype(float)
    for p in cfg["ma_periods"]:
        out[f"ma{p}"] = close.rolling(p, min_periods=p).mean()
    dma = cfg["disparity_ma"]
    if f"ma{dma}" not in out:
        out[f"ma{dma}"] = close.rolling(dma, min_periods=dma).mean()
    out["disparity20"] = close / out["ma20"] * 100
    out["disparity"] = close / out[f"ma{dma}"] * 100
    out["rsi"] = rsi(close, cfg["rsi_period"])
    out = out.join(macd(close, cfg["macd_fast"], cfg["macd_slow"], cfg["macd_signal"]))
    if "value" in out:
        v = out["value"].astype(float)
        for n in {cfg.get("value_short", 5), *cfg.get("value_compare", [10, 20]), 20, 60}:
            out[f"value_ma{n}"] = v.rolling(n, min_periods=n).mean()
    return out


def _value_up(row, cfg) -> bool:
    """최근 N일 거래대금 평균이 비교 기간(10일·20일) 평균 중 하나라도 넘으면 증가."""
    short = row.get(f"value_ma{cfg.get('value_short', 5)}", np.nan)
    return any(bool(short > row.get(f"value_ma{n}", np.nan)) for n in cfg.get("value_compare", [10, 20]))


def _value_down(row, cfg) -> bool:
    short = row.get(f"value_ma{cfg.get('value_short', 5)}", np.nan)
    return all(bool(short < row.get(f"value_ma{n}", np.nan)) for n in cfg.get("value_compare", [10, 20]))


def _macd_core_cross(ind: pd.DataFrame, i: int, cfg: dict) -> bool:
    """i 번째 날 기준, 0선 위 눌림 후 재돌파가 최근 며칠 안에 있었는지."""
    m, s = ind["macd"].to_numpy(), ind["macd_signal"].to_numpy()
    recent = cfg["macd_cross_recent_days"]
    look = cfg["macd_pullback_days"]
    for j in range(max(1, i - recent + 1), i + 1):
        crossed_up = m[j - 1] <= s[j - 1] and m[j] > s[j]
        if not crossed_up or m[j] <= 0:
            continue
        start = max(0, j - look)
        window_m = m[start:j]
        window_s = s[start:j]
        if len(window_m) == 0:
            continue
        # 눌림: 재돌파 직전 구간에 MACD < 시그널 인 날이 있고, 그 구간 내내 MACD가 0선 위
        below = window_m < window_s
        # 눌림 구간 = 재돌파 직전부터 거꾸로 MACD<시그널 이 이어진 날들
        k = j - 1
        while k >= start and m[k] < s[k]:
            k -= 1
        pullback = m[k + 1:j]
        if below.any() and len(pullback) > 0 and (pullback > 0).all():
            return True
    return False


def judge(ind: pd.DataFrame, cfg: dict) -> dict:
    """마지막 날 기준 진입 판정."""
    if len(ind) < cfg["disparity_ma"] or ind["disparity"].isna().iloc[-1]:
        return {"verdict": "데이터 부족", "level": 0, "reasons": [f"{cfg['disparity_ma']}거래일 이상 시세가 필요"]}
    last = ind.iloc[-1]
    i = len(ind) - 1
    reasons: list[str] = []

    disp = float(last["disparity"])
    macd_above_zero = bool(last["macd"] > 0)
    core_cross = _macd_core_cross(ind, i, cfg)

    aux = {
        "ma": bool(last["close"] > last["ma20"] and last["close"] > last["ma60"]),
        "rsi": bool(cfg["rsi_min"] <= last["rsi"] <= cfg["rsi_max"]),
        "value": _value_up(last, cfg),
    }
    aux_count = sum(aux.values())

    base = {
        "close": float(last["close"]),
        "disparity": round(disp, 1),
        "disparity20": round(float(last["disparity20"]), 1),
        "rsi": round(float(last["rsi"]), 1),
        "macd": round(float(last["macd"]), 4),
        "macd_signal": round(float(last["macd_signal"]), 4),
        "macd_above_zero": macd_above_zero,
        "macd_core_cross": core_cross,
        "aux": aux,
        "aux_count": aux_count,
        "ma_order": "정배열" if last["ma5"] > last["ma20"] > last["ma60"] > last[f"ma{cfg['disparity_ma']}"] else "혼조",
    }

    if disp > cfg["disparity_max"]:
        reasons.append(f"120일 이격도 {disp:.1f} > {cfg['disparity_max']} (과열)")
        return {**base, "verdict": "과열·눌림 대기", "level": 1, "reasons": reasons}
    if not macd_above_zero:
        reasons.append("MACD 0선 아래")
        return {**base, "verdict": "관찰", "level": 0, "reasons": reasons}
    if core_cross and aux_count >= cfg["aux_min_for_core"]:
        reasons.append("0선 위 눌림 후 MACD 시그널 상향 돌파")
        verdict, level = "핵심 진입 신호", 4
    elif aux_count >= cfg["aux_min_for_review"]:
        verdict, level = "진입 검토", 3
    else:
        verdict, level = "관찰", 0
    if disp > cfg["disparity_warn"]:
        reasons.append(f"120일 이격도 {disp:.1f} (과열 근접)")

    # 이탈 신호: 20일선 이탈, MACD 데드크로스, 거래대금 감소 중 2개 이상
    prev = ind.iloc[-2]
    exit_flags = [
        bool(last["close"] < last["ma20"]),
        bool(prev["macd"] >= prev["macd_signal"] and last["macd"] < last["macd_signal"]),
        _value_down(last, cfg),
    ]
    caution = sum(exit_flags) >= 2
    if caution and level < 4:
        verdict, level = "주의(이탈 신호)", 0
        reasons.append("20일선 이탈 · MACD 하향 · 거래대금 감소 중 2개 이상")
    return {**base, "verdict": verdict, "level": level, "reasons": reasons}


def core_signal_dates(ind: pd.DataFrame, cfg: dict) -> list[int]:
    """백테스트용: 핵심 진입 신호가 '처음' 나온 날의 위치 목록."""
    out = []
    m, s = ind["macd"].to_numpy(), ind["macd_signal"].to_numpy()
    for i in range(cfg["disparity_ma"], len(ind)):
        row = ind.iloc[i]
        if not (row["disparity"] <= cfg["disparity_max"] and row["macd"] > 0):
            continue
        if not (m[i - 1] <= s[i - 1] and m[i] > s[i]):
            continue
        if not _macd_core_cross(ind.iloc[: i + 1], i, {**cfg, "macd_cross_recent_days": 1}):
            continue
        aux = sum([
            row["close"] > row["ma20"] and row["close"] > row["ma60"],
            cfg["rsi_min"] <= row["rsi"] <= cfg["rsi_max"],
            _value_up(row, cfg),
        ])
        if aux >= cfg["aux_min_for_core"]:
            out.append(i)
    return out
