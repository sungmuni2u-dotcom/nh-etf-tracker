"""사용자가 직접 그린 추세선(docs/추세선_학습.md)을 사이트 자료로 다시 계산해 지금 위치를 확인한다.
규칙: 로그 가격 직선, 고점·돌파 모두 종가 기준 (12.23 사용자 확인: 꼬리는 의미가 있을 수 있지만 추세선은 종가로 긋는다). 실행: python3 tools/trend_study.py
새 자료를 받으면 SAMPLES에 추가하고 다시 돌려 모든 종목이 규칙과 맞는지 확인한다."""
import json, math
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# (코드, 선 이름, 시작 고점 날짜, 닿는 고점 날짜) — 날짜는 그 근처(±3거래일) 최고 종가로 맞춘다
SAMPLES = [
    ("0111J0", "장기", "2026-05-06", "2026-10-29"), ("0111J0", "가파름", "2026-05-06", "2026-07-06"),
    ("102970", "장기", "2026-05-06", "2026-10-29"), ("102970", "가파름", "2026-05-06", "2026-07-06"),
    ("395160", "장기", "2026-06-22", "2026-10-06"),
    ("388420", "장기", "2026-06-22", "2026-10-06"),
    ("0091P0", "장기", "2026-04-28", "2026-09-11"),
    ("455850", "장기", "2026-06-12", "2026-10-06"),
    ("449450", "장기", "2026-05-04", "2026-10-02"),  # 종가 기준이면 3/04 꼬리 고점 선은 없어지고 5/04 종가 최고점 선이 장기 선
    ("139230", "장기", "2026-05-07", "2026-09-09"),
    ("466920", "장기", "2026-04-27", "2026-06-17"), ("466920", "중간", "2026-06-17", "2026-09-14"),
    ("434730", "장기", "2026-05-07", "2026-09-10"),
    ("091170", "상단", "2026-02-23", "2026-09-14"),
]


def near_high(d, date):
    D, H = d["dates"], d["close"]
    i = min(range(len(D)), key=lambda k: abs((k if D[k] <= date else k) - 0) if False else (0 if D[k] == date else 1)) if date in D else max(k for k in range(len(D)) if D[k] <= date)
    lo, hi = max(0, i - 3), min(len(D), i + 4)
    return max(range(lo, hi), key=lambda k: H[k] or 0)


def main():
    cache = {}
    print(f"{'종목':8}{'선':6}{'시작':>12}{'닿는점':>12}{'오늘 선':>10}{'종가':>9}  위치 · 첫 종가 돌파")
    for code, name, a, b in SAMPLES:
        d = cache.setdefault(code, json.loads((ROOT / f"site/data/etf/{code}.json").read_text()))
        D, C = d["dates"], d["close"]
        H = C
        i, j = near_high(d, a), near_high(d, b)
        sl = (math.log(H[j]) - math.log(H[i])) / (j - i)
        val = lambda k: math.exp(math.log(H[i]) + sl * (k - i))
        n = len(D)
        brk = next((D[k] for k in range(j + 1, n) if C[k] > val(k)), None)
        pos = "선 위" if C[-1] > val(n - 1) else "선 아래"
        print(f"{code:8}{name:6}{D[i]:>12}{D[j]:>12}{val(n-1):>10,.0f}{C[-1]:>9,.0f}  {pos} · {brk or '돌파 없음'}  [{d['trend']['now']['stage']}]")


if __name__ == "__main__":
    main()
