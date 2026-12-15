import numpy as np
import pandas as pd

from tracker import fear_greed


def _data(n=400, trend=0.001):
    d = pd.bdate_range("2024-01-01", periods=n)
    rng = np.random.default_rng(0)
    ks = pd.Series(2500 * np.cumprod(1 + trend + rng.normal(0, 0.01, n)), index=d)
    fx = pd.Series(1300 * np.cumprod(1 + rng.normal(0, 0.003, n)), index=d)
    br = pd.DataFrame({"date": np.repeat(d, 2), "market": ["KOSPI", "KOSDAQ"] * n,
                       "up": rng.integers(200, 700, 2 * n), "down": rng.integers(200, 700, 2 * n)})
    fl = pd.DataFrame({"date": d, "ticker": "000000", "foreign": rng.normal(0, 1e11, n), "inst": rng.normal(0, 1e11, n)})
    return ks, fx, br, fl


def test_compute_range_and_zone():
    out = fear_greed.compute(*_data(), {"window": 250, "min_samples": 60})
    assert out and 0 <= out["now"] <= 100
    assert out["zone"] == fear_greed.zone(out["now"])
    assert len(out["items"]) == 6 and len(out["hist"]["d"]) == len(out["hist"]["v"])
    assert all(0 <= v <= 100 for v in out["hist"]["v"])


def test_inverted_items():
    # 변동성이 크게 오르면 변동성 점수는 낮아져야(공포) 한다
    ks, fx, br, fl = _data()
    ks.iloc[-20:] = ks.iloc[-21] * np.cumprod(1 + np.array([0.05, -0.05] * 10))
    out = fear_greed.compute(ks, fx, br, fl, {"window": 250, "min_samples": 60})
    vol = next(i for i in out["items"] if i["key"] == "vol")
    assert vol["score"] < 20
