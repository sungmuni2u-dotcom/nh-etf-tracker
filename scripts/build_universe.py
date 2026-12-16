"""농협 퇴직연금 ETF 목록(xlsx) -> 시스템 기준 목록(CSV) 변환.

사용: python build_universe.py <농협목록.xlsx> <기준일 YYYY-MM-DD>
새 목록을 받을 때마다 다시 실행하면 data/universe.csv 가 갱신되고,
이전 목록 대비 추가/삭제 ETF가 data/universe_changes.csv 에 기록된다.
"""
import csv, re, sys
from pathlib import Path
import openpyxl

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "universe.csv"
CHANGES = ROOT / "data" / "universe_changes.csv"

BRANDS = ["RISE", "HANARO", "TIGER", "KODEX", "KoAct", "Koact", "SOL", "ACE", "PLUS", "KIWOOM", "1Q", "에셋플러스"]

# 이름 키워드 -> 테마 (1차 분류, 이후 구성종목 기반으로 보정)
THEMES = [
    ("반도체", ["반도체", "HBM", "IT", "필라델피아"]),
    ("AI·소프트웨어", ["AI", "생성형", "소프트웨어", "테크", "빅테크", "플랫폼", "메타버스", "광통신"]),
    ("로봇·휴머노이드", ["로봇", "휴머노이드", "로보틱스", "피지컬AI"]),
    ("원전", ["원자력", "SMR"]),
    ("전력설비·인프라", ["전력", "CAPEX", "설비"]),
    ("2차전지·전기차", ["2차전지", "전기차", "전기&수소차", "스마트모빌리티"]),
    ("친환경·수소", ["수소", "친환경", "그린", "탄소", "클린에너지"]),
    ("방산", ["방산"]),
    ("우주항공·드론", ["우주", "항공", "드론", "UAM"]),
    ("조선·해운", ["조선", "해운"]),
    ("화장품·뷰티", ["화장품", "뷰티", "푸드", "럭셔리", "브랜드", "컨슈머", "커머스", "골프"]),
    ("여행·엔터", ["여행", "엔터", "K-POP", "미디어", "게임"]),
    ("금융·증권·은행", ["은행", "증권", "지주"]),
    ("바이오·헬스케어", ["바이오", "헬스케어", "비만"]),
    ("보안·양자", ["보안", "양자"]),
    ("자동차", ["자동차", "현대차"]),
    ("건설·산업재", ["건설", "산업재", "제조업"]),
    ("고배당", ["고배당", "배당다우존스"]),
    ("배당·밸류업", ["배당", "밸류업", "주주환원", "커버드콜"]),
    ("금", ["금채굴", "금현물"]),
    ("에너지·원자재", ["에너지", "농업"]),
    ("시장대표지수", ["200", "코스피", "코스닥", "MSCI", "S&P500", "나스닥100", "TOP10", "Top5", "니케이", "TOPIX", "CSI300", "항셍", "DAX", "토탈월드", "WideMoat", "삼성그룹", "LG그룹", "중소형", "전략산업", "수출핵심", "ESG", "성장기업"]),
]


def short_name(full: str) -> str:
    s = re.sub(r"\s*증권?\s*상장지수투자신탁.*$|\s*특별자산\s*상장지수투자신탁.*$", "", full)
    s = re.sub(r"(증권|특별자산)?상장지수투자신탁.*$", "", s)
    for b in BRANDS:
        i = s.find(b)
        if i >= 0:
            return s[i:].strip()
    return s.strip()


def derivative_tag(full: str) -> str:
    tags = []
    if "파생형" in full: tags.append("파생형")
    if "합성" in full: tags.append("합성")
    if "(H)" in full: tags.append("환헤지")
    return ",".join(tags)


def themes_for(name: str) -> list[str]:
    hits = [t for t, kws in THEMES if any(k in name for k in kws)]
    # 테마형이 잡히면 '시장대표지수'는 빼고, 아무것도 없으면 기타
    if "고배당" in hits and "배당·밸류업" in hits:
        hits.remove("배당·밸류업")
    if len(hits) > 1 and "시장대표지수" in hits:
        hits.remove("시장대표지수")
    return hits or ["기타"]


