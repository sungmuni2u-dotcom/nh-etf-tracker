"""뉴스·발언 점수 3단계: 뉴스 점수와 그 뒤 테마 가격·자금흐름의 관계 검증 (정보 표시용, 점수에는 아직 반영 안 함).

- 표본: data/history/news_tone.json 의 날짜별·테마별 뉴스 점수(score = 논조 × 관심도 가중치)
- 결과: 그날 뒤 5·20거래일 테마 주가 변화(%)와 순매수 합(억원, site/data/theme_flow.json)
- 지표: 날마다 테마들 사이 순위상관(스피어만)의 평균과 t값, 점수 상위 1/3 vs 하위 1/3 평균 차이,
  뉴스 점수 부호와 이후 주가 방향이 같은 비율(|점수| 10 이상)
- 판정: 20일 표본이 min_days(40일)보다 적으면 '표본 부족'. 충분하면 평균 상관 ≥ 0.1 이고 t ≥ 2 일 때만 '관계 있음(후보)'.
  테마 점수 반영(예: 10%)은 '관계 있음'이 나온 뒤 사용자가 정한다.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TONE = ROOT / "data" / "history" / "news_tone.json"
FLOW = ROOT / "site" / "data" / "theme_flow.json"
MIN_DAYS = 40      # 20일 결과가 나온 날이 이만큼 쌓여야 판단 (약 2개월)
MIN_THEMES = 6     # 하루에 비교할 테마가 이보다 적으면 그날은 뺀다


def _rank(a: list[float]) -> list[float]:
    o = sorted(range(len(a)), key=lambda i: a[i]); r = [0.0] * len(a); i = 0
    while i < len(o):
        j = i
        while j + 1 < len(o) and a[o[j + 1]] == a[o[i]]:
            j += 1
        for k in range(i, j + 1):
            r[o[k]] = (i + j) / 2
        i = j + 1
    return r


def _corr(x: list[float], y: list[float]) -> float | None:
    if len(x) < 3:
        return None
    rx, ry = _rank(x), _rank(y); mx, my = sum(rx) / len(rx), sum(ry) / len(ry)
    sx = math.sqrt(sum((a - mx) ** 2 for a in rx)); sy = math.sqrt(sum((b - my) ** 2 for b in ry))
    return None if sx == 0 or sy == 0 else sum((a - mx) * (b - my) for a, b in zip(rx, ry)) / (sx * sy)


def verify(tone_path: Path = TONE, flow_path: Path = FLOW) -> dict | None:
    if not tone_path.exists() or not flow_path.exists():
        return None
    days = json.loads(tone_path.read_text(encoding="utf-8")).get("days", {})
    flow = json.loads(flow_path.read_text(encoding="utf-8"))
    out = {"days": len(days), "first": min(days) if days else None, "last": max(days) if days else None, "min_days": MIN_DAYS, "h": {}}
    for h in (5, 20):
        cs_p, cs_f, hi, lo, same, cnt, nd = [], [], [], [], 0, 0, 0
        for d, th in sorted(days.items()):
            xs, ps, fs = [], [], []
            for name, v in th.items():
                t = flow.get(name)
                if not t or v.get("score") is None or d not in t["d"]:
                    continue
                i = t["d"].index(d)
                if i + h >= len(t["d"]) or not t.get("p"):
                    continue
                p0, p1 = t["p"][i][3], t["p"][i + h][3]
                if not p0:
                    continue
                xs.append(v["score"]); ps.append((p1 / p0 - 1) * 100)
                fs.append(sum(x or 0 for x in (t.get("f") or [])[i + 1:i + h + 1]))
            if len(xs) < MIN_THEMES:
                continue
            nd += 1
            c = _corr(xs, ps); cs_p.append(c) if c is not None else None
            c = _corr(xs, fs); cs_f.append(c) if c is not None and any(fs) else None
            o = sorted(range(len(xs)), key=lambda k: xs[k]); m = max(1, len(xs) // 3)
            lo += [ps[k] for k in o[:m]]; hi += [ps[k] for k in o[-m:]]
            for s, p in zip(xs, ps):
                if abs(s) >= 10 and p != 0:
                    cnt += 1; same += (s > 0) == (p > 0)
        st = lambda a: None if not a else {"mean": round(sum(a) / len(a), 3), "t": (round(sum(a) / len(a) / (math.sqrt(sum((x - sum(a) / len(a)) ** 2 for x in a) / (len(a) - 1)) / math.sqrt(len(a))), 2) if len(a) > 2 and len(set(a)) > 1 else None), "n": len(a)}
        out["h"][str(h)] = {"n_days": nd, "price": st(cs_p), "flow": st(cs_f),
                           "top_minus_bottom": round(sum(hi) / len(hi) - sum(lo) / len(lo), 2) if hi and lo else None,
                           "hit": round(same / cnt * 100) if cnt else None, "hit_n": cnt}
    h20 = out["h"]["20"]; pr = h20["price"]
    if h20["n_days"] < MIN_DAYS:
        out["verdict"], out["note"] = "표본 부족", f"20일 결과가 나온 날 {h20['n_days']}일 / 판단 기준 {MIN_DAYS}일"
    elif pr and pr["mean"] >= 0.1 and (pr["t"] or 0) >= 2:
        out["verdict"], out["note"] = "관계 있음(후보)", "뉴스 점수가 높은 테마가 이후 20일 주가가 더 좋은 경향 — 테마 점수 반영 여부는 따로 결정"
    else:
        out["verdict"], out["note"] = "관계 약함", "뉴스 점수와 이후 20일 주가의 관계가 뚜렷하지 않음 — 참고 표시만 유지"
    return out


if __name__ == "__main__":
    print(json.dumps(verify(), ensure_ascii=False, indent=1))
