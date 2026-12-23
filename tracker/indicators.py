"""기술적 지표와 진입 · 이탈 신호 판정.

신호는 각각 따로 판단한다 (config/settings.yaml 의 signal 항목).
  진입 ① MACD    : MACD가 0선 위, 0선 위에서 눌림(MACD < 시그널) 후 MACD선이 시그널선을 상향 돌파
  진입 ② 이격도  : 100일 이격도가 111 아래에서 움직이다가 112 이상으로 확산
  진입 ④ RSI 과매도: RSI 30 이하 → 매수 검토
                    하락 후 다시 30 이하로 내려왔지만 RSI가 전저점보다 높음(주가는 전저점 아래) → 상승 다이버전스 = 진입 신호
  이탈 ③ RSI 과매수: RSI 70 이상 → 매도 검토
                    눌림 후 다시 70을 넘었지만 RSI가 전고점을 넘지 못함(주가는 전고점 위) → 하락 다이버전스 = 이탈 신호
  진입 ⑤ 신고가 직전: 최근 25일 250일 신고가 없음 + 종가가 250일 고점 -3% 이내 + 60일선 25일 이상 연속 상승 (조건이 처음 갖춰진 날)
  진입 ⑥ 첫 250일 신고가: 최근 25일 신고가 없다가 오늘 처음 250일 신고가 + 60일선 25일 이상 연속 상승
  참고 (판정에 쓰지 않음): 정배열(20 > 60 > 120일선), 거래대금 5일 평균 > 10일 또는 20일 평균
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import trend as trendmod

ENTRY = {"macd": "① MACD 눌림 후 돌파", "disparity": "② 이격도 확산", "rsi_bull_div": "④ RSI 상승 다이버전스",
         "high_near": "⑤ 신고가 직전", "high_first": "⑥ 첫 250일 신고가"}
EXIT = {"rsi_bear_div": "③ RSI 하락 다이버전스"}
SIGNAL_NAMES = {**ENTRY, **EXIT}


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
    for p in sorted({*cfg["ma_periods"], 20, 60, cfg["disparity_ma"], *cfg.get("chart_ma", []), cfg.get("trend_ma", 75)}):
        out[f"ma{p}"] = close.rolling(p, min_periods=p).mean()
    out["disparity20"] = close / out["ma20"] * 100
    out["disparity"] = close / out[f"ma{cfg['disparity_ma']}"] * 100
    out["rsi"] = rsi(close, cfg["rsi_period"])
    lv = disparity_levels(out, cfg)
    out["disp_level"], out["disp_level_n"], out["disp_level_auto"] = lv["level"], lv["n"], lv["auto"]
    out["disp_sup"], out["disp_sup_n"], out["disp_sup_auto"] = lv["sup"], lv["sup_n"], lv["sup_auto"]
    hd = cfg.get("high_days", 250)
    out["high250"] = close.rolling(hd, min_periods=hd).max()                # 250일 최고 종가 (오늘 포함)
    out["high_gap"] = (close / out["high250"] - 1) * 100                    # 250일 고점 대비 %
    out["gap_chg"] = out["high_gap"] - out["high_gap"].shift(cfg.get("phase_gap_days", 20))  # +면 괴리 축소(수렴)
    tm = out[f"ma{cfg.get('trend_ma', 75)}"]
    up = (tm > tm.shift(1)).astype(int)
    out["trend_days"] = up.groupby((up == 0).cumsum()).cumsum()          # 추세 이평선(trend_ma) 연속 상승 일수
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


# ───────────────────────── 신호별 발생일 ─────────────────────────

def _macd_events(ind: pd.DataFrame, cfg: dict) -> np.ndarray:
    """① 0선 위 눌림 후 시그널 상향 돌파가 일어난 날."""
    m, s = ind["macd"].to_numpy(), ind["macd_signal"].to_numpy()
    look = cfg["macd_pullback_days"]
    ev = np.zeros(len(m), dtype=bool)
    for j in range(1, len(m)):
        if not (m[j - 1] <= s[j - 1] and m[j] > s[j] and m[j] > 0):
            continue
        k = j - 1
        while k >= max(0, j - look) and m[k] < s[k]:
            k -= 1
        pullback = m[k + 1:j]
        # 눌림 구간이 있고, 그 동안 MACD가 계속 0선 위
        ev[j] = len(pullback) > 0 and bool((pullback > 0).all())
    return ev


def _cluster_level(peaks: list[float], cfg: dict) -> tuple[float | None, int]:
    """고점들 중 폭 disparity_cluster_width 안에 가장 많이 몰린 묶음의 평균과 개수."""
    w, need = cfg.get("disparity_cluster_width", 3), cfg.get("disparity_cluster_min", 3)
    pk = np.asarray(peaks)
    best_n, best = 0, None
    for x in pk:
        m = pk[(pk >= x) & (pk <= x + w)]
        if len(m) > best_n or (len(m) == best_n and best is not None and m.mean() < best.mean()):
            best_n, best = len(m), m
    if best_n < need:
        return None, best_n
    return round(float(best.mean()), 1), best_n


def _levels(d: np.ndarray, lo: float, hi: float, default: float, cfg: dict):
    lv = np.full(len(d), default)
    cnt = np.zeros(len(d), dtype=int)
    auto = np.zeros(len(d), dtype=bool)
    w = cfg.get("disparity_peak_window", 5)
    confirm = {}                                  # 고점이 확인되는 날(고점 + w일) → 고점 값
    for k in range(w, len(d) - w):
        x = d[k]
        if np.isnan(x) or not (lo <= x <= hi):
            continue
        win = d[k - w:k + w + 1]
        if not np.isnan(win).any() and win.max() == x and (win == x).sum() == 1:
            confirm[k + w] = x
    peaks: list[float] = []
    cur, cur_n, is_auto = default, 0, False
    for j in range(len(d)):
        if j in confirm:
            peaks.append(confirm[j])
            v, n = _cluster_level(peaks, cfg)
            cur, cur_n, is_auto = (v, n, True) if v is not None else (default, n, False)
        lv[j], cnt[j], auto[j] = cur, cur_n, is_auto
    return lv, cnt, auto


def disparity_levels(ind: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """날짜별 ETF 저항 이격도(level · 고점이 몰린 값)와 지지 이격도(sup · 저점이 몰린 값), 근거 개수(n).
    그날까지 확인된 고점·저점만 쓴다. 지지는 100 기준으로 뒤집어 저항과 똑같은 방법으로 찾는다."""
    d = ind["disparity"].to_numpy().astype(float)
    default = float(cfg["disparity_break"])
    sdef = float(cfg.get("disparity_support_default", 200 - default))
    if not cfg.get("disparity_auto", False):
        z = np.zeros(len(d), dtype=int)
        return pd.DataFrame({"level": np.full(len(d), default), "n": z, "auto": z.astype(bool),
                             "sup": np.full(len(d), sdef), "sup_n": z, "sup_auto": z.astype(bool)}, index=ind.index)
    lo, hi = cfg.get("disparity_peak_range", [104, 120])
    lv, cnt, auto = _levels(d, lo, hi, default, cfg)
    tlo, thi = cfg.get("disparity_trough_range", [200 - hi, 200 - lo])
    sv, scnt, sauto = _levels(200 - d, 200 - thi, 200 - tlo, 200 - sdef, cfg)
    return pd.DataFrame({"level": lv, "n": cnt, "auto": auto, "sup": np.round(200 - sv, 1), "sup_n": scnt, "sup_auto": sauto},
                        index=ind.index)


def _disparity_events(ind: pd.DataFrame, cfg: dict) -> np.ndarray:
    """② 이격도가 (ETF별 저항값 - band) 아래에서 움직이다가 저항값 이상으로 올라선 날."""
    d = ind["disparity"].to_numpy()
    levels = ind["disp_level"].to_numpy() if "disp_level" in ind else np.full(len(d), float(cfg["disparity_break"]))
    band = cfg.get("disparity_band", cfg["disparity_break"] - cfg["disparity_base"])
    n = cfg["disparity_base_days"]
    near = cfg.get("disparity_approach_days", 3)
    ev = np.zeros(len(d), dtype=bool)
    for j in range(n + 1, len(d)):
        brk = levels[j]
        base = brk - band
        if np.isnan(d[j]) or not (d[j] >= brk and d[j - 1] < brk):
            continue
        before = d[j - n:j]
        if np.isnan(before).any():
            continue
        # 직전 며칠은 base~break 사이로 다가와도 되고, 그 전은 base 아래
        ev[j] = bool((before[:-near] < base).all() and (before[-near:] < brk).all())
    return ev


def _episodes(r: np.ndarray, enter, leave) -> np.ndarray:
    """과매수/과매도 구간 번호. enter 조건으로 들어가고 leave 조건이 되면 끝난다. 구간 밖은 -1."""
    lab = np.full(len(r), -1)
    cur, inside = -1, False
    for i, x in enumerate(r):
        if np.isnan(x):
            inside = False
            continue
        if not inside and enter(x):
            inside, cur = True, cur + 1
        elif inside and leave(x):
            inside = False
        if inside:
            lab[i] = cur
    return lab


def _divergence_events(ind: pd.DataFrame, cfg: dict, bull: bool, lines: list | None = None) -> np.ndarray:
    """④ 상승 다이버전스(bull) / ③ 하락 다이버전스.

    상승: RSI 과매도(rsi_oversold 이하) 구간이 다시 왔을 때, 이번 구간 RSI 저점 > 이전 구간들 RSI 저점 이고 주가 저점 <= 이전 주가 저점.
    하락: RSI 과매수(rsi_overbought 이상) 구간이 다시 왔을 때, 이번 구간 RSI 고점 < 이전 구간들 RSI 고점 이고 주가 고점 >= 이전 주가 고점.
    이전 구간들 = 최근 rsi_div_lookback 거래일 안에 시작한 과매수(과매도) 구간.
    직전 구간과 이번 구간 사이에 RSI가 반등(rsi_reset_low 이상) / 눌림(rsi_reset_high 이하)으로 구간이 끊겨 있어야 한다.
    """
    r = ind["rsi"].to_numpy()
    c = ind["close"].to_numpy()
    lb = cfg["rsi_div_lookback"]
    if bull:
        lab = _episodes(r, lambda x: x <= cfg["rsi_oversold"], lambda x: x >= cfg["rsi_reset_low"])
    else:
        lab = _episodes(r, lambda x: x >= cfg["rsi_overbought"], lambda x: x <= cfg["rsi_reset_high"])
    ev = np.zeros(len(r), dtype=bool)
    starts = {}
    for i, e in enumerate(lab):
        if e >= 0 and e not in starts:
            starts[e] = i
    fired = set()
    for j, e in enumerate(lab):
        if e < 1 or e in fired:
            continue
        # 이번 구간도 실제로 30 이하(70 이상)인 날에만 판단
        if bull and not r[j] <= cfg["rsi_oversold"]:
            continue
        if not bull and not r[j] >= cfg["rsi_overbought"]:
            continue
        # 전고점(전저점): 최근 lookback 안에 시작한 이전 구간 전체에서 찾는다.
        # 눌림 기준이 과매수선 바로 아래(70/71)라 RSI가 선 근처에서 들락거리면 구간이 잘게 나뉘기 때문.
        prev_ids = [k for k in range(e) if k in starts and starts[k] >= j - lb]
        if not prev_ids:
            continue
        prev = np.isin(lab, prev_ids)
        cur = (lab == e) & (np.arange(len(r)) <= j)
        if bull:
            ok = r[cur].min() > r[prev].min() and c[cur].min() <= c[prev].min()
        else:
            ok = r[cur].max() < r[prev].max() and c[cur].max() >= c[prev].max()
        if ok:
            ev[j] = True
            fired.add(e)   # 한 구간에서 한 번만
            if lines is not None:
                # 차트 추세선: 이전 구간의 RSI 고점(저점) → 이번 구간 RSI 고점(저점), 주가도 같은 방식
                pick = np.argmin if bull else np.argmax
                pi, ci = np.flatnonzero(prev), np.flatnonzero(cur)
                lines.append({
                    "type": "bull" if bull else "bear", "at": int(j),
                    "rsi": [int(pi[pick(r[pi])]), int(ci[pick(r[ci])])],
                    "price": [int(pi[pick(c[pi])]), int(ci[pick(c[ci])])],
                })
    return ev


def _pivots(x: np.ndarray, w: int, high: bool) -> list[int]:
    out = []
    for k in range(w, len(x) - w):
        win = x[k - w:k + w + 1]
        if np.isnan(win).any():
            continue
        v = win.max() if high else win.min()
        if x[k] == v and (win == v).sum() == 1:
            out.append(k)
    return out


def _clear_line(x: np.ndarray, i: int, j: int, high: bool, eps: float) -> bool:
    """두 점을 잇는 추세선이 사이의 지표선을 뚫고 지나가지 않는지.

    하락(고점끼리)은 사이 지표값이 선 아래, 상승(저점끼리)은 선 위에 있어야 한다 (eps 만큼 허용).
    """
    if j - i < 2:
        return True
    k = np.arange(i + 1, j)
    line = x[i] + (x[j] - x[i]) * (k - i) / (j - i)
    seg = x[i + 1:j]
    ok = ~np.isnan(seg)
    return bool((seg[ok] <= line[ok] + eps).all() if high else (seg[ok] >= line[ok] - eps).all())


def swing_divergences(ind: pd.DataFrame, cfg: dict) -> list[dict]:
    """차트용 다이버전스 추세선 (RSI · 이격도 · MACD). 긴 구간의 주가 고점·저점끼리 비교한다.

    하락(bear): 과매수에서 생긴 주가 고점 a 이후 lookback 안의 주가 고점 b 가 a 이상(허용오차 포함)인데
                지표 고점은 a보다 margin 이상 낮다 → a 와 조건을 만족하는 마지막 b 를 잇는다.
    상승(bull): 과매도에서 생긴 주가 저점 a 이후 주가 저점 b 가 a 이하인데 지표 저점은 margin 이상 높다.
    지표 값은 주가 고점(저점) 앞뒤 3일 안의 최고(최저) 지표값.
    지표 추세선이 사이의 지표선을 뚫고 지나가면(저점 아래·고점 위를 통과) 그 b 는 쓰지 않는다.
    """
    c = ind["close"].to_numpy()
    w = cfg.get("div_pivot_window", 5)
    lb = cfg.get("div_lookback", 120)
    tol = cfg.get("div_price_tol_pct", 1) / 100
    lvl = ind["disp_level"].to_numpy() if "disp_level" in ind else np.full(len(c), float(cfg["disparity_break"]))
    mmin = cfg.get("div_macd_min_pct", 1) / 100      # MACD 기준점이 종가의 이 비율 이상 0선에서 떨어져 있어야
    specs = {
        "rsi": (ind["rsi"].to_numpy(), cfg.get("div_rsi_margin", 3),
                lambda i, v: v >= cfg["rsi_overbought"], lambda i, v: v <= cfg["rsi_oversold"]),
        "disp": (ind["disparity"].to_numpy(), cfg.get("div_disp_margin", 2),
                 lambda i, v: v >= lvl[i], lambda i, v: v <= cfg.get("div_disp_low", 90)),
        # MACD 는 가격 단위라 고정 기준이 없다: 하락은 0선 위 고점, 상승은 0선 아래 저점에서 시작하고
        # 차이는 기준점 값의 div_macd_margin_pct(%) 이상이어야 한다
        "macd": (ind["macd"].to_numpy(), lambda v: abs(v) * cfg.get("div_macd_margin_pct", 15) / 100,
                 lambda i, v: v > c[i] * mmin, lambda i, v: v < -c[i] * mmin),
    }
    out = []
    for high in (True, False):
        piv = _pivots(c, w, high)
        for name, (x, margin, hot, cold) in specs.items():
            def ext(k):                       # 주가 고점(저점) 근처 지표의 고점(저점) 위치
                lo, hi = max(0, k - 3), min(len(x), k + 4)
                seg = x[lo:hi]
                if np.isnan(seg).all():
                    return k
                return lo + int(np.nanargmax(seg) if high else np.nanargmin(seg))
            used_until = -1
            for ai, a in enumerate(piv):
                if a <= used_until:
                    continue
                ia = ext(a)
                if np.isnan(x[ia]) or not (hot(ia, x[ia]) if high else cold(ia, x[ia])):
                    continue
                mg = margin(x[ia]) if callable(margin) else margin
                last = None
                for b in piv[ai + 1:]:
                    if b - a > lb:
                        break
                    ib = ext(b)
                    if np.isnan(x[ib]):
                        continue
                    if (high and c[b] >= c[a] * (1 - tol) and x[ib] <= x[ia] - mg
                            or not high and c[b] <= c[a] * (1 + tol) and x[ib] >= x[ia] + mg) \
                            and _clear_line(x, ia, ib, high, mg * 0.1):
                        last = (b, ib)
                    # 지표가 기준점을 넘어서면(하락 다이버전스가 깨지면) 그 뒤는 보지 않는다
                    if high and x[ib] > x[ia]:
                        break
                    if not high and x[ib] < x[ia]:
                        break
                if last:
                    b, ib = last
                    out.append({"type": "bear" if high else "bull", "ind": name,
                                "price": [int(a), int(b)], "pt": [int(ia), int(ib)], "at": int(b + w)})
                    used_until = b
    return sorted(out, key=lambda d: d["price"][0])


def divergence_lines(ind: pd.DataFrame, cfg: dict) -> list[dict]:
    """③·④ 다이버전스가 확인된 구간의 추세선 양 끝 위치 (RSI 와 주가 각각)."""
    out: list[dict] = []
    _divergence_events(ind, cfg, bull=True, lines=out)
    _divergence_events(ind, cfg, bull=False, lines=out)
    return sorted(out, key=lambda d: d["at"])


def _high_flags(ind: pd.DataFrame, cfg: dict):
    """신고가 관련 상태: (오늘 250일 신고가, 최근 25일 안에 신고가 있었음, 고점 근처, 추세 이평선 상승)."""
    c, hi = ind["close"], ind["high250"]
    is_new = (c >= hi) & hi.notna()
    q = cfg.get("high_quiet_days", 25)
    recent = is_new.shift(1, fill_value=False).astype(int).rolling(q, min_periods=1).max().astype(bool)
    near = c >= hi * (1 - cfg.get("high_near_pct", 3) / 100)
    trend = ind["trend_days"] >= cfg.get("trend_ma_days", 25)
    return is_new, recent, near, trend


def _high_near_events(ind: pd.DataFrame, cfg: dict) -> np.ndarray:
    """⑤ 조건(!B and C and D)이 새로 갖춰진 날."""
    is_new, recent, near, trend = _high_flags(ind, cfg)
    st = (~recent & near & trend & ind["high250"].notna()).to_numpy()
    prev = np.r_[False, st[:-1]]
    return st & ~prev


def _high_first_events(ind: pd.DataFrame, cfg: dict) -> np.ndarray:
    """⑥ 최근 25일간 없던 250일 신고가가 오늘 처음 + 추세 이평선 상승."""
    is_new, recent, near, trend = _high_flags(ind, cfg)
    return (is_new & ~recent & trend).to_numpy()


def high_runs(ind: pd.DataFrame, cfg: dict) -> list[dict]:
    """250일 신고가 돌파 구간: 첫 신고가(최근 25일간 신고가 없던 뒤)부터, 25일 안에 이어진 신고가 갱신이 끝나는 날까지."""
    is_new, recent, near, trend = _high_flags(ind, cfg)
    new = np.flatnonzero(is_new.to_numpy())
    q = cfg.get("high_quiet_days", 25)
    out, start, last = [], None, None
    for i in new:
        if start is None or i - last > q:
            if start is not None:
                out.append({"from": int(start), "to": int(last)})
            start = i
        last = i
    if start is not None:
        out.append({"from": int(start), "to": int(last)})
    return out


def high_traps(ind: pd.DataFrame, cfg: dict) -> list[dict]:
    """첫 250일 신고가 뒤 high_trap_days 안에 돌파 전 고점의 -near% 아래로 밀린 경우 (차트 표시용)."""
    is_new, recent, near, trend = _high_flags(ind, cfg)
    first = np.flatnonzero((is_new & ~recent).to_numpy())
    c, hi = ind["close"].to_numpy(), ind["high250"].to_numpy()
    n, k = cfg.get("high_trap_days", 10), 1 - cfg.get("high_near_pct", 3) / 100
    out = []
    for i in first:
        if i < 1 or np.isnan(hi[i - 1]):
            continue
        lvl = hi[i - 1] * k
        w = np.flatnonzero(c[i + 1:i + 1 + n] < lvl)
        if len(w):
            out.append({"from": int(i), "to": int(i + 1 + w[0]), "level": float(hi[i - 1])})
    return out


def events(ind: pd.DataFrame, cfg: dict) -> dict[str, np.ndarray]:
    return {
        "macd": _macd_events(ind, cfg),
        "disparity": _disparity_events(ind, cfg),
        "rsi_bull_div": _divergence_events(ind, cfg, bull=True),
        "rsi_bear_div": _divergence_events(ind, cfg, bull=False),
        "high_near": _high_near_events(ind, cfg),
        "high_first": _high_first_events(ind, cfg),
    }


# ───────────────────────── 판정 ─────────────────────────

def base_days(close: pd.Series, band_pct: float = 12) -> int:
    """오늘부터 거꾸로, 최고·최저 차이가 band_pct % 안에 머문 연속 거래일 수(횡보 기간)."""
    c = close.dropna().to_numpy()
    if not len(c):
        return 0
    lo = hi = c[-1]
    n = 0
    for x in c[::-1]:
        lo, hi = min(lo, x), max(hi, x)
        if (hi / lo - 1) * 100 > band_pct:
            break
        n += 1
    return n


def phase(ind: pd.DataFrame, cfg: dict) -> dict:
    """250일 고점과의 괴리로 본 국면: 하락 / 반등 / 횡보 / 수렴 / 신고가권 (정보 표시용)."""
    g = ind["high_gap"]
    if g.isna().iloc[-1]:
        return {"phase": None, "gap_chg": None, "base_days": None}
    hd = cfg.get("phase_high_days", 20)
    th = cfg.get("phase_gap_chg", 3)
    chg = ind["gap_chg"].iloc[-1]
    chg = None if pd.isna(chg) else float(chg)
    bd = base_days(ind["close"], cfg.get("base_band_pct", 12))
    if (g.iloc[-hd:] >= -0.01).any():
        ph = "신고가권"
    elif chg is not None and chg <= -th:
        ph = "하락"
    elif bd >= cfg.get("base_min_days", 40):
        ph = "수렴"      # 충분히 오래 횡보 → 시간이 지나며 250일 고점이 내려와 괴리가 줄어드는 구간
    elif chg is not None and chg >= th:
        ph = "반등"      # 괴리는 줄었지만 횡보(바닥 다지기) 기간이 짧음
    else:
        ph = "횡보"
    return {"phase": ph, "gap_chg": None if chg is None else round(chg, 1), "base_days": bd}


def judge(ind: pd.DataFrame, cfg: dict) -> dict:
    """마지막 날 기준 판정. 각 신호는 최근 며칠(signal_recent_days) 안에 났으면 켜져 있는 것으로 본다."""
    if len(ind) < cfg["disparity_ma"] or ind["disparity"].isna().iloc[-1]:
        return {"verdict": "데이터 부족", "level": 0, "signals": [], "reasons": [f"{cfg['disparity_ma']}거래일 이상 시세가 필요"]}
    last = ind.iloc[-1]
    recent = cfg["signal_recent_days"]
    ev = events(ind, cfg)
    on = {k: bool(v[-recent:].any()) for k, v in ev.items()}
    r = float(last["rsi"])
    oversold = r <= cfg["rsi_oversold"]
    overbought = r >= cfg["rsi_overbought"]

    entry = [ENTRY[k] for k in ENTRY if on[k]]
    exits = [EXIT[k] for k in EXIT if on[k]]
    reasons: list[str] = []
    if exits:
        verdict, level = "이탈 신호", -2
    elif entry:
        verdict, level = "진입 신호", 2 + len(entry)       # 신호가 겹칠수록 위로
    elif oversold:
        verdict, level = "매수 검토", 2
    elif overbought:
        verdict, level = "매도 검토", -1
    else:
        verdict, level = "관찰", 0
    if overbought:
        reasons.append(f"RSI {r:.0f} ≥ {cfg['rsi_overbought']} 매도 검토")
    if oversold:
        reasons.append(f"RSI {r:.0f} ≤ {cfg['rsi_oversold']} 매수 검토")

    mp = sorted(cfg["ma_periods"])
    ref = {"value": _value_up(last, cfg)}

    def _last(names: dict) -> dict | None:
        """가장 최근에 난 신호 이름과 며칠(거래일) 전인지. 신호가 없는 날에도 '얼마나 지났나'를 보여주기 위함."""
        best = None
        for k, nm in names.items():
            idx = np.flatnonzero(np.asarray(ev[k]))
            if len(idx):
                days = len(ind) - 1 - int(idx[-1])
                if best is None or days < best["days"]:
                    best = {"name": nm, "days": days, "date": ind.index[int(idx[-1])].strftime("%Y-%m-%d")}
        return best
    return {
        "close": float(last["close"]),
        "disparity": round(float(last["disparity"]), 1),
        "disp_level": round(float(last["disp_level"]), 1),
        "disp_level_n": int(last["disp_level_n"]),
        "disp_level_auto": bool(last["disp_level_auto"]),
        "disparity20": round(float(last["disparity20"]), 1),
        "rsi": round(r, 1),
        "macd": round(float(last["macd"]), 4),
        "macd_signal": round(float(last["macd_signal"]), 4),
        "macd_above_zero": bool(last["macd"] > 0),
        "on": on,
        "signals": entry + exits,
        "entry_count": len(entry),
        "last_entry": _last(ENTRY),
        "last_exit": _last(EXIT),
        "rsi_zone": "과매수" if overbought else "과매도" if oversold else None,
        "high_gap": None if pd.isna(last["high_gap"]) else round(float(last["high_gap"]), 1),
        "trend_days": int(last["trend_days"]),
        **phase(ind, cfg),
        "aux": ref,
        "ma_order": "정배열" if all(last[f"ma{a}"] > last[f"ma{b}"] for a, b in zip(mp, mp[1:])) else "혼조",
        "trend": trendmod.public(trendmod.analyze(ind["close"], cfg)),
        "trend2": trendmod.trend_state(ind["close"]),   # 추세 판정(장기·단기 하락 추세선 기준, 12.23)
        "verdict": verdict,
        "level": level,
        "reasons": reasons,
    }


def signal_dates(ind: pd.DataFrame, cfg: dict) -> dict[str, list[int]]:
    """백테스트용: 신호별 발생일 위치."""
    start = cfg["disparity_ma"]
    return {k: [int(i) for i in np.flatnonzero(v) if i >= start] for k, v in events(ind, cfg).items()}
