"""시장 국면: 공격 / 중립 / 방어."""
from __future__ import annotations


def judge(glob: dict, domestic: dict, cfg: dict) -> dict:
    r = cfg["regime"]
    parts: list[dict] = []

    def add(name, score, detail):
        parts.append({"name": name, "score": score, "detail": detail})

    macro = {m["key"]: m for m in glob.get("macro", [])}
    idx = {m["key"]: m for m in glob.get("indices", [])}

    fx = macro.get("usdkrw")
    if fx and fx.get("chg_20d") is not None:
        c = fx["chg_20d"]
        add("환율", -1 if c > r["usdkrw_20d_change_pct"] else (1 if c < -r["usdkrw_20d_change_pct"] else 0),
            f"원/달러 20일 {c:+.2f}%")
    rate = macro.get("us10y")
    if rate and rate.get("spark") and len(rate["spark"]) > 21:
        bp = (rate["spark"][-1] - rate["spark"][-21]) * 100
        add("미국 금리", -1 if bp > r["us10y_20d_change_bp"] else (1 if bp < -r["us10y_20d_change_bp"] else 0),
            f"10년물 20일 {bp:+.0f}bp")
    vix = macro.get("vix") or idx.get("vix")
    if vix and vix.get("last") is not None:
        v = vix["last"]
        add("VIX", -1 if v >= r["vix_high"] else (1 if v <= r["vix_low"] else 0), f"VIX {v:.1f}")
    sp = idx.get("sp500")
    if sp and sp.get("above_ma60") is not None:
        add("미국 증시", 1 if sp["above_ma60"] else -1, "S&P500 60일선 " + ("위" if sp["above_ma60"] else "아래"))
    kb = domestic.get("benchmark")
    if kb and kb.get("above_ma60") is not None:
        add("국내 증시", 1 if kb["above_ma60"] else -1, "KODEX 200 60일선 " + ("위" if kb["above_ma60"] else "아래"))
    ff = domestic.get("foreign_20d")
    if ff is not None:
        add("외국인 수급", 1 if ff > 0 else -1, f"외국인 20일 {ff / 1e12:+.2f}조원")

    total = sum(p["score"] for p in parts)
    if not parts:
        label = "판단 보류"
    elif total >= r["attack_score"]:
        label = "공격"
    elif total <= r["defend_score"]:
        label = "방어"
    else:
        label = "중립"
    return {"label": label, "score": total, "parts": parts}
