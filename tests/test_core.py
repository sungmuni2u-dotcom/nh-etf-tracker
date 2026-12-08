"""합성(가짜) 시세로 판정 규칙을 확인하는 테스트. 실제 시장 데이터가 아니다."""
import numpy as np
import pandas as pd
import pytest
import yaml

from tracker import indicators as I
from tracker import themes as T
from tracker.config import CONFIG

CFG = yaml.safe_load((CONFIG / "settings.yaml").read_text(encoding="utf-8"))
SIG = CFG["signal"]


def frame(p):
    idx = pd.bdate_range("2025-01-01", periods=len(p))
    return pd.DataFrame({"close": p, "value": np.linspace(1e9, 2e9, len(p))}, index=idx)


def shallow_pullback(n=260):
    t = np.arange(n)
    p = (100 + 0.12 * t).astype(float)
    p[232:240] -= np.linspace(0, 1.2, 8)
    p[240:] = p[239] + np.cumsum(np.full(n - 240, 0.14))
    return p


def test_rsi_bounds():
    s = pd.Series(np.random.default_rng(0).normal(0, 1, 300).cumsum() + 100)
    r = I.rsi(s).dropna()
    assert ((r >= 0) & (r <= 100)).all()


def test_macd_signal_after_pullback_above_zero():
    ind = I.compute(frame(shallow_pullback()), SIG)
    ev = I.events(ind, SIG)["macd"]
    assert list(np.flatnonzero(ev[200:]) + 200) == [248]
    j = I.judge(ind.iloc[:249], SIG)
    assert j["verdict"] == "진입 신호" and I.ENTRY["macd"] in j["signals"]
    assert I.ENTRY["macd"] not in I.judge(ind.iloc[:248], SIG)["signals"]


def test_pullback_below_zero_is_not_macd_signal():
    n, t = 260, np.arange(260)
    p = (100 + 0.08 * t).astype(float)
    p[230:242] -= np.linspace(0, 2.5, 12)
    p[242:] = p[241] + np.cumsum(np.full(n - 242, 0.35))
    ev = I.events(I.compute(frame(p), SIG), SIG)["macd"]
    assert not ev[230:].any()


def test_disparity_break_from_below_111():
    p = np.r_[np.full(150, 100.0), 100 * 1.01 ** np.arange(1, 40)]
    ind = I.compute(frame(p), SIG)
    ev = I.events(ind, SIG)["disparity"]
    hits = np.flatnonzero(ev)
    assert len(hits) == 1
    j = hits[0]
    assert ind["disparity"].iloc[j] >= 112 > ind["disparity"].iloc[j - 1]


def test_disparity_already_high_is_not_break():
    # 이미 111 위에서 움직이다가 잠깐 내려온 뒤 다시 112 → 확산 아님
    p = np.r_[np.full(130, 100.0), 100 * 1.012 ** np.arange(1, 25)]
    p = np.r_[p, np.full(3, p[-1] * 0.985), p[-1] * 1.01 ** np.arange(1, 6)]
    ev = I.events(I.compute(frame(p), SIG), SIG)["disparity"]
    hits = np.flatnonzero(ev)
    assert len(hits) == 1 and hits[0] < 157       # 첫 확산만 신호


def _path(steps, start=100.0):
    return start + np.cumsum(np.r_[0, steps])


def test_rsi_bullish_divergence_entry():
    steps = np.r_[np.tile([0.3, -0.2], 60),            # 평온
                  np.full(10, -2.0),                     # 급락: RSI 30 아래, 첫 저점
                  np.tile([1.0, 0.2], 6),                # 반등: RSI 40 위
                  np.tile([-1.5, 0.45], 10)]             # 완만한 재하락: 주가 저점은 더 낮고 RSI 저점은 높음
    ind = I.compute(frame(_path(steps)), SIG)
    ev = I.events(ind, SIG)["rsi_bull_div"]
    assert ev.any()
    j = int(np.flatnonzero(ev)[0])
    assert ind["rsi"].iloc[j] <= 30
    assert ind["close"].iloc[j] <= ind["close"].iloc[121:131].min()
    jj = I.judge(ind.iloc[: j + 1], SIG)
    assert jj["verdict"] == "진입 신호" and I.ENTRY["rsi_bull_div"] in jj["signals"]


def test_rsi_bearish_divergence_exit():
    steps = np.r_[np.tile([0.3, -0.2], 60),
                  np.full(10, 2.0),                      # 급등: RSI 과매수선 위, 첫 고점
                  np.tile([-1.0, -0.2], 6),              # 눌림: RSI 눌림 기준 아래
                  np.tile([1.5, -0.45], 10)]             # 완만한 재상승: 주가 고점은 더 높고 RSI 고점은 낮음
    ind = I.compute(frame(_path(steps)), SIG)
    ev = I.events(ind, SIG)["rsi_bear_div"]
    late = [int(i) for i in np.flatnonzero(ev) if i >= SIG["disparity_ma"]]   # 판정 가능한 구간(장기 이평 계산 뒤)
    assert late
    j = late[0]
    jj = I.judge(ind.iloc[: j + 1], SIG)
    assert jj["verdict"] == "이탈 신호" and I.EXIT["rsi_bear_div"] in jj["signals"]


