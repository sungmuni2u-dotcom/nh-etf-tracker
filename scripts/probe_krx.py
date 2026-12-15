"""1회용 진단: KRX에서 VKOSPI(코스피200 변동성지수)·전 종목 시세를 받을 수 있는지 확인."""
import time
from datetime import date, timedelta

from pykrx import stock
from pykrx.website.krx.market.core import 개별지수시세, 전체지수시세

d = date.today()
days = []
while len(days) < 3:
    d -= timedelta(days=1)
    if d.weekday() < 5:
        days.append(d.strftime("%Y%m%d"))
for day in days:
    for code in ["01", "02", "03", "04", "05", "06", "07", "08", "09", "10"]:
        try:
            df = 전체지수시세().fetch(day, code)
            if df is None or df.empty:
                print(day, code, "empty"); continue
            print(day, code, len(df), list(df.columns)[:12])
            hit = df[df.astype(str).apply(lambda r: r.str.contains("변동성|VKOSPI|V-KOSPI").any(), axis=1)]
            if len(hit): print("HIT", code, hit.to_dict("records"))
        except Exception as e:
            print(day, code, "ERR", repr(e)[:200])
    break
for m in ["KOSPI", "KOSDAQ", "KRX", "테마"]:
    try:
        t = stock.get_index_ticker_list(market=m)
        names = [(x, stock.get_index_ticker_name(x)) for x in t]
        print(m, len(t), [n for n in names if "변동" in n[1] or "V" in n[1]][:10])
    except Exception as e:
        print(m, "ERR", repr(e)[:200])
# 지수 그룹 1~6 · 흔히 알려진 VKOSPI 코드 후보로 개별지수 시세
for grp in ["1", "2", "3", "4", "5", "6"]:
    for tk in ["300", "301", "080", "081", "305", "306"]:
        try:
            df = 개별지수시세().fetch(tk, grp, days[-1], days[0])
            if df is not None and not df.empty:
                print("IDX", grp, tk, df.head(2).to_dict("records"))
        except Exception as e:
            pass
t0 = time.time()
x = stock.get_market_ohlcv(days[0], market="KOSPI")
print("market_ohlcv", len(x), round(time.time() - t0, 2), "s")
