"""상승추세전환 판정 (정보 표시용, 매수·매도 신호 아님).

하락 추세 → 상승 전환 (사용자 기준):
  ① 하락 추세: 의미 있는 하락 파동(꼭지 폭 × 1.5 이상)에서 고점·저점이 모두 낮아짐
  ② 하락 추세선: 가장 최근 고점에서, 그 사이 고점들이 모두 선 아래에 오도록 긋는 선
  ③ 추세회복: 종가가 하락 추세선 위로
  ④ 추세확인: 회복 뒤 눌림이 절대지지선(추세회복 때 돌파한 하락 추세선 지점의 가격) 위에서 지지받거나,
     절대지지선 아래로 내려갔다가 다시 그 위로 올라섬. 절대지지선 아래에 있는 동안은 추세회복.
     · 추세지지선 = 직전 추세의 최저점(추세회복 직전 저점). 종가로 깨면 실패 → 하락 추세
  ⑤ 추세전환: 추세확인 뒤, 바로 직전 고점(추세회복 ~ 추세확인 저점 사이 최고 종가)을 종가로 돌파 → 이후 단계 이름도 '추세전환'(상승 추세가 이어지는 동안 유지)
     (추세선을 시작한 고점 돌파는 기준이 아님. 추세확인 없이 그 고점을 넘는 V자 반등은 전환 표시 없이 '상승추세')
  실패: 회복 뒤 추세지지선(최저점)을 깨면 추세선을 다시 긋는다.
추세전환 뒤(상승 추세): 저점을 지키는 하락은 '눌림(조정)'. 지킬 저점 = 추세확인 저점(이후 높아진 저점으로 올라감).
  이 저점을 종가로 깨거나, 고점 뒤 '낮아진 고점 + 낮아진 저점'이 나오면 다시 하락 추세.
추세전환 뒤 큰 추세의 최저점(그 하락 파동의 최저점)을 깨면, 단기 고점이 아니라 큰 하락 추세를 시작한 고점에서 다시 추세선을 긋는다
  (회복 실패 뒤에도 같은 고점 기준 = 장기 추세선). 큰 추세의 시작 고점을 넘으면 큰 하락 추세는 끝난 것으로 본다.
상승 → 하락 쪽은 따로 '전환'으로 표시하지 않는다. 미래 자료는 쓰지 않는다(국소 고점·저점은 w일 뒤 확정).
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def threshold(close: np.ndarray, cfg: dict) -> float:
    """꼭지 인정 폭: 20일 변동성 × 배수, 하한·상한으로 자름 (조용한 ETF는 작게, 거친 ETF는 크게)."""
    r = np.diff(np.log(close[-250:]))
    vol = float(np.nanstd(r) * np.sqrt(20)) if len(r) > 20 else 0.0
    return float(min(cfg.get("trend_th_max", 12), max(cfg.get("trend_th_min", 5), vol * 100 * cfg.get("trend_vol_mult", 1.2))) / 100)


def pivots(c: np.ndarray, th: float) -> tuple[list[tuple[int, str, int]], int, int]:
    """[(꼭지 위치, 'H'|'L', 확정된 날)], 진행 중인 꼭지 위치, 진행 방향(1 오름·-1 내림·0 미정)."""
    out, d, ext = [], 0, 0
    lo = hi = 0
    for i in range(1, len(c)):
        if d == 0:
            if c[i] > c[hi]:
                hi = i
            if c[i] < c[lo]:
                lo = i
            if c[i] >= c[lo] * (1 + th):
                out.append((lo, "L", i)); d, ext = 1, i
                for j in range(lo, i + 1):
                    if c[j] > c[ext]:
                        ext = j
            elif c[i] <= c[hi] * (1 - th):
                out.append((hi, "H", i)); d, ext = -1, i
                for j in range(hi, i + 1):
                    if c[j] < c[ext]:
                        ext = j
        elif d == 1:
            if c[i] > c[ext]:
                ext = i
            elif c[i] <= c[ext] * (1 - th):
                out.append((ext, "H", i)); d, ext = -1, i
        else:
            if c[i] < c[ext]:
                ext = i
            elif c[i] >= c[ext] * (1 + th):
                out.append((ext, "L", i)); d, ext = 1, i
    return out, ext, d


def analyze(close: pd.Series, cfg: dict) -> dict | None:
    c = close.dropna().to_numpy(dtype=float)
    idx = close.dropna().index
    n = len(c)
    if n < 60:
        return None
    th = threshold(c, cfg)
    md = float(cfg.get("trend_min_drop", 1.5))
    w = int(cfg.get("trend_w", 5))
    piv, _, _ = pivots(c, th)
    lmax = lambda j: c[j] == c[max(0, j - w):j + w + 1].max()
    lmin = lambda j: c[j] == c[max(0, j - w):j + w + 1].min()
    lc = np.log(c)                                    # 추세선은 로그 가격 기준 직선(같은 % 하락) · 종가 연결 — 사용자 관점(12.23)
    V = lambda ln, i: float(np.exp(lc[ln[0]] + ln[2] * (i - ln[0])))   # 그날의 추세선 가격
    tan = lambda a, js: (lambda b: (a, b, (lc[b] - lc[a]) / (b - a)))(max(js, key=lambda j: (lc[j] - lc[a]) / (j - a))) if js else None   # 가장 완만한 접선(로그)
    ev, st, anchor, up, ref, cur = [], [], 0, False, 0, {}
    Ms = []    # 큰 추세들: 추세전환이 났던 하락 파동의 시작 고점(P0)·최저점(L1). 그 최저점을 깨면 그 시작 고점에서 추세선을 다시 긋는다
    def setM(p0, l1):
        Ms[:] = [m for m in Ms if m["P0"] != p0] + [{"P0": p0, "L1": l1}]
    def bigM():                                       # 오늘 종가가 최저점을 깬 큰 추세 중 가장 큰(시작 고점이 가장 높은) 것
        cand = [m for m in Ms if c[i] < c[m["L1"]]]
        return max(cand, key=lambda m: c[m["P0"]]) if cand else None
    lastF = None
    for i in range(n):
        Ms[:] = [m for m in Ms if c[i] <= c[m["P0"]]]   # 큰 추세의 시작 고점 위 = 그 큰 하락 추세 끝
        if not st:
            if up:
                pk = anchor + int(np.argmax(c[anchor:i + 1]))
                cp = [(j, t) for j, t, k in piv if k <= i]
                lb = [j for j, t in cp if t == "L" and j < pk]
                if lb and c[lb[-1]] > c[ref]:
                    ref = lb[-1]                      # 높아진 저점으로 바닥 올림
                aft = [(j, t) for j, t in cp if j > pk]
                pl = [j for j, t in aft if t == "L"]; ph = [j for j, t in aft if t == "H"]
                if c[i] < c[ref] or (pl and ph and ph[-1] > pl[0] and c[i] < c[pl[0]]):
                    bm = bigM()                       # 추세전환 뒤 큰 추세 최저점까지 이탈 → 큰 추세선으로
                    up = False; ev.append({"type": "end", "i": i})
                    if bm is None and lastF and c[i] >= c[lastF["bL1"]] and c[i] > c[pk] * (1 - md * th) and c[pk] < c[lastF["P0"]]:
                        # 추세확인 저점은 깼지만 추세지지선(직전 추세 최저점)은 지키고, 전환 뒤 고점에서 큰 하락 파동도 아님 → 같은 추세선 기준으로 되돌아감
                        # (절대지지선 아래면 추세회복, 다시 올라서면 추세확인, 직전 고점 돌파면 다시 추세전환)
                        F = dict(lastF); F.update(dip=False, dlo=None, conf=None, hi=None, dend=i); F.pop("cp", None)
                        st.append(F)
                    else:
                        st.append({"P0": bm["P0"] if bm else pk, "brk": None})
                else:
                    mn = pk + int(np.argmin(c[pk:i + 1])); cl = None; stg = "추세전환"; note = None
                    if c[mn] <= c[pk] * (1 - th):     # 눌림(조정)
                        cl = tan(pk, [j for j in range(pk + w, i - w) if lmax(j)])
                        rec = cl is not None and i > mn and c[i] > V(cl, i)
                        note = "눌림 후 재상승" if rec else "눌림(조정)"
                    cur = {"stage": stg, "note": note, "ref": ref, "pk": pk, "mn": mn if cl else None, "cl": cl}
                    continue
            else:
                q0 = anchor + int(np.argmax(c[anchor:i + 1]))
                if c[i] <= c[q0] * (1 - md * th):
                    st.append({"P0": q0, "brk": None})
                else:
                    cur = {"stage": "상승추세", "note": None}
                    continue
        bm = bigM()
        if bm is not None and c[st[0]["P0"]] < c[bm["P0"]]:   # 단기 추세 중 큰 추세 최저점 이탈 → 큰 추세 시작 고점에서 다시 판단
            st = [{"P0": bm["P0"], "brk": None}]
        while len(st) > 1 and c[i] < c[st[-2]["L1"]]:   # 바깥 파동 최저점 이탈 → 안쪽 파동 실패
            st.pop(); f = st[-1]
            if f["brk"] is not None:
                ev.append({"type": "fail", "i": i, "brk": f["brk"], "line": f["bline"]})
            f["brk"] = None
        F = st[-1]; P0 = F["P0"]
        F["L1"] = L1 = P0 + 1 + int(np.argmin(c[P0 + 1:i + 1])) if i > P0 else P0
        if F["brk"] is not None and L1 != F["bL1"]:      # 회복 뒤 최저점 갱신 → 실패
            ev.append({"type": "fail", "i": i, "brk": F["brk"], "line": F["bline"]}); F["brk"] = None
        hi = [j for j in range(P0 + w, i - w) if lmax(j)]          # 확정된 고점(앞뒤 w일) — 최저점 뒤 낮아진 반등 고점도 포함
        lo = [j for j in range(P0 + 1, min(L1, i - w)) if lmin(j)]
        lh = [P0]
        for j in hi:
            if c[j] < c[lh[-1]]:
                lh.append(j)
        ll = []
        for j in lo + [L1]:
            if not ll or c[j] < c[ll[-1]]:
                ll.append(j)
        valid = c[L1] <= c[P0] * (1 - md * th) and len(lh) >= 2 and len(ll) >= 2
        F["valid"] = F.get("valid") or valid
        if c[i] > c[P0]:
            O = st[-2] if len(st) > 1 else None
            if O is not None:    # (옛 구조 호환) 안쪽 파동 고점 돌파 = 추세전환
                ev.append({"type": "up", "i": i, "P0": O["P0"], "hi": P0, "L1": O["L1"], "brk": O.get("brk"), "conf": L1, "line": O.get("bline") or O.get("line"), "blv": O.get("blv")}); setM(O["P0"], O["L1"])
                ref = L1; st = []; anchor = i; up = True; cur = {"stage": "추세전환", "note": None, "ref": ref, "pk": i}
            else:                # 추세확인 없이 추세선 시작 고점 위로(V자) 또는 추세가 되기 전 회복 → 전환 표시 없이 상승추세
                st = []; anchor = P0; cur = {"stage": "상승추세", "note": None}
            continue
        # 하락 각도 변화: 처음 그은 선(시작 고점 기준, 큰 추세선)보다 하락이 1.5배 이상 가팔라지면
        # 가팔라지기 시작한 고점에서 새 하락 추세선을 긋고 그 선으로 판단 (그 고점에서 의미 있는 하락 파동이 나왔고, 선이 8주(약 두 달) 이상 이어질 때)
        big = tan(P0, hi); line = big; a0 = P0; chain = [big]
        for j in hi:
            if line is None:
                break
            if j <= a0 or c[L1] > c[j] * (1 - md * th):     # 그 고점에서 의미 있는 하락 파동(꼭지 폭 × 배수) 이상 내려왔을 때만
                continue
            cand = tan(j, [k for k in hi if k > j])
            if cand and cand[2] < 0 and cand[1] - j >= 8 * w and cand[2] <= line[2] * 1.5:
                line, a0 = cand, j; chain.append(cand)
        F["big"] = big if a0 != P0 else None
        F["chain"] = chain[1:]           # 장기 선 다음의 계단식 선들(차트에 함께 표시)
        F["line"] = line
        if F["brk"] is None:
            if valid and line and i > L1 and c[i] > V(line, i):
                F["brk"], F["bL1"], F["bline"], F["conf"] = i, L1, line, None
                F["blv"] = V(line, i)     # 절대지지선: 돌파한 날의 하락 추세선 가격
                F["dip"], F["dlo"], F["dend"], F["hi"] = False, None, i, None
                cur = {"stage": "추세회복", "note": None, "frame": dict(F)}
            else:
                cur = {"stage": "하락 추세", "note": None if valid else "추세 형성 전", "frame": dict(F)}
            continue
        b = F["brk"]; lv = max(F.get("blv", c[L1]), c[L1])
        # 절대지지선 아래 = 추세회복 단계 (추세지지선 = 회복 직전 저점을 깨면 위에서 실패 처리)
        if c[i] <= lv:
            if not F.get("dip"):
                F["dip"], F["dlo"] = True, i
            elif c[i] < c[F["dlo"]]:
                F["dlo"] = i
            F["conf"], F["hi"] = None, None
            cur = {"stage": "추세회복", "note": "절대지지선 아래", "frame": dict(F)}
            continue
        note = "저점 높아짐"
        deep = lambda j: c[j] <= c[b:j + 1].max() * (1 - th / 4)   # 의미 있는 눌림(회복 뒤 고점에서 꼭지 폭 1/4 이상) — 하루이틀 잔흔들림은 제외
        if F.get("dip"):                                  # ④ 절대지지선 아래로 눌렸다가 다시 돌파 = 추세확인
            if deep(F["dlo"]):
                F["dip"], F["conf"], F["dend"], F["cp"] = False, F["dlo"], i, i
                note = "절대지지선 재돌파"
            else:
                F["dip"], F["dend"] = False, i
        elif F.get("conf") is None:                       # ④ 절대지지선 위에서 눌림이 멈춤(지지) = 추세확인
            mins = [j for j in range(F.get("dend", b) + 1, i - w + 1) if lmin(j) and c[j] > lv and deep(j)]
            if mins:
                F["conf"] = F["cp"] = mins[-1]
        if F.get("conf") is not None:                     # ⑤ 추세확인 뒤 바로 직전 고점(회복 ~ 추세확인 저점 사이 최고 종가) 돌파 = 추세전환
            hj = b + int(np.argmax(c[b:F["conf"] + 1])); F["hi"] = hj
            if c[i] > c[hj]:
                ev.append({"type": "up", "i": i, "P0": P0, "hi": hj, "L1": L1, "brk": b, "conf": F.get("cp", F["conf"]), "line": F["bline"], "blv": F.get("blv"), "bL1": F.get("bL1")}); setM(P0, L1)
                lastF = dict(F)
                ref = F["conf"]; st = []; anchor = i; up = True; cur = {"stage": "추세전환", "note": None, "ref": ref, "pk": i}
                continue
            cur = {"stage": "추세확인", "note": note, "frame": dict(F)}
        else:
            cur = {"stage": "추세회복", "note": None, "frame": dict(F)}
    ups = [e for e in ev if e["type"] == "up"]
    lu = ups[-1] if ups else None
    state = "up" if cur.get("stage") == "추세전환" else "none" if cur.get("stage") == "상승추세" else "down"
    return {
        "state": state, "stage": cur.get("stage"), "note": cur.get("note"),
        "last_up": {"date": idx[lu["i"]].strftime("%Y-%m-%d"), "days": n - lu["i"]} if lu else None,
        "th": round(th * 100, 1),
        "_c": c, "_ev": ev, "_cur": cur, "_index": idx, "_Ms": [dict(m) for m in Ms], "_w": w,
    }


def public(t: dict | None) -> dict | None:
    """화면 목록용 요약."""
    if not t:
        return None
    return {k: v for k, v in t.items() if not k.startswith("_")}


def supports(t: dict, keep: int = 2) -> list:
    """절대지지선(추세회복 때 하락 추세선을 돌파한 가격) · 추세지지선(그 직전 추세의 최저점) — [(종류, 시작 위치, 가격)].
    지금 진행 중인 추세회복의 두 선 + 지난 추세회복들 중 추세지지선이 아직 종가로 안 깨진 것(최근 것부터 keep개)."""
    c, cu = t["_c"], t["_cur"]
    out, seen = [], set()
    f = cu.get("frame")
    if f and f.get("brk") is not None and f.get("blv") is not None:
        out += [("abs", f["brk"], float(f["blv"])), ("trs", f["bL1"], float(c[f["bL1"]]))]; seen.add(f["bL1"])
    for e in reversed([e for e in t["_ev"] if e["type"] == "up" and e.get("blv") is not None]):
        l1 = e.get("bL1", e.get("L1"))
        if len(out) >= 2 * keep or l1 is None or l1 in seen:
            continue
        seen.add(l1)
        if c[e["brk"]:].min() >= c[l1]:
            out += [("abs", e["brk"], float(e["blv"])), ("trs", l1, float(c[l1]))]
    return out


def chart(t: dict | None, index: pd.Index, off: int) -> dict | None:
    """개별 차트용: 추세전환·실패·지금 추세선 (차트 기간 안 위치, 가격)."""
    if not t:
        return None
    c, ti = t["_c"], t["_index"]
    pos = {d: i for i, d in enumerate(index)}
    m = lambda j: None if j is None else (pos.get(ti[j], None) if 0 <= j < len(ti) else None)
    o = lambda j: None if m(j) is None else m(j) - off
    def seg(line, end):
        if not line or m(line[0]) is None or m(end) is None:
            return None
        a, _, sl = line
        return [o(a), round(float(c[a]), 4), o(end), round(float(c[a] * np.exp(sl * (end - a))), 4)]
    ups, fails = [], []
    for e in t["_ev"]:
        if e["type"] == "up" and o(e["i"]) is not None and o(e["i"]) >= 0:
            end = e["brk"] + 8 if e.get("brk") is not None else e["i"]
            ups.append({"at": o(e["i"]), "p0": o(e["line"][0] if e.get("line") else e["P0"]), "hi": o(e.get("hi")), "brk": o(e.get("brk")), "conf": o(e.get("conf")), "line": seg(e.get("line"), min(end, len(c) - 1))})
        if e["type"] == "fail" and e.get("brk") is not None and o(e["brk"]) is not None and o(e["brk"]) >= 0:
            fails.append({"brk": o(e["brk"]), "line": seg(e["line"], min(e["brk"] + 15, len(c) - 1))})
    cu, last = t["_cur"], len(c) - 1
    now = {"stage": cu.get("stage")}
    f = cu.get("frame")
    if f:
        ln = f.get("bline") if f.get("brk") is not None else f.get("line")
        now.update(p0=o(ln[0] if ln else f["P0"]), big=seg(f.get("big"), last), mids=[seg(m, last) for m in f.get("chain") or [] if ln and m[0] != ln[0]], brk=o(f.get("brk")), conf=o(f.get("cp", f.get("conf")) if f.get("conf") is not None else None), hi=o(f.get("hi")) if f.get("brk") is not None else None, line=seg(ln, last))
    if cu.get("ref") is not None and t["state"] == "up":
        now.update(ref=o(cu["ref"]), pk=o(cu.get("pk")), mn=o(cu.get("mn")), cline=seg(cu.get("cl"), last))
    sup = [{"k": k, "at": o(j), "p": round(v, 4)} for k, j, v in supports(t)]
    return {"ups": ups, "fails": fails, "now": now, "sup": sup}


def weekly_lines(close: pd.Series, cfg: dict) -> list | None:
    """주봉·월봉 차트용 추세선 (주봉 종가로 같은 규칙 적용, 판정 표시는 없음). 날짜 기준 선분 목록.
    k: now = 지금 하락 추세선 · low = 그 하락의 최저점(추세지지선) · big = 큰 추세선(시작 고점 기준) · biglow = 큰 추세 최저점 · ref = 추세전환 뒤 지킬 저점"""
    s = close.dropna()
    if len(s) < 60:
        return None
    key = s.index - pd.to_timedelta(s.index.weekday, unit="D")          # 월요일 시작 주 (화면 주봉과 같은 묶음)
    g = s.groupby(key)
    ws = pd.Series(g.last().to_numpy(), index=pd.DatetimeIndex([x.index[-1] for _, x in g]))   # 봉 날짜 = 그 주 마지막 거래일
    c2 = dict(cfg); c2["trend_w"] = int(cfg.get("trend_w_weekly", 3))
    t = analyze(ws, c2)
    if not t:
        return None
    c, idx, w = t["_c"], t["_index"], t["_w"]
    last = len(c) - 1
    D = lambda j: idx[j].strftime("%Y-%m-%d")
    P = lambda v: round(float(v), 2)
    lmax = lambda j: c[j] == c[max(0, j - w):j + w + 1].max()
    out = []
    def line(k, ln):
        if ln:
            a, _, sl = ln
            out.append({"k": k, "d0": D(a), "p0": P(c[a]), "d1": D(last), "p1": P(c[a] * np.exp(sl * (last - a)))})
    def hline(k, j):
        if j is not None and 0 <= j <= last:
            out.append({"k": k, "d0": D(j), "p0": P(c[j]), "d1": D(last), "p1": P(c[j])})
    cur = t["_cur"]; f = cur.get("frame")
    seen = set()                                           # 지난 추세선: 시작 고점마다 가장 최근 것 (회색)
    for e in reversed([e for e in t["_ev"] if e["type"] == "up" and e.get("line")]):
        a, b, sl = e["line"]
        if a in seen or (f and a in (f["P0"], (f.get("bline") or f.get("line") or [None])[0])):
            continue
        seen.add(a); end = min(last, (e.get("brk") or e["i"]) + 3)
        out.append({"k": "past", "d0": D(a), "p0": P(c[a]), "d1": D(end), "p1": P(c[a] * np.exp(sl * (end - a)))})
    if f:
        line("now", f.get("bline") if f.get("brk") is not None else f.get("line"))
        line("big", f.get("big"))
        ln0 = f.get("bline") if f.get("brk") is not None else f.get("line")
        for m in f.get("chain") or []:
            if ln0 and m[0] != ln0[0]:
                line("big", m)
        if f.get("brk") is None:
            hline("low", f.get("L1"))
    for k, j, v in supports(t):
        if j is not None:
            out.append({"k": k, "d0": D(j), "p0": P(v), "d1": D(last), "p1": P(v)})
    if t["state"] == "up":
        hline("ref", cur.get("ref"))
    for m in t["_Ms"]:
        if f and m["P0"] == f["P0"]:
            continue
        a = m["P0"]; hs = [j for j in range(a + w, last - w + 1) if lmax(j)]
        if hs:
            b = max(hs, key=lambda j: np.log(c[j] / c[a]) / (j - a))
            line("big", (a, b, np.log(c[b] / c[a]) / (b - a)))
        if not any(x["k"] == "trs" and x["d0"] == D(m["L1"]) for x in out):
            hline("biglow", m["L1"])
    return out


def _line_from(c: np.ndarray, a: int, w: int = 5, dd: float = 0.10, refail: int = 10 ** 6, hist: list | None = None, big_r: float = 0.5):
    """시작 고점 a에서 긋는 하락 추세선(검은 선·파란 선 공통 기준): 그 뒤 반등 고점들(앞뒤 w일 최고 종가, 시작 고점에서 dd 이상
    내려간 뒤 나온 것)이 모두 선 아래에 오는 가장 완만한 선 — 로그 가격 직선 · 종가.
    종가로 돌파하면 선 고정(돌파 뒤 작은 고점으로 다시 긋지 않음). 단 돌파 직전 저점 이탈(회복 실패)이나
    하락폭 절반 이상 되돌린 큰 반등 고점이 나오면 다시 긋는다. 반환 (닿는 고점 위치, 로그 기울기, 돌파됨 여부) 또는 None."""
    n = len(c); lc = np.log(c)
    L, frz, low0, ib = None, False, None, 0
    for i in range(a + 1, n):
        if frz:
            j = i - w                  # 오늘 확정된 반등 고점
            big = j > a + w and c[j] == c[j - w:i + 1].max() and c[j] - c[a:j].min() >= (c[a] - c[a:j].min()) * big_r
            if (c[i] < low0 and i - ib <= refail) or big:   # 파란 선: 돌파 뒤 refail일 안에 깨지면 가짜 돌파로 보고 다시 긋고, 그 뒤 잠깐 빠지는 것(회복 실패)은 같은 선 유지
                frz = False
            else:
                continue
        hs = [j for j in range(a + w, i - w + 1) if c[j] == c[j - w:j + w + 1].max() and c[a:j].min() <= c[a] * (1 - dd)]
        if not hs:
            continue
        b = max(hs, key=lambda j: (lc[j] - lc[a]) / (j - a))
        L = (b, (lc[b] - lc[a]) / (b - a))
        if lc[i] > lc[a] + L[1] * (i - a):
            frz, low0, ib = True, c[b:i].min(), i
            if hist is not None and (not hist or hist[-1][0] != b):
                hist.append((b, L[1], True, i))   # 돌파된 선(지난 추세선), i = 돌파일
    return None if L is None else (L[0], L[1], frz)


def long_line(close: pd.Series, lookback: int = 250) -> dict | None:
    """추세선(12.23 사용자 확인 기준): 최고점과 그 뒤 고점을 잇고, 그 사이 모든 가격이 선 아래에 오는 선.
    검은 선(장기) = 최근 1년 최고 종가에서 시작. 파란 선(단기) = 검은 선의 마지막(닿는) 고점에서 같은 기준으로 시작.
    날짜 기준 {d0, p0, dt, d1, p1, broken, hide, shorts: [단기 추세선들]}.
    돌파된 선(broken)도 새 장기 추세선이 확인되기 전까지 그대로 유지·표시한다. 1년 최고점 뒤 하락 추세선이 없으면(상승 추세) None(12.23 사용자)."""
    s = close.dropna()
    if len(s) < 60:
        return None
    c, idx = s.to_numpy(dtype=float), s.index
    n = len(c); lc = np.log(c)
    D = lambda j: idx[j].strftime("%Y-%m-%d")
    def pack(a, L):
        b, sl, brk = L[:3]
        return {"d0": D(a), "p0": round(float(c[a]), 2), "dt": D(b), "d1": D(n - 1), "p1": round(float(np.exp(lc[a] + sl * (n - 1 - a))), 2),
                "broken": bool(brk), "hide": False,   # 종가가 선 위로 올라와 돌파된 선도 새 장기 추세선이 확인될 때까지 지우지 않고 유지(12.23 사용자)
                **({"db": D(L[3])} if len(L) > 3 else {})}   # 지난 선: 돌파일(차트에서 돌파 뒤 조금까지만 그림)
    a = max(0, n - lookback) + int(np.argmax(c[max(0, n - lookback):]))
    HL = []
    L = _line_from(c, a, hist=HL, big_r=1 / 3)   # 돌파 뒤 하락폭 1/3 이상 되오른 반등 고점이 확정되면 그 고점으로 장기 선을 다시 긋는다(12.29 사용자, 228790)
    if L is None:
        return None   # 1년 최고점 뒤 하락 추세선이 없음 = 신고가 근처 상승 추세 → 그리지 않음(새 고점 이전으로 거슬러 가지 않음, 12.23 사용자)
    out = pack(a, L)
    # 이전 장기 추세선(돌파된 뒤 더 완만한 새 선으로 바뀜) → 회색 점선(12.23 사용자).
    # 닿는 고점 뒤 20거래일 이상 버틴 선만(최고점 직후 며칠 만에 바뀐 작은 선은 뺌)
    out["prev"] = [pack(a, h) for h in HL if h[0] != L[0] and h[3] - h[0] >= 20]
    # 단기 추세선(파란 선, 12.23 사용자): 장기 추세선의 마지막 고점에서 같은 기준(고점 앞뒤 3일)으로 긋는다.
    # 시작점에서 돌파될 때마다 새로 그어진 선들(가파른 선 → 완만한 선)과 현재 선을 모두 표시한다.
    # (12.29 사용자) 시작점 = 장기 추세선에 닿은 '마지막' 고점: 닿는 고점 뒤에도 선 가까이(선의 3% 이내)까지 올라온
    # 반등 고점(앞뒤 3일 최고 종가)이 있으면 그중 마지막 고점에서 단기 하락 추세가 새로 시작한 것으로 본다(434730 ①②③ → ③).
    # 선을 종가로 돌파한 뒤의 고점은 넣지 않는다.
    def nxt(a0, b0, sl0):   # 선(a0에서 시작, 닿는 고점 b0, 기울기 sl0)의 '마지막으로 닿은 고점'
        ln = lambda j: np.exp(lc[a0] + sl0 * (j - a0))
        jb = next((k for k in range(b0 + 1, n) if c[k] > ln(k) * 1.0001), n)
        st = b0
        jl = b0 + int(np.argmin(c[b0:jb])) if jb > b0 + 1 else jb   # 하락의 최저점: 그 뒤 선까지 되오른 반등(돌파 시도)은 시작점이 아님
        for j in range(b0 + 1, min(n - 3, jb, jl)):   # 앞 고점에서 5% 이상 눌렸다가 다시 선까지 올라온 반등 고점만(바로 옆 작은 흔들림은 같은 고점으로 봄)
            if c[j] >= ln(j) * 0.97 and c[j] == c[j - 3:j + 4].max() and c[st:j].min() <= c[st] * 0.95:
                st = j
        # 쌍봉(12.23 사용자, 0101N0): 닿는 고점 뒤 20거래일 안에 거의 같은 높이(3% 이내)의 고점이 또 나오면 그 뒤 고점도 후보 — 둘 중 늦은 쪽
        for j in range(b0 + 1, min(n - 3, b0 + 21)):
            if j > st and c[j] >= c[b0] * 0.97 and c[j] == c[j - 3:j + 4].max():
                st = j
        return st
    # 계단식(12.29 사용자, 466920 ①②③): 단기 선도 같은 방식으로 — 그 선의 마지막으로 닿은 고점에서 다음 단기 선을 또 긋는다(최대 3단).
    shorts, par_a, par, top = [], a, L, out["p1"]
    for lv in range(1, 4):
        st = nxt(par_a, par[0], par[1])
        if lv > 1 and st <= par_a:
            break
        H = []
        S = _line_from(c, st, w=3, hist=H)
        if S is not None and not S[2] and (not H or H[-1][0] != S[0]):
            H.append(S)
        pr = [(pack(st, h), h) for h in H]
        pr = [(x, h) for x, h in pr if x["p1"] <= top]   # 윗단 선보다 위에 오는 선은 그리지 않음(12.23 사용자)
        if not pr:
            break
        for x, _ in pr:
            x["lv"] = lv
        shorts += [x for x, _ in pr]
        par_a, par, top = st, pr[-1][1], pr[-1][0]["p1"]
    out["shorts"] = shorts
    return out


def _breakout(close: pd.Series, ln: dict) -> dict:
    """선(ln)을 종가로 마지막으로 위로 넘은 날 · 그날 선 가격(절대지지선) · 닿는 고점~돌파 사이 최저 종가(직전 저점 = 추세지지선) · 경과일."""
    s = close.dropna(); c = s.to_numpy(dtype=float); idx = s.index; n = len(c)
    ds = [d.strftime("%Y-%m-%d") for d in idx]
    if ln["d0"] not in ds or ln["dt"] not in ds:
        return {}
    ia, it = ds.index(ln["d0"]), ds.index(ln["dt"])
    if n - 1 <= ia:
        return {}
    v = lambda j: ln["p0"] * (ln["p1"] / ln["p0"]) ** ((j - ia) / (n - 1 - ia))
    k = next((j for j in range(n - 1, it, -1) if c[j] > v(j) and c[j - 1] <= v(j - 1)), None)
    if k is None:
        return {}
    return {"bd": ds[k], "bp": round(float(v(k)), 2), "low": round(float(c[it:k].min()), 2), "days": n - 1 - k}


def _last_break(r: dict, days: pd.Index, bd: str | None) -> dict:
    """장기·단기·지난 추세선 가운데 가장 최근에 종가로 돌파한 날(12.29 사용자: 추세선 돌파 종목만 보기)."""
    ds = [d.strftime("%Y-%m-%d") for d in days]
    c = [(bd, "")] if bd else []
    c += [(x["db"], k) for k, L in (("장기", [r, *(r.get("prev") or [])]), ("단기", r.get("shorts") or [])) for x in L if x.get("db")]
    c = [x for x in c if x[0] in ds]
    if not c:
        return {}
    d = max(x[0] for x in c)
    return {"xd": d, "xn": len(ds) - 1 - ds.index(d)}


def trend_state(close: pd.Series) -> dict:
    """추세 판정(12.23 사용자): 상승추세(1년 최고점 뒤 장기 하락 추세선 없음) · 장기추세전환(마지막 장기 추세선을 종가로
    돌파한 뒤 그 위) · 단기추세전환(마지막 단기 추세선을 돌파한 뒤 그 위) · 하락추세(그 밖). 장단기 모두면 장기추세전환."""
    r = long_line(close)
    if r is None:
        return {"stage": "상승추세"}
    o = _stage(close, r)
    return {**o, **_last_break(r, close.dropna().index, o.get("bd"))}


def _stage(close: pd.Series, r: dict) -> dict:
    c = float(close.dropna().iloc[-1])
    if r["broken"] and c > r["p1"]:
        return {"stage": "장기추세전환", "line": r["p1"], **_breakout(close, r)}
    sh = (r.get("shorts") or [None])[-1]
    if sh and sh["broken"] and c > sh["p1"]:
        return {"stage": "단기추세전환", "line": sh["p1"], **_breakout(close, sh)}
    return {"stage": "하락추세", "line": r["p1"]}
