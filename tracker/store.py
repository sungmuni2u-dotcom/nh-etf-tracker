"""CSV(gzip) 캐시 읽기/쓰기. 저장소에 커밋되어 매일 누적된다."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from .config import CACHE


def path(name: str) -> Path:
    return CACHE / f"{name}.csv.gz"


def load(name: str, dtype: dict | None = None) -> pd.DataFrame:
    p = path(name)
    if not p.exists():
        return pd.DataFrame()
    df = pd.read_csv(p, dtype=dtype or {"ticker": str, "code": str})
    if "date" in df.columns:
        df["date"] = pd.to_datetime(df["date"])
    return df


def save(name: str, df: pd.DataFrame) -> None:
    CACHE.mkdir(parents=True, exist_ok=True)
    out = df.copy()
    if "date" in out.columns:
        out["date"] = pd.to_datetime(out["date"]).dt.strftime("%Y-%m-%d")
    out.to_csv(path(name), index=False, compression={"method": "gzip", "mtime": 0})


def upsert(name: str, new: pd.DataFrame, keys: list[str], keep_dates: int | None = None) -> pd.DataFrame:
    """키 기준으로 합치고(새 값 우선), 최근 keep_dates 개 날짜만 남긴다."""
    old = load(name)
    if old.empty:
        df = new.copy()
    elif new.empty:
        df = old
    else:
        df = pd.concat([old, new], ignore_index=True)
        df = df.drop_duplicates(subset=keys, keep="last")
    if not df.empty and "date" in df.columns:
        df["date"] = pd.to_datetime(df["date"])
        if keep_dates:
            dates = sorted(df["date"].unique())[-keep_dates:]
            df = df[df["date"].isin(dates)]
        df = df.sort_values(keys).reset_index(drop=True)
    save(name, df)
    return df
