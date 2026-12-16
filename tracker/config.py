"""설정 파일과 경로."""
from __future__ import annotations

import re
import csv
from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config"
DATA = ROOT / "data"
CACHE = DATA / "cache"
HISTORY = DATA / "history"
SITE = ROOT / "site"
SITE_DATA = SITE / "data"


@lru_cache
def settings() -> dict:
    return yaml.safe_load((CONFIG / "settings.yaml").read_text(encoding="utf-8"))


@lru_cache
def markets() -> dict:
    return yaml.safe_load((CONFIG / "markets.yaml").read_text(encoding="utf-8"))


def calendar() -> list[dict]:
    doc = yaml.safe_load((CONFIG / "calendar.yaml").read_text(encoding="utf-8")) or {}
    return doc.get("events") or []


BROAD = ("국내 지수", "대형주·그룹주", "해외 지수")   # 특정 테마가 아닌 ETF 묶음 (테마 판정 제외)


def broad_kind(r: dict) -> str:
    n = r["name"]
    if r["region"] == "해외":
        return "해외 지수"
    if re.search(r"TOP\d|Top\d|그룹|지주|전략|수출|제조업|ESG|혁신", n):
        return "대형주·그룹주"
    if re.search(r"200|코스피|코스닥|MSCI", n):
        return "국내 지수"
    return "대형주·그룹주"


def universe() -> list[dict]:
    """농협 매매가능 ETF 목록 (data/universe.csv)."""
    with (DATA / "universe.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    skip = set((settings().get("data") or {}).get("exclude_codes") or [])
    regions = (settings().get("data") or {}).get("regions")
    ovs = set((settings().get("data") or {}).get("overseas_codes") or [])
    rows = [r for r in rows if r["code"] not in skip and (not regions or r["region"] in regions)
            and (r["region"] != "해외" or not ovs or r["code"] in ovs)]
    over = settings().get("theme_overrides") or {}   # 구성종목을 보고 직접 정한 테마 (이름 키워드 분류보다 우선)
    for r in rows:
        r["themes"] = [t for t in r["themes"].split("|") if t]
        if r["code"] in over:
            r["themes_name"] = r["themes"]
            r["themes"] = list(over[r["code"]])
            r["theme_override"] = True
        r["risk_grade"] = int(r["risk_grade"])
        if "시장대표지수" in r["themes"]:   # 이름으로 잡힌 '시장대표지수'를 셋으로 나눈다 (테마 판정에서는 모두 빠짐)
            r["themes"] = [broad_kind(r) if t == "시장대표지수" else t for t in r["themes"]]
    return rows
