from tracker import brief


def test_banned_phrases():
    assert brief._bad({"t": "외국인은 3조 순매도, 기관은 순매수"}) is None
    assert brief._bad({"t": "매수세가 약해짐"}) is None
    assert brief._bad({"t": "지금 매수하세요"})
    assert brief._bad({"t": "반도체 ETF 추천"})
    assert brief._bad({"t": "비중 확대가 필요"})


def test_flow_text():
    assert brief._flow(-33267) == "3.33조 순매도"
    assert brief._flow(500) == "500억 순매수"


def test_ai_due(monkeypatch):
    from datetime import datetime
    monkeypatch.setattr(brief, "now", lambda: datetime(2026, 12, 10, 7, 5, tzinfo=brief.KST))
    assert brief._ai_due({}, "kr")
    assert not brief._ai_due({}, "news")
    assert brief._ai_due({"ai": {"time": "2026-12-09 19:00"}}, "global")
    assert not brief._ai_due({"ai": {"time": "2026-12-10 06:40"}}, "global")
    monkeypatch.setattr(brief, "now", lambda: datetime(2026, 12, 10, 5, 0, tzinfo=brief.KST))
    assert not brief._ai_due({"ai": {"time": "2026-12-09 19:00"}}, "global")
