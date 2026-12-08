"""uploads 폴더에 새로 올라온 농협 ETF 엑셀로 매매가능 목록을 갱신하고 변경 내역을 알린다.

파일 이름에 날짜(예: 퇴직연금ETF_2026.07.31.xlsx)가 있으면 그 날짜를 기준일로 쓴다.
"""
import csv
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tracker import notify  # noqa: E402

UP = ROOT / "uploads"
CHANGES = ROOT / "data" / "universe_changes.csv"


def asof_from_name(name: str) -> str:
    m = re.search(r"(20\d\d)[.\-_]?(\d\d)[.\-_]?(\d\d)", name)
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else date.today().isoformat()


def main(files: list[str]) -> None:
    xs = [Path(f) for f in files] if files else sorted(UP.glob("*.xlsx"), key=lambda p: p.stat().st_mtime)
    xs = [x for x in xs if x.suffix.lower() == ".xlsx" and x.exists()]
    if not xs:
        print("새 엑셀 없음")
        return
    x = xs[-1]
    asof = asof_from_name(x.name)
    before = CHANGES.read_text(encoding="utf-8-sig").splitlines() if CHANGES.exists() else []
    subprocess.run([sys.executable, str(ROOT / "scripts" / "build_universe.py"), str(x), asof], check=True)
    after = CHANGES.read_text(encoding="utf-8-sig").splitlines() if CHANGES.exists() else []
    new = [r for r in csv.reader(after[len(before):])]
    lines = [f"📋 농협 매매가능 ETF 목록 갱신 ({asof} 기준)"]
    lines += [f"  {'🆕' if c[1] == '추가' else '➖'} {c[1]}: {c[3]} ({c[2]})" for c in new[:40]]
    if len(lines) == 1:
        lines.append("  변경 없음")
    print("\n".join(lines))
    notify.send(lines)


if __name__ == "__main__":
    main(sys.argv[1:])
