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
    assert len(out["items"]) == 7 and len(out["hist"]["d"]) == len(out["hist"]["v"])
    assert all(0 <= v <= 100 for v in out["hist"]["v"])


def test_inverted_items():
    # 변동성이 크게 오르면 변동성 점수는 낮아져야(공포) 한다
    ks, fx, br, fl = _data()
    ks.iloc[-20:] = ks.iloc[-21] * np.cumprod(1 + np.array([0.05, -0.05] * 10))
    out = fear_greed.compute(ks, fx, br, fl, {"window": 250, "min_samples": 60})
    vol = next(i for i in out["items"] if i["key"] == "vol")
    assert vol["score"] < 20


def test_hilo_counts_and_items():
    from tracker.run import _hilo_counts
    d = pd.bdate_range("2023-01-02", periods=300)
    up = pd.DataFrame({"date": d, "ticker": "A", "close": np.arange(300, dtype=float) + 100})
    dn = pd.DataFrame({"date": d, "ticker": "B", "close": 1000 - np.arange(300, dtype=float)})
    out = _hilo_counts(pd.concat([up, dn]), list(d[-5:]))
    assert list(out["high"]) == [1] * 5 and list(out["low"]) == [1] * 5 and list(out["n"]) == [2] * 5
    ks, fx, br, fl = _data()
    vk = pd.Series(np.linspace(15, 40, len(ks)), index=ks.index)
    hl = pd.DataFrame({"date": ks.index, "high": 50, "low": 10})
    res = fear_greed.compute(ks, fx, br, fl, {"window": 250, "min_samples": 60}, vkospi=vk, hilo=hl)
    items = {i["key"]: i for i in res["items"]}
    assert items["vol"]["name"].startswith("변동성 (VKOSPI)") and items["vol"]["score"] < 10
    assert items["hl"]["raw"] is not None
