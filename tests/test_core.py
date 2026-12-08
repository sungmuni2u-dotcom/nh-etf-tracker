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


def test_core_signal_after_pullback_above_zero():
    ind = I.compute(frame(shallow_pullback()), SIG)
    assert I.judge(ind.iloc[:248], SIG)["verdict"] != "핵심 진입 신호"
    j = I.judge(ind.iloc[:249], SIG)
    assert j["verdict"] == "핵심 진입 신호"
    assert j["macd_above_zero"] and j["macd_core_cross"]
    assert I.core_signal_dates(ind, SIG) == [248]


def test_pullback_below_zero_is_not_core():
    n, t = 260, np.arange(260)
    p = (100 + 0.08 * t).astype(float)
    p[230:242] -= np.linspace(0, 2.5, 12)
    p[242:] = p[241] + np.cumsum(np.full(n - 242, 0.35))
    ind = I.compute(frame(p), SIG)
    for end in range(240, n):
        assert I.judge(ind.iloc[: end + 1], SIG)["verdict"] != "핵심 진입 신호"


def test_disparity_over_110_blocks_entry():
    t = np.arange(260)
    p = 100 * np.exp(0.004 * t)          # 가파른 상승 → 120일 이격도 > 110
    j = I.judge(I.compute(frame(p), SIG), SIG)
    assert j["disparity"] > 110
    assert j["verdict"] == "과열·눌림 대기"


def test_macd_below_zero_is_observe():
    t = np.arange(260)
    p = 200 - 0.2 * t
    j = I.judge(I.compute(frame(p), SIG), SIG)
    assert j["verdict"] == "관찰"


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
    from tracker.indicators import _value_up, _value_down
    cfg = {"value_short": 5, "value_compare": [10, 20]}
    assert _value_up({"value_ma5": 12, "value_ma10": 11, "value_ma20": 13}, cfg)       # 10일보다 큼
    assert _value_up({"value_ma5": 12, "value_ma10": 13, "value_ma20": 10}, cfg)       # 20일보다 큼
    assert not _value_up({"value_ma5": 9, "value_ma10": 10, "value_ma20": 11}, cfg)
    assert not _value_up({"value_ma5": np.nan, "value_ma10": 10, "value_ma20": 11}, cfg)
    assert _value_down({"value_ma5": 9, "value_ma10": 10, "value_ma20": 11}, cfg)
