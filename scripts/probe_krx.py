"""1회용 진단: KRX 지수 그룹 1 · 코드 300 이 VKOSPI 인지 확인."""
from pykrx import stock
from pykrx.website.krx.market.core import 개별지수시세

for tk in ["300"]:
    df = 개별지수시세().fetch(tk, "1", "20200101", "20261215")
    v = df.set_index("TRD_DD")["CLSPRC_IDX"].str.replace(",", "").astype(float)
    print(tk, len(v), "first", v.index[-1] if v.index[0] > v.index[-1] else v.index[0])
    print("2020-03 max", v[v.index.str.startswith("2020/03")].max(), v[v.index.str.startswith("2020/03")].idxmax())
    print("2024-08-05", v.get("2024/08/05"), "median", v.median(), "min", v.min())
    print("2026 last 5", v.head(5).to_dict())
for t in ["1300", "1301", "1305", "1306"]:
    try:
        print(t, stock.get_index_ticker_name(t))
    except Exception as e:
        print(t, "ERR", repr(e)[:120])
