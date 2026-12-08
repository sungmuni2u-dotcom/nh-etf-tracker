"""KRX·Yahoo·뉴스를 가짜 데이터로 바꿔 전체 흐름(수집 → 분석 → 대시보드 JSON)이 끝까지 도는지 확인한다."""
import json

import numpy as np
import pandas as pd

import tracker.build_site as B
import tracker.config as C
import tracker.krx as K
import tracker.news as N
import tracker.run as R
import tracker.store as S

RNG = np.random.default_rng(7)
DAYS = pd.bdate_range(end=pd.Timestamp("2026-12-07"), periods=300)
TICKS = [f"{i:06d}" for i in range(5930, 5990)]


def fake_ohlcv(code, start, end):
    d = DAYS[(DAYS >= pd.Timestamp(start)) & (DAYS <= pd.Timestamp(end))]
    p = 10000 + RNG.normal(0, 50, len(d)).cumsum()
    o = p * (1 + RNG.normal(0, 0.005, len(d)))
    return pd.DataFrame({"date": d, "code": code, "open": o, "high": np.maximum(o, p) * 1.01, "low": np.minimum(o, p) * 0.99, "close": p, "volume": 1e5, "value": RNG.uniform(1e9, 3e9, len(d)), "nav": p})


def fake_pdf(code, on):
    pick = RNG.choice(TICKS, 10, replace=False)
    return pd.DataFrame({"code": code, "ticker": pick, "weight": 10.0})


def fake_market_day(on, market):
    return pd.DataFrame({"date": pd.Timestamp(on), "ticker": TICKS, "market": market,
                         "close": 1000 + RNG.normal(0, 5, len(TICKS)), "value": 1e9, "chg": RNG.normal(0, 1, len(TICKS))})


def fake_flows_day(on, market):
    return pd.DataFrame({"date": pd.Timestamp(on), "ticker": TICKS, "foreign": RNG.normal(0, 1e8, len(TICKS)),
                         "inst": RNG.normal(0, 1e8, len(TICKS)), "market": market, "name": [f"종목{t}" for t in TICKS]})


def test_kr_pipeline_end_to_end(tmp_path, monkeypatch):
    cache, hist, site = tmp_path / "cache", tmp_path / "history", tmp_path / "site"
    monkeypatch.setattr(S, "CACHE", cache)
    for mod in (R, B):
        monkeypatch.setattr(mod, "HISTORY", hist)
    monkeypatch.setattr(R, "KR_FILE", hist / "kr_latest.json")
    monkeypatch.setattr(R, "GL_FILE", hist / "global_latest.json")
    monkeypatch.setattr(R, "STATUS_FILE", hist / "status.json")
    monkeypatch.setattr(B, "SITE_DATA", site)
    monkeypatch.setattr(R, "SITE_DATA", site)
    monkeypatch.setattr(N, "FILE", hist / "news.json")
    monkeypatch.setattr(K, "business_days", lambda b, n=400, end=None: list(DAYS))
    monkeypatch.setattr(K, "etf_ohlcv", fake_ohlcv)
    monkeypatch.setattr(K, "etf_pdf", fake_pdf)
    monkeypatch.setattr(K, "market_day", fake_market_day)
    monkeypatch.setattr(K, "flows_day", fake_flows_day)
    monkeypatch.setattr(K, "_sleep", lambda cfg: None)
    monkeypatch.setattr(N, "fetch", lambda q, lang, days, limit: [
        {"title": f"{q} 관련 기사", "source": "테스트", "link": "https://example.com", "time": "2026-12-01 09:00", "lang": lang}])

    assert R.main("kr") == 0
    out = json.loads((site / "latest.json").read_text(encoding="utf-8"))
    assert out["kr_asof"] == "2026-12-07"
    assert len(out["etfs"]) == len(C.universe())
    assert out["themes"] and all("status" in t and "score" in t for t in out["themes"])
    assert out["regime"]["label"] in ("공격", "중립", "방어", "판단 보류")
    assert out["news"]["themes"] and out["news"]["people"]
    # ETF 상세 차트 파일
    files = list((site / "etf").glob("*.json"))
    assert len(files) == len(out["etfs"])
    ch = json.loads(files[0].read_text(encoding="utf-8"))
    assert len(ch["dates"]) == len(ch["close"]) == len(ch["open"]) == len(ch["high"]) == len(ch["rsi"]) > 100
    assert all(h >= l for h, l in zip(ch["high"], ch["low"]))
    # 두 번째 실행은 캐시를 이어 쓴다
    assert R.main("kr") == 0