def test_rsi_zones_review():
    down = _path(np.r_[np.tile([0.3, -0.2], 60), np.full(8, -2.0)])
    j = I.judge(I.compute(frame(down), SIG), SIG)
    assert j["rsi_zone"] == "과매도" and j["verdict"] in ("매수 검토", "진입 신호")
    up = _path(np.r_[np.tile([0.3, -0.2], 60), np.full(8, 2.0)])
    j = I.judge(I.compute(frame(up), SIG), SIG)
    assert j["rsi_zone"] == "과매수"
    assert any("매도 검토" in r for r in j["reasons"])


def test_weeks_up_counts_consecutive_weeks():
    idx = pd.bdate_range("2025-01-01", periods=120)
    v = pd.Series(1.0, index=idx)
    v.iloc[-15:] = 3.0                   # 마지막 3주 급증
    assert T.weeks_up(v).iloc[-1] == 3


def test_theme_inflow_detected():
    rng = np.random.default_rng(1)
    idx = pd.bdate_range("2025-01-01", periods=140)
    ticks = [f"{i:06d}" for i in range(1, 7)]
    base = pd.DataFrame(100 + rng.normal(0, 0.3, (140, 6)).cumsum(0), index=idx, columns=ticks)
    base.iloc[-25:] += np.linspace(0, 8, 25)[:, None]        # 최근 상승
    value = pd.DataFrame(1e9, index=idx, columns=ticks)
    value.iloc[-25:] *= 2.0                                   # 거래대금 증가 지속
    flow = pd.DataFrame(1e7, index=idx, columns=ticks)        # 순매수 지속
    etf_close = pd.DataFrame({"E1": base.mean(1), "B": 100 + 0 * base.mean(1), "O": 100.0}, index=idx)
    etf_value = pd.DataFrame({"E1": 5e9, "B": 5e9, "O": 5e9}, index=idx)
    pdf = pd.DataFrame({"code": "E1", "ticker": ticks, "weight": 15.0})
    r = T.theme_series(theme="테스트", etfs=[{"code": "E1", "region": "국내"}], etf_close=etf_close,
                       etf_value=etf_value, pdf=pdf, stock_close=base, stock_value=value, flow_net=flow,
                       bench_dom=etf_close["B"], bench_ovs=etf_close["O"], cfg=CFG)
    assert r["basis"] == "구성종목"
    assert r["criteria"]["value_trend"] and r["criteria"]["flow"]
    assert r["status"] in ("유입 초기", "유입 확인")


def test_value_up_rule():
    import numpy as np
    from tracker.indicators import _value_up
    cfg = {"value_short": 5, "value_compare": [10, 20]}
    assert _value_up({"value_ma5": 12, "value_ma10": 11, "value_ma20": 13}, cfg)       # 10일보다 큼
    assert _value_up({"value_ma5": 12, "value_ma10": 13, "value_ma20": 10}, cfg)       # 20일보다 큼
    assert not _value_up({"value_ma5": 9, "value_ma10": 10, "value_ma20": 11}, cfg)
    assert not _value_up({"value_ma5": np.nan, "value_ma10": 10, "value_ma20": 11}, cfg)


def test_high_near_and_first_high():
    # 고점 120 → 90까지 하락 → 바닥 횡보 → 완만히 상승해 고점에 다가간 뒤 처음 돌파
    p = np.r_[np.linspace(100, 120, 30), np.linspace(120, 90, 60), np.full(60, 90.0) + np.tile([0.3, -0.3], 30),
              np.linspace(90, 125, 120)]
    ind = I.compute(frame(p), SIG)
    ev = I.events(ind, SIG)
    near, first = np.flatnonzero(ev["high_near"]), np.flatnonzero(ev["high_first"])
    assert len(near) and len(first)
    assert near[0] < first[0]                      # 신고가 직전이 먼저, 그 다음 첫 신고가
    i = first[0]
    assert ind["close"].iloc[i] >= 120 and ind["trend_days"].iloc[i] >= SIG["trend_ma_days"]
    # 첫 돌파 뒤 다음 날들은 25일 안에 신고가가 있었으므로 ⑥이 다시 나지 않는다
    assert not ev["high_first"][i + 1:i + 1 + SIG["high_quiet_days"]].any()


def test_disparity_level_per_etf():
    # 이격도가 108 근처에서 세 번 막힌 뒤 네 번째에 뚫는 흐름 → 이 ETF의 저항 이격도는 약 108
    idx = pd.bdate_range("2025-01-01", periods=400)
    ind = pd.DataFrame({"disparity": 100.0}, index=idx)
    d = np.full(400, 100.0)
    for c0 in (130, 180, 230):                       # 108 근처 고점 세 번
        d[c0 - 10:c0 + 11] = 108 - np.abs(np.arange(-10, 11)) * 0.6
    d[300:330] = np.r_[np.full(20, 105.0), 105 + np.arange(1, 11) * 0.5]   # 105에서 머물다 올라 110까지 → 108 돌파
    ind["disparity"] = d
    lv = I.disparity_levels(ind, SIG)
    assert lv["auto"].iloc[320] and abs(lv["level"].iloc[320] - 108) < 0.5 and lv["n"].iloc[320] == 3
    assert not lv["auto"].iloc[150]                  # 고점이 하나뿐일 때는 기본값
    ind["disp_level"] = lv["level"]
    ev = I._disparity_events(ind, SIG)
    j = int(np.flatnonzero(ev)[-1])
    assert ind["disparity"].iloc[j] >= lv["level"].iloc[j] > ind["disparity"].iloc[j - 1]