def _exclude() -> set[str]:
    import yaml
    cfg = yaml.safe_load((ROOT / "config" / "settings.yaml").read_text(encoding="utf-8"))
    return set((cfg.get("data") or {}).get("exclude_codes") or [])


EXCLUDE = _exclude()


def _rows_sheets(wb, asof: str) -> list[dict]:
    """새 양식(2026.10~): 시트 '국내형'·'해외형'·'금', 열 = 금투협코드(ISIN)·상품코드·ETF명·위험등급·…"""
    kind = {"국내형": ("국내", "국내_주식형(ETF)"), "해외형": ("해외", "해외_주식형(ETF)"),
            "금": ("실물자산", "국내_실물자산간접투자형(ETF)")}
    rows = []
    for sh, (region, cat) in kind.items():
        if sh not in wb.sheetnames:
            continue
        it = wb[sh].iter_rows(values_only=True)
        header = [str(c or "").replace("\n", "") for c in next(it)]
        i_isin, i_name = header.index("금투협코드"), header.index("ETF명")
        i_risk = next(i for i, h in enumerate(header) if h.startswith("위험"))
        for r in it:
            if not r[i_isin] or not r[i_name]:
                continue
            code = str(r[i_isin]).strip()[3:9]
            if code in EXCLUDE:
                continue
            name = str(r[i_name]).strip()
            rows.append({
                "code": code, "name": name, "region": region, "risk_grade": int(str(r[i_risk])[0]),
                "nh_category": cat, "tags": derivative_tag(name),
                "themes": "|".join(["금"] if region == "실물자산" else themes_for(name)), "full_name": name, "asof": asof,
            })
    return rows


def main(xlsx: str, asof: str):
    wb = openpyxl.load_workbook(xlsx, data_only=True)
    if "국내형" in wb.sheetnames:
        _write(_rows_sheets(wb, asof), asof)
        return
    ws = wb.active
    header = [c for c in next(ws.iter_rows(min_row=1, max_row=1, values_only=True))]
    i_name, i_code = header.index("상품명"), header.index("주식종목코드")
    i_cat, i_risk = header.index("ETF중분류"), header.index("위험등급")

    rows = []
    for r in ws.iter_rows(min_row=3, values_only=True):
        if not r[i_name] or not r[i_code]:
            continue
        full, code = str(r[i_name]).strip(), str(r[i_code]).strip().zfill(6)
        cat = str(r[i_cat])
        region = "국내" if cat.startswith("국내_주식") else "해외" if cat.startswith("해외") else "실물자산"
        grade = int(str(r[i_risk])[0])
        if grade not in (1, 2) or code in EXCLUDE:
            continue
        sn = short_name(full)
        rows.append({
            "code": code, "name": sn, "region": region, "risk_grade": grade,
            "nh_category": cat, "tags": derivative_tag(full),
            "themes": "|".join(themes_for(sn)), "full_name": full, "asof": asof,
        })
    _write(rows, asof)


def _write(rows: list[dict], asof: str):
    old = {}
    if OUT.exists():
        with OUT.open(encoding="utf-8-sig") as f:
            old = {r["code"]: r for r in csv.DictReader(f)}
    new = {r["code"]: r for r in rows}
    added = [c for c in new if c not in old]
    removed = [c for c in old if c not in new]

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(sorted(rows, key=lambda r: (r["region"], r["risk_grade"], r["name"])))
    if old:
        with CHANGES.open("a", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            for c in added: w.writerow([asof, "추가", c, new[c]["name"]])
            for c in removed: w.writerow([asof, "삭제", c, old[c]["name"]])
    print(f"{len(rows)}개 ETF 저장 -> {OUT}  (추가 {len(added) if old else '-'}, 삭제 {len(removed) if old else '-'})")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
