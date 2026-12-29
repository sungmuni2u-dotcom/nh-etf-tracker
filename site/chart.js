"use strict";
// ETF 가격 차트 (SVG, 외부 라이브러리 없음)
// 패널: 캔들(시가·고가·저가·종가)+이동평균 / 거래대금 / RSI / MACD. 축은 패널마다 하나씩, 가로 축(날짜)은 공유.

const CH = {
  ink: "#191F28", sub: "#5B6573", upT: "#CC2B3A", downT: "#1B64DA", grid: "#EEF0F3", line: "#E5E8EB",
  ma: ["#D4A017", "#1B7F3B", "#4B5563"],          // 이동평균 20 · 60 · 120일선
  high: "#6B7684", trap: "rgba(139,149,161,.16)", run: "rgba(240,68,82,.09)",
  up: "#F04452", down: "#3182F6", bar: "#C9CED6",
  rsi: "#257de0", macd: "#257de0", sig: "#f47230", disp: "#7b5cd6",
};

function niceTicks(min, max, count = 4) {
  if (!isFinite(min) || !isFinite(max)) return [];
  if (min === max) { min -= 1; max += 1; }
  const raw = (max - min) / count;
  const mag = Math.pow(10, Math.floor(Math.log10(raw)));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) || raw;
  const out = [];
  for (let v = Math.ceil(min / step) * step; v <= max + 1e-9; v += step) out.push(+v.toFixed(10));
  return out;
}

const SIG_NAME = { macd: "① MACD 눌림 후 돌파", disparity: "② 이격도 확산", rsi_bull_div: "④ RSI 상승 다이버전스", rsi_bear_div: "③ RSI 하락 다이버전스",
  high_near: "⑤ 신고가 직전", high_first: "⑥ 첫 250일 신고가" };
// 십자선 가로줄: 마우스 높이를 따라가되 차트 칸 범위 안에서만
function crossY(line, yy, top, bottom) {
  if (yy < top || yy > bottom) { line.setAttribute("visibility", "hidden"); return; }
  line.setAttribute("y1", yy); line.setAttribute("y2", yy); line.setAttribute("visibility", "visible");
}
// 십자선 값 꼬리표: 오른쪽 축 = 마우스 높이의 값, 아래 축 = 날짜 (정보창과 별개)
function axTagSvg() {
  const g = (c) => `<g class="${c}"><rect rx="3" height="18" fill="#2B3240"/><text fill="#fff" font-size="11.5" font-weight="600" text-anchor="middle"></text></g>`;
  return `<g class="axt" pointer-events="none" visibility="hidden">${g("ayt")}${g("adt")}${g("adt2")}</g>`;
}
// ps: [{top,h,lo,hi,fmt}] 중 마우스가 있는 칸의 값(눈금을 거꾸로 계산), 칸 밖이면 null
function axVal(ps, yy) {
  const p = ps.find((q) => q && yy >= q.top && yy <= q.top + q.h);
  if (!p) return null;
  const f = (p.top + p.h - yy) / p.h;
  return p.fmt(p.log ? Math.exp(Math.log(p.lo) + f * (Math.log(p.hi) - Math.log(p.lo))) : p.lo + f * (p.hi - p.lo));   // 가격 칸은 로그 눈금
}
const axDate = (s) => (s || "").slice(2, 10).replace(/-/g, ".");
function axTagSet(svg, o) {
  const g = svg.querySelector(".axt"); if (!g) return;
  if (!o) { g.setAttribute("visibility", "hidden"); return; }
  g.setAttribute("visibility", "visible");
  const put = (grp, txt, cx, cy, minW, lo, hi) => {
    if (txt === null || txt === undefined) { grp.setAttribute("visibility", "hidden"); return; }
    grp.setAttribute("visibility", "inherit");
    const t = grp.querySelector("text"), r = grp.querySelector("rect");
    t.textContent = txt;
    const w = Math.max(minW, t.getComputedTextLength() + 10), x0 = Math.max(lo, Math.min(hi - w, cx - w / 2));
    r.setAttribute("x", x0); r.setAttribute("width", w); r.setAttribute("y", cy - 9);
    t.setAttribute("x", x0 + w / 2); t.setAttribute("y", cy + 4);
  };
  put(g.querySelector(".ayt"), o.yt, o.W - o.PR + 2, o.yy, o.PR - 4, o.W - o.PR + 2, o.W);
  put(g.querySelector(".adt"), o.dt, o.xx, o.dy, 0, 0, o.W);
  put(g.querySelector(".adt2"), o.dy2 ? o.dt : null, o.xx, o.dy2, 0, 0, o.W);   // 가격 칸 바로 아래에도 날짜
}
const fmtN = (v, d = 0) => (v === null || v === undefined ? "–" : Number(v).toLocaleString("ko-KR", { maximumFractionDigits: d }));

// '유입 늘어나는 중' 판정 (테마 · 개별 ETF 공통)
// ① 순매수 누계가 20일 평균 위 ② 최근 20일 순매수가 평소 하루 거래 규모(최근 120일 |하루 순매수| 평균)의 2배 넘게 플러스
// ③ 3일 이상 이어진 구간만 — 누계가 평평한데 평균 바로 위에 걸쳐 있거나 1~2일 반짝 걸친 경우는 빼기 위해
function flowOnArr(cum, ma) {
  // 유입 늘어나는 구간: 누계 > 평균선 이고 최근 5일 순매수 > 0 인 날이 3일 이어지면 3일째부터 (지난날을 거슬러 칠하지 않음)
  const ok = (v) => v !== null && v !== undefined;
  const n = cum.length, raw = new Array(n).fill(false), on = new Array(n).fill(false);
  for (let i = 5; i < n; i++)
    raw[i] = ok(cum[i]) && ok(ma[i]) && ok(cum[i - 5]) && cum[i] > ma[i] && cum[i] - cum[i - 5] > 0;
  for (let i = 2; i < n; i++) on[i] = raw[i] && (on[i - 1] || (raw[i - 1] && raw[i - 2]));
  return on;
}
function drawEtfChart(el, c, n) {
  const N = c.dates.length;
  const s = Math.max(0, N - n);
  const sl = (a) => (a || []).slice(s);
  const d = {
    dates: sl(c.dates), open: sl(c.open), high: sl(c.high), low: sl(c.low), close: sl(c.close), value: sl(c.value), rsi: sl(c.rsi), macd: sl(c.macd), sig: sl(c.macd_signal),
    ma: (c.chart_ma || [20, 60, 120]).map((m) => sl(c["ma" + m])).filter((a) => a.length), mal: sl(c["ma" + c.ma_long]), disp: sl(c.disparity),
    high250: sl(c.high250), gap: sl(c.high_gap), lvl: c.disp_level && c.disp_level.length ? sl(c.disp_level) : null, sup: c.disp_sup && c.disp_sup.length ? sl(c.disp_sup) : null,
  };
  const len = d.dates.length;
  if (len < 2) { el.innerHTML = '<div class="empty">차트 자료가 없습니다.</div>'; return; }
  // 날짜별 신호: 보조지표(①②④ 진입, ③ 이탈) + 테마 자금흐름(기준 통과 시작 = 진입, 통과 종료 = 이탈)
  const ev = {};
  const add = (i, e) => { if (i >= s) (ev[i - s] = ev[i - s] || []).push(e); };
  // ③·④ RSI 다이버전스는 날짜 화살표 대신 RSI·주가 추세선으로 그린다 (아래 '다이버전스 추세선')
  Object.entries(c.events || {}).forEach(([k, arr]) => { if (!k.startsWith("rsi_")) arr.forEach((i) => add(i, { k, exit: false, label: SIG_NAME[k] || k })); });
  (c.theme_events || []).forEach((e) => add(e.i, { k: e.type, exit: e.type === "theme_out",
    label: `테마 ${e.type === "theme_out" ? "이탈" : "유입 시작"} · ${e.theme}` }));

  // 구성종목 순매수: 하루 값(억원) → 화면 기간 시작부터 누계와 그 20일 평균
  const flD = sl(c.flow);
  const hasFl = flD.some((v) => v !== null && v !== undefined);
  let facc = 0, fstarted = false;
  const flC = flD.map((v) => { if (v === null || v === undefined) return fstarted ? facc : null; fstarted = true; return (facc += v); });
  const flM = flC.map((_, i) => { const w = flC.slice(Math.max(0, i - 19), i + 1); return i < 19 || w.some((v) => v === null) ? null : w.reduce((a, b) => a + b, 0) / 20; });
  // 유입 늘어나는 날: 누계가 20일 평균 위 (테마 자금흐름 차트와 같은 기준)
  const flOn = flowOnArr(flC, flM);
  const W = Math.max(320, el.clientWidth), PL = 6, PR = 58;
  const panels = [
    { key: "price", h: 250, title: "" },
    { key: "value", h: 56, title: "거래대금 (억원)" },
    ...(hasFl ? [c.flow_kind === "cr"
      ? { key: "flow", h: 104, short: "설정·환매 누계 (억원) · 빨강 = 유입 늘어나는 중", title: "설정·환매 누계 (상장좌수 증감 × NAV · 억원, 늘면 새 돈 유입) · 빨강 = 누계가 20일 평균 위 · 5일 순매수 플러스, 3일째부터 (유입 늘어나는 중)" }
      : c.flow_obv
      ? { key: "flow", h: 104, short: "거래대금 방향 누계 (OBV 방식 · 억원) · 빨강 = 유입 늘어나는 중", title: "거래대금 방향 누계 (OBV 방식: 오른 날 +거래대금 · 내린 날 −거래대금 · 억원, 순매수 자료가 없어 대신 추정) · 빨강 = 누계가 20일 평균 위" }
      : { key: "flow", h: 104, short: "구성종목 순매수 누계 (억원) · 빨강 = 유입 늘어나는 중", title: "구성종목 순매수 누계 (외국인+기관, 이 ETF 비중 반영 · 억원) · 빨강 = 누계가 20일 평균 위 · 5일 순매수 플러스, 3일째부터 (유입 늘어나는 중)" }] : []),
    ...((c.high_gap || []).length ? [{ key: "gap", h: 80, short: "250일 고점 대비 (%) · 0 = 신고가", title: "250일 고점 대비 (%) · 0에 가까워질수록 신고가 근처, 선이 올라가면 괴리가 줄어드는 중(수렴)" }] : []),
    { key: "disp", h: 96, short: `이격도 (${c.ma_long}일선 대비 %) · 저항 ${fmtN(c.disp_level && c.disp_level.length ? c.disp_level[c.disp_level.length - 1] : c.disparity_break, 1)}${c.disp_sup ? ` · 지지 ${fmtN(c.disp_sup[c.disp_sup.length - 1], 1)}` : ""}`, title: `이격도 (${c.ma_long}일선 대비 %) · ${c.disp_level_auto ? `이 ETF 저항 이격도 ${fmtN(c.disp_level ? c.disp_level[c.disp_level.length - 1] : c.disparity_break, 1)} (과거 고점 ${c.disp_level_n}번이 몰린 값의 평균)` : `저항 이격도 기본값 ${c.disparity_break} (고점이 몰린 값을 아직 못 찾음)`}${c.disp_sup ? ` · 지지 이격도 ${fmtN(c.disp_sup[c.disp_sup.length - 1], 1)} ${c.disp_sup_auto ? `(과거 저점 ${c.disp_sup_n}번이 몰린 값의 평균)` : "(기본값)"}` : ""}` },
    { key: "rsi", h: 84, title: "RSI" },
    { key: "macd", h: 92, title: "MACD" },
  ];
  const GAP = 26, XAX = 22;
  let y0 = 8;
  panels.forEach((p) => { p.top = y0 + (p.title ? 14 : 0); y0 = p.top + p.h + GAP; });
  const H = y0 - GAP + XAX;
  const x = (i) => PL + (i / (len - 1)) * (W - PL - PR);
  const step = (W - PL - PR) / (len - 1);
  const parts = [];

  const scale = (p, lo, hi, pad = 0.06) => {
    const r = hi - lo || 1;
    lo -= r * pad; hi += r * pad;
    p.lo = lo; p.hi = hi;
    p.y = (v) => p.top + p.h - ((v - lo) / (hi - lo)) * p.h;
  };
  const path = (arr, y) => {
    let out = "", pen = false;
    arr.forEach((v, i) => {
      if (v === null || v === undefined) { pen = false; return; }
      out += `${pen ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`;
      pen = true;
    });
    return out;
  };
  const yAxis = (p, ticks, fmt) => ticks.forEach((t) => {
    const yy = p.y(t);
    if (yy < p.top - 1 || yy > p.top + p.h + 1) return;
    parts.push(`<line x1="${PL}" x2="${W - PR}" y1="${yy.toFixed(1)}" y2="${yy.toFixed(1)}" stroke="${CH.grid}"/>`);
    parts.push(`<text x="${W - PR + 8}" y="${(yy + 4).toFixed(1)}" font-size="12" fill="${CH.sub}">${fmt(t)}</text>`);
  });
  const title = (p) => p.title && parts.push(`<text x="${PL}" y="${p.top - 5}" font-size="12.5" font-weight="600" fill="${CH.sub}">${W < 640 && p.short ? p.short : p.title}</text>`);

  // 가격
  const P = panels[0];
  const has = (v) => v !== null && v !== undefined;
  const candle = d.open.length === len && d.open.some(has);
  // 봉 하나: 시가·종가가 몸통, 고가·저가가 꼬리. 시가가 없는 날은 종가로 대신한다.
  const O = (i) => (candle && has(d.open[i]) ? d.open[i] : d.close[i]);
  const Hi = (i) => Math.max(O(i), d.close[i], candle && has(d.high[i]) ? d.high[i] : -Infinity);
  const Lo = (i) => Math.min(O(i), d.close[i], candle && has(d.low[i]) ? d.low[i] : Infinity);
  const ok = (i) => has(d.close[i]);
  const pv = [...d.ma.flat().filter(has)];
  // 250일 고점선은 가격 근처(보이는 고가의 +15% 이내)일 때만 눈금 범위에 넣는다. 멀면 위로 잘려 보이지 않는다.
  for (let i = 0; i < len; i++) if (ok(i)) pv.push(Hi(i), Lo(i));
  { const top = Math.max(...pv) * 1.15; d.high250.forEach((v) => { if (has(v) && v <= top) pv.push(v); }); }
  scale(P, Math.min(...pv), Math.max(...pv), 0.08);
  if (Math.min(...pv) > 0) {   // 가격 칸 = 로그 눈금(같은 비율 = 같은 높이) → 로그 기준 추세선이 곧은 직선으로 보임
    const L0 = Math.log(Math.min(...pv)), L1 = Math.log(Math.max(...pv)), r = L1 - L0 || 0.01, a0 = L0 - r * 0.08, a1 = L1 + r * 0.08;
    P.lo = Math.exp(a0); P.hi = Math.exp(a1); P.log = true;
    P.y = (v) => P.top + P.h - ((Math.log(v) - a0) / (a1 - a0)) * P.h;
  }
  // 250일 신고가 돌파 구간: 옅은 빨강 띠 (가격 칸부터 MACD 칸까지 세로로). 띠는 아래에서 모든 칸을 그린 뒤 맨 뒤에 깔도록 따로 모은다.
  const runBands = (c.high_runs || []).map((r) => [Math.max(0, r.from - s), r.to - s]).filter(([, b]) => b >= 0);
  // 돌파 실패 구간: 첫 250일 신고가 뒤 며칠 안에 돌파 전 고점 아래로 밀린 구간을 옅은 회색으로
  (c.traps || []).forEach((t) => {
    const a = Math.max(0, t.from - s), b = t.to - s;
    if (b < 0) return;
    parts.push(`<rect x="${(x(a) - step / 2).toFixed(1)}" y="${P.top}" width="${(x(b) - x(a) + step).toFixed(1)}" height="${P.h}" fill="${CH.trap}"/>`);
    parts.push(`<text x="${x(a).toFixed(1)}" y="${P.top + 24}" font-size="12" fill="${CH.sub}">돌파 실패</text>`);
  });
  yAxis(P, niceTicks(P.lo, P.hi, 5), (t) => fmtN(t, t < 100 ? 2 : 0));
  if (candle) {
    const cw = Math.max(1, Math.min(9, step * 0.66));
    for (let i = 0; i < len; i++) {
      if (!ok(i)) continue;
      const o = O(i), cl = d.close[i];
      const prev = i > 0 && ok(i - 1) ? d.close[i - 1] : o;
      const col = cl > o || (cl === o && cl >= prev) ? CH.up : CH.down;
      const cx = x(i);
      parts.push(`<line x1="${cx.toFixed(1)}" x2="${cx.toFixed(1)}" y1="${P.y(Hi(i)).toFixed(1)}" y2="${P.y(Lo(i)).toFixed(1)}" stroke="${col}" stroke-width="1"/>`);
      const a = P.y(Math.max(o, cl)), b = P.y(Math.min(o, cl));
      parts.push(`<rect x="${(cx - cw / 2).toFixed(1)}" y="${a.toFixed(1)}" width="${cw.toFixed(1)}" height="${Math.max(1, b - a).toFixed(1)}" fill="${col}"/>`);
    }
  } else {
    parts.push(`<path d="${path(d.close, P.y)}" fill="none" stroke="${CH.ink}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>`);
  }
  parts.push(`<path d="${path(d.high250.map((v) => (has(v) && v >= P.lo && v <= P.hi ? v : null)), P.y)}" fill="none" stroke="${CH.high}" stroke-width="1.3" stroke-dasharray="2 3"/>`);
  d.ma.forEach((arr, k) => parts.push(`<path d="${path(arr, P.y)}" fill="none" stroke="${CH.ma[k]}" stroke-width="1.5" stroke-linejoin="round" opacity=".9"/>`));
  // 화살표: 진입은 봉 아래에서 위로(적색), 이탈은 봉 위에서 아래로(청색)
  const arrow = (cx, tip, dir, col) => `<path d="M${cx},${tip} l6,${7 * dir} h-3.5 v${8 * dir} h-5 v${-8 * dir} h-3.5 z" fill="${col}" stroke="#fff" stroke-width="1.2" stroke-linejoin="round"/>`;
  Object.entries(ev).forEach(([i, es]) => {
    i = +i;
    if (!ok(i)) return;
    const cx = x(i).toFixed(1);
    if (es.some((e) => !e.exit)) parts.push(arrow(cx, (P.y(Lo(i)) + 5).toFixed(1), 1, CH.up));
    if (es.some((e) => e.exit)) parts.push(arrow(cx, (P.y(Hi(i)) - 5).toFixed(1), -1, CH.down));
  });
  // N파동 추세: 고점·저점(꼭지)을 잇는 점선 + 추세 전환 지점 (종가 기준)
  // 상승추세전환: 추세전환·회복 실패·지금 추세선 (값은 차트 기간 기준 위치·가격)
  const SHOW_TREND = false;   // 12.23 사용자 요청: 가격 차트의 추세선·수평 지지선·추세 표시 모두 숨김(기준 다시 잡는 중). 다이버전스(보조지표 칸)는 유지
  if (SHOW_TREND && c.trend && c.trend.now) {
    const T0 = c.trend, X = (j) => x(j - s).toFixed(1), Yp = (v) => P.y(v).toFixed(1), cv = (j) => c.close[j];
    const inR = (j) => j !== null && j !== undefined && j >= s && j < s + len && has(cv(j));
    // 추세선 = 로그 가격 기준 직선(같은 % 하락): 두 끝 가격 사이를 비율로 보간해 그린다
    const seg = (L, col, dash) => { if (!L) return; let [a0, ya, b0, yb] = L; if (b0 < s || b0 === a0 || ya <= 0 || yb <= 0) return; const g = (j) => ya * Math.pow(yb / ya, (j - a0) / (b0 - a0)); const j0 = Math.max(a0, s), n = 24, pts = []; for (let k = 0; k <= n; k++) { const j = j0 + (b0 - j0) * k / n; pts.push(`${X(j)},${Yp(g(j))}`); } parts.push(`<polyline points="${pts.join(" ")}" fill="none" stroke="${col}" stroke-width="1.8"${dash ? ` stroke-dasharray="${dash}"` : ""} clip-path="url(#trclip)"/>`); };
    { const yt = Math.min(P.y(P.hi), P.y(P.lo)), yb = Math.max(P.y(P.hi), P.y(P.lo)); parts.push(`<defs><clipPath id="trclip"><rect x="0" y="${yt.toFixed(1)}" width="${W}" height="${(yb - yt).toFixed(1)}"/></clipPath></defs>`); }   // 추세선은 가격 칸 안에서만
    const lab = (j, txt, col, below) => { if (!inR(j)) return; parts.push(`<circle cx="${X(j)}" cy="${Yp(cv(j))}" r="3.6" fill="#fff" stroke="${col}" stroke-width="1.8"/><text x="${X(j)}" y="${(P.y(cv(j)) + (below ? 17 : -9)).toFixed(1)}" font-size="11" font-weight="700" fill="${col}" text-anchor="middle" paint-order="stroke" stroke="#fff" stroke-width="3">${txt}</text>`); };
    (T0.fails || []).forEach((f) => { seg(f.line, "#ADB5BD", "6 4"); lab(f.brk, "회복→실패", "#868E96", true); });
    (T0.ups || []).forEach((u) => {
      seg(u.line, "#ADB5BD"); lab(u.p0, "추세선 시작", "#868E96");   // 지난 추세선 = 회색(주봉·월봉과 같게) lab(u.brk, "추세회복", CH.upT, true); lab(u.conf, "추세확인", CH.downT, true); lab(u.hi, "직전 고점", CH.upT);
      if (u.hi !== null && u.hi !== undefined && (inR(u.hi) || inR(u.at))) { const a0 = Math.max(u.hi, s); parts.push(`<line x1="${X(a0)}" x2="${X(u.at)}" y1="${Yp(cv(u.hi))}" y2="${Yp(cv(u.hi))}" stroke="${CH.upT}" stroke-width="1.3" stroke-dasharray="4 3"/>`); }
      if (inR(u.at)) { const ex = x(u.at - s), ey = P.y(cv(u.at)); parts.push(`<circle cx="${ex.toFixed(1)}" cy="${ey.toFixed(1)}" r="4.5" fill="${CH.up}" stroke="#fff" stroke-width="1.5"/><rect x="${(ex - 29).toFixed(1)}" y="${(ey - 30).toFixed(1)}" width="58" height="18" rx="9" fill="${CH.up}"/><text x="${ex.toFixed(1)}" y="${(ey - 17).toFixed(1)}" font-size="11" font-weight="700" fill="#fff" text-anchor="middle">추세전환</text>`); }
    });
    const nw = T0.now;
    (nw.mids || []).forEach((m) => seg(m, "#495057"));   // 장기 선과 지금 선 사이의 계단식 중간 추세선
    if (nw.big) seg(nw.big, "#495057");   // 장기 추세선: 처음 그은 완만한 선 (하락이 가팔라져 새 추세선을 그은 경우)
    if (nw.line) { seg(nw.line, "#3182F6"); lab(nw.p0, "추세선 시작", "#3182F6"); lab(nw.brk, "추세회복", CH.upT, true); lab(nw.conf, "추세확인", CH.downT, true); }
    // 절대지지선(추세회복 때 돌파한 추세선 가격) · 추세지지선(직전 추세의 최저점): 지금 회복 + 아직 안 깨진 지난 회복
    const used = [];
    (T0.sup || []).filter((q) => q.p >= P.lo && q.p <= P.hi && q.at !== null).sort((m, n) => n.p - m.p).forEach((q) => {
      const col = q.k === "abs" ? "#7048E8" : "#495057", dy = q.k === "abs" ? -5 : 14, a0 = Math.max(q.at, s), xs = x(a0 - s), xr = x(len - 1), yy = P.y(q.p);
      parts.push(`<line x1="${xs.toFixed(1)}" x2="${xr.toFixed(1)}" y1="${yy.toFixed(1)}" y2="${yy.toFixed(1)}" stroke="${col}" stroke-width="2.4"/>`);   // 실선 · 굵게 (12.23)
      const left = xr - xs > 150, tx = left ? xs + 4 : xr; let ty = yy + dy;
      for (let k = 0; k < 6 && used.some((u) => Math.abs(u.y - ty) < 12 && Math.abs(u.x - tx) < 130); k++) ty += dy > 0 ? 12 : -12;
      used.push({ x: tx, y: ty });
      parts.push(`<text x="${tx.toFixed(1)}" y="${ty.toFixed(1)}" font-size="11" font-weight="700" fill="${col}" text-anchor="${left ? "start" : "end"}" paint-order="stroke" stroke="#fff" stroke-width="3">${q.k === "abs" ? "절대지지선" : "추세지지선"} ${fmtN(q.p, q.p < 100 ? 2 : 0)}</text>`);
    });
    if (nw.hi !== null && nw.hi !== undefined && nw.conf !== null && nw.conf !== undefined) {   // 추세확인 중: 넘으면 추세전환인 직전 고점
      const a0 = Math.max(nw.hi, s); lab(nw.hi, "직전 고점", CH.upT); parts.push(`<line x1="${X(a0)}" x2="${X(s + len - 1)}" y1="${Yp(cv(nw.hi))}" y2="${Yp(cv(nw.hi))}" stroke="${CH.upT}" stroke-width="1.3" stroke-dasharray="4 3"/><text x="${X(s + len - 1)}" y="${(P.y(cv(nw.hi)) - 6).toFixed(1)}" font-size="11" font-weight="700" fill="${CH.upT}" text-anchor="end" paint-order="stroke" stroke="#fff" stroke-width="3">직전 고점 (종가로 넘으면 추세전환)</text>`); }
    if (nw.ref !== undefined && nw.ref !== null) {
      const a0 = Math.max(nw.ref, s); parts.push(`<line x1="${X(a0)}" x2="${X(s + len - 1)}" y1="${Yp(cv(nw.ref))}" y2="${Yp(cv(nw.ref))}" stroke="#3182F6" stroke-width="1.3" stroke-dasharray="4 3"/><text x="${X(s + len - 1)}" y="${(P.y(cv(nw.ref)) + 15).toFixed(1)}" font-size="11" font-weight="700" fill="#3182F6" text-anchor="end" paint-order="stroke" stroke="#fff" stroke-width="3">지킬 저점 (종가로 깨면 하락 추세)</text>`);
      if (nw.cline) { seg(nw.cline, "#12B886"); lab(nw.mn, "눌림 저점", "#12B886", true); }
    }
  }

  // 장기 하락 추세선(검은 선, 12.23 사용자 확인 기준): 1년 최고 종가 → 그 뒤 반등 고점들 위를 지나는 가장 완만한 선(로그·종가)
  const TL0 = c.trend_long;
  trLines(TL0).forEach(([TL, tcol, dash], q) => {   // 검은 선 = 장기, 파란 선 = 단기(검은 선의 마지막 고점에서 같은 기준)
    if (!TL || TL.hide) return;   // 돌파된 선(지난 추세선)은 지움
    const ia = c.dates.indexOf(TL.d0), ib = c.dates.indexOf(TL.d1);
    if (ia >= 0 && ib > ia && ib >= s) {
      const g = (j) => TL.p0 * Math.pow(TL.p1 / TL.p0, (j - ia) / (ib - ia)), j0 = Math.max(ia, s), pts = [];
      const idb = dash && TL.db ? c.dates.indexOf(TL.db) : -1, je = idb > 0 ? Math.min(ib, idb + 15) : ib;   // 지난 선은 돌파 뒤 15거래일까지만
      if (je < j0) return;
      for (let k = 0; k <= 24; k++) { const j = j0 + (je - j0) * k / 24; pts.push(`${x(j - s).toFixed(1)},${P.y(g(j)).toFixed(1)}`); }
      const yt = Math.min(P.y(P.hi), P.y(P.lo)), yb = Math.max(P.y(P.hi), P.y(P.lo));
      parts.push(`<defs><clipPath id="tlclip${q}"><rect x="0" y="${yt.toFixed(1)}" width="${W}" height="${(yb - yt).toFixed(1)}"/></clipPath></defs><polyline points="${pts.join(" ")}" fill="none" stroke="${tcol}" stroke-width="${dash ? 1.3 : 1.8}"${dash ? ' stroke-dasharray="5 4"' : ""} clip-path="url(#tlclip${q})"/>`);
    }
  });

  // 거래대금
  const pk = (k) => panels.find((q) => q.key === k);
  const V = pk("value");
  const vv = d.value.filter((v) => v !== null && v !== undefined);
  scale(V, 0, Math.max(...vv, 1), 0);
  title(V);
  yAxis(V, [V.hi], (t) => fmtN(t));
  const bw = Math.max(1, Math.min(8, step * 0.62));
  d.value.forEach((v, i) => {
    if (!v) return;
    const yy = V.y(v);
    parts.push(`<rect x="${(x(i) - bw / 2).toFixed(1)}" y="${yy.toFixed(1)}" width="${bw.toFixed(1)}" height="${(V.top + V.h - yy).toFixed(1)}" rx="${bw > 3 ? 1.5 : 0}" fill="${i === len - 1 ? CH.ink : CH.bar}"/>`);
  });

  // 250일 고점 대비 괴리(%): 0선 = 신고가, 점선 = 근접 기준
  const G = pk("gap");
  if (G) {
    const gv = d.gap.filter(has);
    const nh = -((typeof D !== "undefined" && D.settings && D.settings.signal.near_high_pct) || 10);
    if (gv.length) {
      scale(G, Math.min(nh, ...gv), 0, 0.08);
      title(G);
      yAxis(G, niceTicks(G.lo, G.hi, 3).filter((t) => t < -0.5 && Math.abs(G.y(t) - G.y(nh)) >= 12), (t) => fmtN(t, 0));
      let a = "", pen = false, first = null, lastI = null;
      d.gap.forEach((v, i) => { if (!has(v)) return; if (first === null) first = i; lastI = i; a += `${pen ? "L" : "M"}${x(i).toFixed(1)},${G.y(v).toFixed(1)}`; pen = true; });
      if (first !== null) parts.push(`<path d="${a}L${x(lastI).toFixed(1)},${G.y(0)}L${x(first).toFixed(1)},${G.y(0)}Z" fill="rgba(123,92,214,.10)"/>`);
      parts.push(`<line x1="${PL}" x2="${W - PR}" y1="${G.y(0)}" y2="${G.y(0)}" stroke="${CH.up}" stroke-width="1.2"/>`);
      parts.push(`<text x="${W - PR + 8}" y="${G.y(0) + 4}" font-size="12" fill="${CH.upT}">0</text>`);
      parts.push(`<line x1="${PL}" x2="${W - PR}" y1="${G.y(nh)}" y2="${G.y(nh)}" stroke="#B0B8C1" stroke-dasharray="3 3"/>`);
      parts.push(`<text x="${W - PR + 8}" y="${G.y(nh) + 4}" font-size="12" fill="${CH.sub}">${nh}</text>`);
      parts.push(`<path d="${path(d.gap, G.y)}" fill="none" stroke="${CH.disp}" stroke-width="1.5"/>`);
    }
  }

  // 이격도
  // 구성종목 순매수 누계 (테마 자금흐름 차트와 같은 방식)
  const FL = pk("flow");
  if (FL) {
    const vals = [...flC, ...flM, 0].filter((v) => v !== null && v !== undefined);
    scale(FL, Math.min(...vals), Math.max(...vals));
    title(FL);
    yAxis(FL, niceTicks(FL.lo, FL.hi, 3), (t) => fmtN(t));
    parts.push(`<line x1="${PL}" x2="${W - PR}" y1="${FL.y(0).toFixed(1)}" y2="${FL.y(0).toFixed(1)}" stroke="#9AA3B2" stroke-dasharray="3 3"/>`);
    // 누계와 평균 사이: 위면 빨강(유입 늘어나는 중), 아래면 파랑
    for (let i = 1; i < len; i++) {
      const a0 = flC[i - 1], a1 = flC[i], m0 = flM[i - 1], m1 = flM[i];
      if ([a0, a1, m0, m1].some((v) => v === null)) continue;
      const up = a0 + a1 >= m0 + m1;
      parts.push(`<path d="M${x(i - 1).toFixed(1)},${FL.y(a0).toFixed(1)}L${x(i).toFixed(1)},${FL.y(a1).toFixed(1)}L${x(i).toFixed(1)},${FL.y(m1).toFixed(1)}L${x(i - 1).toFixed(1)},${FL.y(m0).toFixed(1)}Z" fill="${up ? "rgba(240,68,82,.28)" : "rgba(49,130,246,.20)"}"/>`);
    }
    const lineOf = (arr) => { let s = "", pen = false; arr.forEach((v, i) => { if (v === null) { pen = false; return; } s += `${pen ? "L" : "M"}${x(i).toFixed(1)},${FL.y(v).toFixed(1)}`; pen = true; }); return s; };
    parts.push(`<path d="${lineOf(flM)}" fill="none" stroke="${CH.sig}" stroke-width="1.4" stroke-dasharray="5 3"/>`);
    parts.push(`<path d="${lineOf(flC)}" fill="none" stroke="${CH.ink}" stroke-width="1.4"/>`);
    // 유입 늘어나는 구간이 시작된 날 ▲ 유입 전환 · 끝난 날 ▼ 유입 둔화 — 긴 기간은 띠 색으로만
    let lastLbl = -1e9;
    if (step >= 4) flOn.forEach((v, i) => {
      if (i === 0 || v === flOn[i - 1] || flM[i] === null || flM[i - 1] === null) return;
      const cx = x(i).toFixed(1), yy = FL.y(flC[i]);
      const tx = Math.min(W - PR - 24, Math.max(PL + 24, +cx));
      const lbl = v && tx - lastLbl >= 60; if (lbl) lastLbl = tx;
      const ly = yy + 26 <= FL.top + FL.h + 4 ? yy + 26 : Math.max(FL.top + 10, yy - 12);   // 아래에 자리가 없으면 선 위에
      if (v) parts.push(`<path d="M${cx},${(yy + 5).toFixed(1)} l5,9 h-10 z" fill="${CH.up}" stroke="#fff" stroke-width="1.1"/>` + (lbl ? `<text x="${tx.toFixed(1)}" y="${ly.toFixed(1)}" font-size="12" font-weight="700" fill="${CH.upT}" text-anchor="middle" paint-order="stroke" stroke="#fff" stroke-width="3">유입 전환</text>` : ""));
      else parts.push(`<path d="M${cx},${(yy - 5).toFixed(1)} l5,-9 h-10 z" fill="${CH.down}" stroke="#fff" stroke-width="1.1"/>`);
    });
  }

  const Dp = pk("disp");
  const dv = d.disp.filter(has);
  // ETF별 저항 이격도: 날짜마다 그날까지 확인된 값(계단선). 아래 점선은 저항값 - band ('아래에서 움직임' 기준)
  const band = c.disparity_band || 1;
  const lvl = d.lvl || d.disp.map(() => c.disparity_break || 112);
  const brk = lvl[len - 1];
  const lv = lvl.filter(has);
  const sup = d.sup, sv = sup ? sup.filter(has) : [], sLast = sup ? sup[len - 1] : null;
  scale(Dp, Math.min(100, ...dv, ...sv), Math.max(...lv, ...dv), 0.08);
  title(Dp);
  // 눈금 글자가 저항값 글자와 겹치지 않게 14px 이상 떨어진 것만
  yAxis(Dp, niceTicks(Dp.lo, Dp.hi, 4).filter((t) => Math.abs(Dp.y(t) - Dp.y(brk)) >= 14 && (!has(sLast) || Math.abs(Dp.y(t) - Dp.y(sLast)) >= 14)), (t) => fmtN(t));
  const stepPath = (arr, off) => { let o = ""; arr.forEach((v, i) => { if (!has(v)) return; const yy = Dp.y(v - off).toFixed(1); o += i === 0 || !has(arr[i - 1]) ? `M${x(i).toFixed(1)},${yy}` : `L${x(i).toFixed(1)},${Dp.y(arr[i - 1] - off).toFixed(1)}L${x(i).toFixed(1)},${yy}`; }); return o; };
  // 저항·지지 이격도 위·아래 음영은 그리지 않음(12.23 사용자 요청)
  parts.push(`<line x1="${PL}" x2="${W - PR}" y1="${Dp.y(100)}" y2="${Dp.y(100)}" stroke="#8B95A1"/>`);
  parts.push(`<path d="${stepPath(lvl, band)}" fill="none" stroke="#B0B8C1" stroke-dasharray="3 3"/>`);
  parts.push(`<path d="${stepPath(lvl, 0)}" fill="none" stroke="${CH.up}" stroke-width="1.2" stroke-dasharray="4 3"/>`);   // 저항 이격도: 빨간 점선
  parts.push(`<text x="${W - PR + 8}" y="${Dp.y(brk) + 4}" font-size="12" fill="${CH.upT}">${fmtN(brk, 1)}</text>`);
  if (sup) {
    parts.push(`<path d="${stepPath(sup, 0)}" fill="none" stroke="${CH.down}" stroke-width="1.2" stroke-dasharray="4 3"/>`);   // 지지 이격도: 파란 점선
    parts.push(`<text x="${W - PR + 8}" y="${Dp.y(sLast) + 4}" font-size="12" fill="${CH.downT}">${fmtN(sLast, 1)}</text>`);
  }
  parts.push(`<path d="${path(d.disp, Dp.y)}" fill="none" stroke="${CH.disp}" stroke-width="1.6"/>`);

  // RSI
  const R = pk("rsi");
  scale(R, 0, 100, 0);
  title(R);
  const rHi = c.rsi_overbought || 70, rLo = c.rsi_oversold || 30;
  parts.push(`<rect x="${PL}" y="${R.y(rHi)}" width="${W - PL - PR}" height="${R.y(rLo) - R.y(rHi)}" fill="#F7F8FA"/>`);
  [rLo, rHi].forEach((t) => {
    parts.push(`<line x1="${PL}" x2="${W - PR}" y1="${R.y(t)}" y2="${R.y(t)}" stroke="#B0B8C1" stroke-dasharray="3 3"/>`);
    parts.push(`<text x="${W - PR + 8}" y="${R.y(t) + 4}" font-size="12" fill="${CH.sub}">${t}</text>`);
  });
  parts.push(`<path d="${path(d.rsi, R.y)}" fill="none" stroke="${CH.rsi}" stroke-width="1.6"/>`);

  // 다이버전스 추세선 (긴 구간): 과매수 하락 다이버전스(청색) · 과매도 상승 다이버전스(적색)
  // RSI 칸·이격도 칸에만 지표 고점(저점)끼리 실선으로 그린다(가격 칸에는 그리지 않음). 화면 밖에서 시작하면 잘라서 보여 준다.
  const divs = [], priceDone = new Set();
  const drawDiv = (dl) => {
    const [p1, p2] = dl.price.map((i) => i - s), [q1, q2] = (dl.pt || dl.rsi || dl.price).map((i) => i - s);
    if (Math.max(p2, q2) < 0) return;
    if ([p1, p2, q1, q2].some((i) => i + s < 0 || i + s >= N)) return;
    const col = dl.type === "bear" ? CH.down : CH.up;
    const src = dl.ind === "disp" ? c.disparity : dl.ind === "macd" ? c.macd : c.rsi, Pn = dl.ind === "disp" ? Dp : dl.ind === "macd" ? pk("macd") : R;
    const iv = (i) => src[i + s], cv = (i) => c.close[i + s];
    if (iv(q1) == null || iv(q2) == null) return;
    const seg = (xa, ya, xb, yb, dash) => `<line x1="${x(xa).toFixed(1)}" y1="${ya.toFixed(1)}" x2="${x(xb).toFixed(1)}" y2="${yb.toFixed(1)}" stroke="${col}" stroke-width="2.2" stroke-linecap="round"/>`;
    const dot = (xi, yy) => xi >= 0 ? `<circle cx="${x(xi).toFixed(1)}" cy="${yy.toFixed(1)}" r="3.5" fill="${col}" stroke="#fff" stroke-width="1.5"/>` : "";
    divs.push(seg(q1, Pn.y(iv(q1)), q2, Pn.y(iv(q2))), dot(q1, Pn.y(iv(q1))), dot(q2, Pn.y(iv(q2))));
  };
  (c.div_lines || []).filter((dl) => dl.ind !== "macd").forEach(drawDiv);
  parts.push(`<defs><clipPath id="plotclip"><rect x="${PL}" y="0" width="${W - PL - PR}" height="${H}"/></clipPath></defs><g clip-path="url(#plotclip)">${divs.join("")}</g>`);

  // MACD
  const M = pk("macd");
  const mv = [...d.macd, ...d.sig].filter((v) => v !== null && v !== undefined);
  scale(M, Math.min(0, ...mv), Math.max(0, ...mv), 0.1);
  title(M);
  const hw = Math.max(1, Math.min(6, step * 0.55));
  d.macd.forEach((m, i) => {
    const g = d.sig[i];
    if (m === null || g === null) return;
    const h = m - g, a = M.y(Math.max(0, h)), b = M.y(Math.min(0, h));
    parts.push(`<rect x="${(x(i) - hw / 2).toFixed(1)}" y="${a.toFixed(1)}" width="${hw.toFixed(1)}" height="${Math.max(0.5, b - a).toFixed(1)}" fill="${h >= 0 ? CH.up : CH.down}" opacity=".28"/>`);
  });
  parts.push(`<line x1="${PL}" x2="${W - PR}" y1="${M.y(0)}" y2="${M.y(0)}" stroke="#8B95A1" stroke-width="1"/>`);
  parts.push(`<text x="${W - PR + 8}" y="${M.y(0) + 4}" font-size="12" fill="${CH.sub}">0</text>`);
  parts.push(`<path d="${path(d.sig, M.y)}" fill="none" stroke="${CH.sig}" stroke-width="1.5"/>`);
  parts.push(`<path d="${path(d.macd, M.y)}" fill="none" stroke="${CH.macd}" stroke-width="1.8"/>`);
  divs.length = 0;
  (c.div_lines || []).filter((dl) => dl.ind === "macd").forEach(drawDiv);   // MACD 칸 눈금이 정해진 뒤에 그린다
  if (divs.length) parts.push(`<g clip-path="url(#plotclip)">${divs.join("")}</g>`);

  // 날짜 축
  const xt = Math.min(6, Math.floor((W - PL - PR) / 90));
  for (let k = 0; k <= xt; k++) {
    const i = Math.round((k / xt) * (len - 1));
    const ds = d.dates[i];
    parts.push(`<text x="${x(i).toFixed(1)}" y="${H - 6}" font-size="12" fill="${CH.sub}" text-anchor="${k === 0 ? "start" : k === xt ? "end" : "middle"}">${ds.slice(2, 4)}.${ds.slice(5, 7)}.${ds.slice(8, 10)}</text>`);
  }

  const bandSvg = runBands.map(([a, b]) => `<rect x="${(x(a) - step / 2).toFixed(1)}" y="${panels[0].top}" width="${(x(b) - x(a) + step).toFixed(1)}" height="${(M.top + M.h - panels[0].top).toFixed(1)}" fill="${CH.run}"/>`
    + `<text x="${(x(a) + 2).toFixed(1)}" y="${panels[0].top + 11}" font-size="12" font-weight="700" fill="${CH.upT}">250일 신고가</text>`).join("");
  const fb = document.getElementById("cflowbadge");
  if (fb) {
    let n = 0; for (let i = len - 1; i >= 0 && flOn[i] === flOn[len - 1]; i--) n++;
    fb.innerHTML = hasFl && flM[len - 1] !== null ? (flOn[len - 1] ? `<span class="badge b-up">유입 늘어나는 중 · ${n}일째</span>` : `<span class="badge">유입 둔화 · ${n}일째</span>`) : "";
  }
  el.innerHTML = `<div class="chart-wrap" style="position:relative">
    <svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="${c.name} 가격 차트">${bandSvg}${parts.join("")}
      <line class="xh" x1="0" x2="0" y1="${panels[0].top}" y2="${M.top + M.h}" stroke="#191F28" stroke-opacity=".35" stroke-dasharray="3 3" visibility="hidden"/>
      <line class="yh" x1="${PL}" x2="${W - PR}" y1="0" y2="0" stroke="#191F28" stroke-opacity=".35" stroke-dasharray="3 3" visibility="hidden"/>
      ${axTagSvg()}<rect class="hit" x="${PL}" y="0" width="${W - PL - PR}" height="${H}" fill="transparent"/>
    </svg>
    <div class="tip fixed tg" hidden></div></div>`;
  const AXF = { price: (v) => fmtN(v, P.hi >= 1000 ? 0 : 2), value: (v) => fmtN(v, 1) + "억", flow: (v) => fmtN(v, 0) + "억", gap: (v) => fmtN(v, 1) + "%", disp: (v) => fmtN(v, 1), rsi: (v) => fmtN(v, 1), macd: (v) => fmtN(v, 2) };
  panels.forEach((p) => { p.fmt = AXF[p.key] || ((v) => fmtN(v, 2)); });

  const svg = el.querySelector("svg"), tip = el.querySelector(".tip"), xh = el.querySelector(".xh"), yh = el.querySelector(".yh");
  const show = (evt) => {
    const r = svg.getBoundingClientRect();
    const px = evt.clientX - r.left;
    const i = Math.max(0, Math.min(len - 1, Math.round((px - PL) / step)));
    const cx = x(i);
    // 정보창은 캔들(그날 고가~저가) 위에 마우스가 있을 때만 (손가락은 여유를 더 줌)
    const tol = evt.pointerType === "touch" ? 14 : 4, py = evt.clientY - r.top;
    const onC = has(d.close[i]) && Math.abs(px - cx) <= Math.max(step / 2, 3) + tol / 2 && py >= P.y(Hi(i)) - tol && py <= P.y(Lo(i)) + tol;
    xh.setAttribute("x1", cx); xh.setAttribute("x2", cx); xh.setAttribute("visibility", "visible");
    crossY(yh, evt.clientY - r.top, panels[0].top, M.top + M.h);
    axTagSet(svg, { W, PR, yy: evt.clientY - r.top, yt: axVal(panels.filter((p) => p.y), evt.clientY - r.top), xx: cx, dt: axDate(d.dates[i]), dy: H - 10, dy2: P.top + P.h + 11 });
    if (!onC) { tip.hidden = true; return; }   // 날짜·오른쪽 축 값은 항상, 정보창은 캔들 위에서만
    const prev = i > 0 ? d.close[i - 1] : null;
    const chg = prev ? ((d.close[i] / prev - 1) * 100) : null;
    // 정보창: 시가·고가 / 저가·종가는 2쌍, 나머지는 '이름 | 값' 한 줄씩 (값 칸 왼쪽 정렬)
    const cl = (q) => (q > 0 ? "up" : q < 0 ? "down" : "");
    const k = (lbl, col, m = "") => `<span class="k${m}">${col ? `<i style="background:${col}"></i>` : ""}${lbl}</span>`;
    const one = (lbl, val, col, m = "") => `${k(lbl, col, m)}<span class="v s3${m}">${val}</span>`;  // m=" mx": 휴대폰에서는 숨김
    tip.innerHTML = `<b>${d.dates[i]}</b>
      ${candle ? `${k("시가", null, " mx")}<span class="v mx">${fmtN(O(i), 2)}</span>${k("고가", null, " mx")}<span class="v mx">${fmtN(Hi(i), 2)}</span>
      ${k("저가", null, " mx")}<span class="v mx">${fmtN(Lo(i), 2)}</span>` : ""}${k("종가")}<span class="v${candle ? " s3m" : " s3"}"><b>${fmtN(d.close[i], 2)}</b>${chg === null ? "" : ` <span class="${cl(chg)}">${chg > 0 ? "+" : ""}${chg.toFixed(2)}%</span>`}</span>
      <span class="hr"></span>
      ${(c.chart_ma || [20, 60, 120]).map((m, j) => d.ma[j] ? one(`${m}일선`, fmtN(d.ma[j][i], 2), CH.ma[j]) : "").join("")}
      ${one("250일 고점", `${fmtN(d.high250[i], 2)}`, CH.high, " mx")}
      ${has(d.gap[i]) ? one("250일 고점 대비", `<b>${fmtN(d.gap[i], 1)}%</b>${i >= 20 && has(d.gap[i - 20]) ? ` <span class="faint">(20일 전 ${fmtN(d.gap[i - 20], 1)}%)</span>` : ""}`) : ""}
      ${one("거래대금", `${fmtN(d.value[i], 1)}억`, null, " mx")}
      ${hasFl && flC[i] !== null ? one(c.flow_kind === "cr" ? "설정·환매 (하루)" : c.flow_obv ? "거래대금 방향 (하루)" : "순매수 (하루)", `<span class="${cl(flD[i])}">${flD[i] > 0 ? "+" : ""}${fmtN(flD[i], 1)}억</span>`) + one(c.flow_kind === "cr" ? "설정·환매 (누계 / 20일 평균)" : c.flow_obv ? "방향 누계 / 20일 평균" : "순매수 (누계 / 20일 평균)", `${fmtN(flC[i], 0)} / ${fmtN(flM[i], 0)}억${flOn[i] ? ' <span class="up">· 유입 늘어나는 중</span>' : ""}`, null, " mx") : ""}
      <span class="hr"></span>
      ${one(`이격도 기준 (${c.ma_long}일선)`, fmtN(d.mal[i], 2), null, " mx")}
      ${one(`이격도`, `${fmtN(d.disp[i], 1)} <span class="faint">/ 저항 ${fmtN(lvl[i], 1)}${sup ? ` · 지지 ${fmtN(sup[i], 1)}` : ""}</span>`)}
      ${one("RSI", fmtN(d.rsi[i], 1))}
      ${one("MACD / 시그널", `${fmtN(d.macd[i], 2)} / ${fmtN(d.sig[i], 2)}`, null, " mx")}
      ${(ev[i] || []).map((e) => `<span class="sig"><span class="${e.exit ? "down" : "up"}">${e.exit ? "↓ 테마 이탈" : "↑ 강세 전환"} · ${e.label}</span></span>`).join("")}`;
    tip.classList.toggle("at-r", evt.clientX - r.left < r.width / 2);  // 마우스가 왼쪽이면 정보창은 오른쪽 위, 오른쪽이면 왼쪽 위
    tip.hidden = false;
  };
  const hide = () => { tip.hidden = true; xh.setAttribute("visibility", "hidden"); yh.setAttribute("visibility", "hidden"); axTagSet(svg, null); };
  const hit = el.querySelector(".hit");
  hit.addEventListener("pointermove", show);
  hit.addEventListener("pointerdown", show);
  hit.addEventListener("pointerleave", hide);
}

// 테마 화면: 위 칸 = 테마 주가 봉(%), 아래 칸 = 외국인·기관 순매수 누계(억원)와 그 20일 이동평균. 가로축(날짜)은 공유.
// 핵심은 '순매수가 늘어나는 구간'이 한눈에 보이는 것: 누계가 20일 평균 위에 있는 날을 두 칸 모두 옅은 빨강 띠로 칠하고,
// 누계와 평균 사이를 위면 빨강 · 아래면 파랑으로 채우며, 평균을 위로 뚫은 날(유입 전환)에 ▲ 표시를 단다.
const TF = { flow: "#191F28", ma: "#f47230", inBand: "rgba(240,68,82,.08)", inFill: "rgba(240,68,82,.30)", outFill: "rgba(49,130,246,.22)" };
function themeFlowState(t) {
  const f = t.flow_cum || [], fm = t.flow_cum_ma || [];
  const on = flowOnArr(f, fm);
  let days = 0;
  for (let i = on.length - 1; i >= 0 && on[i] === on[on.length - 1]; i--) days++;
  return { on, now: on[on.length - 1], days };
}
function drawThemeFlow(el, t) {
  const f = t.flow_cum || [], fm = t.flow_cum_ma || [], dates = t.flow_dates || [];
  const ohlc = t.price_ohlc || (t.price_pct || []).map((v) => [v, v, v, v]);
  const len = f.length;
  if (len < 2) { el.innerHTML = '<div class="empty">순매수 자료가 없습니다.</div>'; return; }
  const hasP = ohlc.length === len, hasM = fm.length === len;
  const ok = (v) => v !== null && v !== undefined;
  const W = Math.max(320, el.clientWidth), PL = 8, PR = 76, XAX = 22;
  const PP = { top: 18, h: hasP ? 150 : 0 }, FP = { top: (hasP ? 18 + 150 + 30 : 18), h: 150 };
  const H = FP.top + FP.h + XAX;
  const x = (i) => PL + (i / (len - 1)) * (W - PL - PR);
  const step = (W - PL - PR) / (len - 1);
  const rng = (arr, zero) => { arr = arr.filter(ok); let lo = Math.min(...(zero ? [0] : []), ...arr), hi = Math.max(...(zero ? [0] : []), ...arr); const r = hi - lo || 1; return [lo - r * 0.08, hi + r * 0.08]; };
  const [plo, phi] = hasP ? rng(ohlc.flat(), true) : [0, 1], [flo, fhi] = rng([...f, ...(hasM ? fm : [])], true);
  const py = (v) => PP.top + (1 - (v - plo) / (phi - plo)) * PP.h;
  const fy = (v) => FP.top + (1 - (v - flo) / (fhi - flo)) * FP.h;
  const st = themeFlowState(t);
  const parts = [];
  // ① 유입 구간 띠 (두 칸 모두)
  let i0 = null;
  st.on.concat([false]).forEach((v, i) => {
    if (v && i0 === null) i0 = i;
    if (!v && i0 !== null) {
      const a = x(i0) - step / 2, b = x(i - 1) + step / 2;
      parts.push(`<rect x="${Math.max(PL, a).toFixed(1)}" y="${PP.top}" width="${(Math.min(W - PR, b) - Math.max(PL, a)).toFixed(1)}" height="${(FP.top + FP.h - PP.top).toFixed(1)}" fill="${TF.inBand}"/>`);
      i0 = null;
    }
  });
  // 눈금 (오른쪽)
  const axis = (P, lo, hi, y, fmt) => niceTicks(lo, hi, 3).forEach((v) => {
    const yy = y(v);
    if (yy < P.top - 1 || yy > P.top + P.h + 1) return;
    parts.push(`<line x1="${PL}" x2="${W - PR}" y1="${yy.toFixed(1)}" y2="${yy.toFixed(1)}" stroke="${CH.grid}"/>`);
    parts.push(`<text x="${W - PR + 8}" y="${(yy + 4).toFixed(1)}" font-size="12" fill="${CH.sub}">${fmt(v)}</text>`);
  });
  const ttl = (P, txt) => parts.push(`<text x="${PL}" y="${P.top - 6}" font-size="12.5" font-weight="600" fill="${CH.sub}">${txt}</text>`);
  // ② 위 칸: 테마 주가 봉
  if (hasP) {
    ttl(PP, "테마 주가 (기간 시작 대비 %, 테마 ETF 평균)");
    axis(PP, plo, phi, py, (v) => `${v > 0 ? "+" : ""}${fmtN(v, 1)}%`);
    parts.push(`<line x1="${PL}" x2="${W - PR}" y1="${py(0).toFixed(1)}" y2="${py(0).toFixed(1)}" stroke="#9AA3B2" stroke-dasharray="3 3"/>`);
    const cw = Math.max(1.5, Math.min(9, step * 0.62));
    ohlc.forEach(([o, h, l, c], i) => {
      const prev = i > 0 ? ohlc[i - 1][3] : o;
      const col = c > o || (c === o && c >= prev) ? CH.up : CH.down;
      const cx = x(i);
      parts.push(`<line x1="${cx.toFixed(1)}" x2="${cx.toFixed(1)}" y1="${py(h).toFixed(1)}" y2="${py(l).toFixed(1)}" stroke="${col}" stroke-width="1"/>`);
      const a = py(Math.max(o, c)), b = py(Math.min(o, c));
      parts.push(`<rect x="${(cx - cw / 2).toFixed(1)}" y="${a.toFixed(1)}" width="${cw.toFixed(1)}" height="${Math.max(1, b - a).toFixed(1)}" fill="${col}"/>`);
    });
  }
  // ③ 아래 칸: 순매수 누계 · 20일 평균 · 사이 채움
  const fnm = t.flow_src === "cr" ? "설정·환매 누계" : "외국인·기관 순매수 누계";
  ttl(FP, W < 640 ? `${fnm} (억원) · 빨강 = 유입 늘어나는 중` : `${fnm}${t.flow_src === "cr" ? " (상장좌수 증감 × NAV" + ", 억원)" : " (억원)"} · 빨강 = 누계가 ${t.flow_ma_days || 20}${t.ma_word || "일"} 평균 위 · 5${t.ma_word || "일"} 순매수 플러스, 3${t.ma_word || "일"}째부터 (유입 늘어나는 중)`);
  axis(FP, flo, fhi, fy, (v) => `${fmtN(v)}억`);
  parts.push(`<line x1="${PL}" x2="${W - PR}" y1="${fy(0).toFixed(1)}" y2="${fy(0).toFixed(1)}" stroke="#9AA3B2" stroke-dasharray="3 3"/>`);
  if (hasM) for (let i = 0; i < len - 1; i++) {
    if (!ok(fm[i]) || !ok(fm[i + 1])) continue;
    const up = f[i + 1] > fm[i + 1];
    parts.push(`<polygon points="${x(i).toFixed(1)},${fy(f[i]).toFixed(1)} ${x(i + 1).toFixed(1)},${fy(f[i + 1]).toFixed(1)} ${x(i + 1).toFixed(1)},${fy(fm[i + 1]).toFixed(1)} ${x(i).toFixed(1)},${fy(fm[i]).toFixed(1)}" fill="${up ? TF.inFill : TF.outFill}"/>`);
  }
  if (hasM) {
    let dm = "", pen = false;
    fm.forEach((v, i) => { if (!ok(v)) { pen = false; return; } dm += `${pen ? "L" : "M"}${x(i).toFixed(1)},${fy(v).toFixed(1)}`; pen = true; });
    parts.push(`<path d="${dm}" fill="none" stroke="${TF.ma}" stroke-width="1.8" stroke-dasharray="5 3"/>`);
  }
  parts.push(`<polyline points="${f.map((v, i) => `${x(i).toFixed(1)},${fy(v).toFixed(1)}`).join(" ")}" fill="none" stroke="${TF.flow}" stroke-width="1.4" stroke-linejoin="round"/>`);
  // ④ 유입 늘어나는 구간 시작 ▲ 유입 전환 · 끝 ▼ 유입 둔화
  let lastLbl = -1e9;   // 글자 겹침 방지: 앞 라벨과 60px 이상 떨어질 때만 "유입 전환" 글자를 붙인다
  st.on.forEach((v, i) => {
    if (i === 0 || v === st.on[i - 1] || !ok(fm[i]) || step < 4) return;   // 긴 기간은 띠 색으로만 (▲▼가 겹쳐 안 보임)
    const cx = x(i).toFixed(1);
    const tx = Math.min(W - PR - 24, Math.max(PL + 24, +cx));
    const lbl = v && tx - lastLbl >= 60 && fy(f[i]) + 28 <= FP.top + FP.h - 2; if (lbl) lastLbl = tx;   // 날짜 축에 닿으면 ▲만
    if (v) parts.push(`<path d="M${cx},${(fy(f[i]) + 6).toFixed(1)} l6,10 h-12 z" fill="${CH.up}" stroke="#fff" stroke-width="1.2"/>` + (lbl ? `<text x="${tx.toFixed(1)}" y="${(fy(f[i]) + 28).toFixed(1)}" font-size="12" font-weight="700" fill="${CH.upT}" text-anchor="middle">유입 전환</text>` : ""));
    else parts.push(`<path d="M${cx},${(fy(f[i]) - 6).toFixed(1)} l6,-10 h-12 z" fill="${CH.down}" stroke="#fff" stroke-width="1.2"/>`);
  });
  const xt = Math.min(5, Math.floor((W - PL - PR) / 90));
  if (dates.length === len) for (let k = 0; k <= xt; k++) {
    const i = Math.round((k / xt) * (len - 1)), ds = dates[i];
    parts.push(`<text x="${x(i).toFixed(1)}" y="${H - 6}" font-size="12" fill="${CH.sub}" text-anchor="${k === 0 ? "start" : k === xt ? "end" : "middle"}">${ds.slice(2, 4)}.${ds.slice(5, 7)}.${ds.slice(8, 10)}</text>`);
  }
  el.innerHTML = `<div class="chart-wrap" style="position:relative">
    <svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="${t.theme} 순매수 누계와 테마 주가">${parts.join("")}
      <line class="xh" x1="0" x2="0" y1="${PP.top}" y2="${FP.top + FP.h}" stroke="#191F28" stroke-opacity=".35" stroke-dasharray="3 3" visibility="hidden"/>
      <circle class="d1" r="4" fill="#fff" stroke="${TF.flow}" stroke-width="2" visibility="hidden"/>
      <line class="yh" x1="${PL}" x2="${W - PR}" y1="0" y2="0" stroke="#191F28" stroke-opacity=".35" stroke-dasharray="3 3" visibility="hidden"/>
      ${axTagSvg()}<rect class="hit" x="${PL}" y="0" width="${W - PL - PR}" height="${H}" fill="transparent"/>
    </svg><div class="tip fixed tw" hidden></div></div>`;
  const AXP = [hasP ? { ...PP, lo: plo, hi: phi, fmt: (v) => `${v > 0 ? "+" : ""}${fmtN(v, 2)}%` } : null, { ...FP, lo: flo, hi: fhi, fmt: (v) => `${fmtN(v, 0)}억` }];
  const svg = el.querySelector("svg"), tip = el.querySelector(".tip"), xh = el.querySelector(".xh"), d1 = el.querySelector(".d1"), yh = el.querySelector(".yh");
  const sg = (v, d) => (ok(v) ? `${v > 0 ? "+" : ""}${fmtN(v, d)}` : "–");
  const cls = (v) => (v > 0 ? "up" : v < 0 ? "down" : "");
  const show = (evt) => {
    const r = svg.getBoundingClientRect();
    const i = Math.max(0, Math.min(len - 1, Math.round((evt.clientX - r.left - PL) / step)));
    const cx = x(i);
    xh.setAttribute("x1", cx); xh.setAttribute("x2", cx); xh.setAttribute("visibility", "visible");
    d1.setAttribute("cx", cx); d1.setAttribute("cy", fy(f[i])); d1.setAttribute("visibility", "visible");
    crossY(yh, evt.clientY - r.top, PP.top, FP.top + FP.h);
    axTagSet(svg, { W, PR, yy: evt.clientY - r.top, yt: axVal(AXP, evt.clientY - r.top), xx: cx, dt: axDate(dates[i]), dy: H - 10 });
    const p = hasP ? ohlc[i] : null;
    tip.innerHTML = `<b>${dates[i] || ""}</b> ${st.on[i] ? '<span class="up">유입 늘어나는 중</span>' : ""}
      <div class="r"><span><i style="background:${TF.flow}"></i>${t.flow_src === "cr" ? "설정·환매 누계" : "순매수 누계"}</span><span class="${cls(f[i])}">${sg(f[i], 0)}억</span></div>
      ${hasM ? `<div class="r"><span><i style="background:${TF.ma}"></i>누계 ${t.flow_ma_days || 20}${t.ma_word || "일"} 평균</span><span>${sg(fm[i], 0)}억</span></div>` : ""}
      ${p ? `<div class="r mw"><span>테마 시가 · 종가</span><span>${sg(p[0], 2)}% · <span class="${cls(p[3])}">${sg(p[3], 2)}%</span></span></div>
      <div class="r mw"><span>테마 고가 · 저가</span><span>${sg(p[1], 2)}% · ${sg(p[2], 2)}%</span></div>` : ""}`;
    tip.classList.toggle("at-r", evt.clientX - r.left < r.width / 2);  // 마우스가 왼쪽이면 정보창은 오른쪽 위, 오른쪽이면 왼쪽 위
    tip.hidden = false;
  };
  const hit = el.querySelector(".hit");
  hit.addEventListener("pointermove", show);
  hit.addEventListener("pointerdown", show);
  hit.addEventListener("pointerleave", () => { tip.hidden = true; [xh, d1, yh].forEach((n) => n.setAttribute("visibility", "hidden")); axTagSet(svg, null); });
}

// 순매수 없는 테마: 전체 이력(d, v, p) → 일/주/월로 묶고 20·60봉 평균을 낸 뒤 고른 기간만 (주가는 기간 시작 전 봉 종가 = 0%)
function themeValueWin(h0, months, unit) {
  let d = h0.d, v = h0.v, p = h0.p;
  if (unit !== "D") {
    const D2 = [], V2 = [], P2 = []; let cur = null;
    h0.d.forEach((ds, i) => {
      const k = periodKey(ds, unit), q = h0.p[i];
      if (k !== cur) { cur = k; D2.push(ds); V2.push(h0.v[i] || 0); P2.push([...q]); return; }
      const j = D2.length - 1; D2[j] = ds; V2[j] += h0.v[i] || 0;
      const r = P2[j]; r[1] = Math.max(r[1], q[1]); r[2] = Math.min(r[2], q[2]); r[3] = q[3];
    });
    d = D2; v = V2; p = P2;
  }
  const avg = (n, min) => v.map((_, i) => { const a = v.slice(Math.max(0, i - n + 1), i + 1); return a.length < min ? null : a.reduce((x, y) => x + y, 0) / a.length; });
  const a20 = avg(20, 20), a60 = avg(60, 40);
  const s = rangeStart(d, months), c0 = p[s > 0 ? s - 1 : 0][3];
  const r = (x) => Math.round(x * 10) / 10;
  return { d: d.slice(s), v: v.slice(s).map(r), a20: a20.slice(s).map((x) => (x === null ? null : r(x))), a60: a60.slice(s).map((x) => (x === null ? null : r(x))),
    p: p.slice(s).map((q) => q.map((x) => Math.round((x / c0 - 1) * 10000) / 100)), word: { D: "일", W: "주", M: "개월" }[unit] };
}
// 순매수 자료가 없는 테마(금 등): 위 = 테마 주가 봉(%), 아래 = 하루 거래대금 막대 + 20일 · 60일 평균
const TV = { bar: "#C9CED6", a20: "#f47230", a60: "#3182F6" };
function drawThemeValue(el, h) {
  const len = h.d.length;
  if (len < 2) { el.innerHTML = '<div class="empty">차트 자료가 없습니다.</div>'; return; }
  const ok = (v) => v !== null && v !== undefined;
  const W = Math.max(320, el.clientWidth), PL = 8, PR = 76, XAX = 22;
  const PP = { top: 18, h: 150 }, VP = { top: 18 + 150 + 30, h: 150 }, H = VP.top + VP.h + XAX;
  const step = (W - PL - PR) / (len - 1), x = (i) => PL + i * step;
  const rng = (arr, zero) => { arr = arr.filter(ok); let lo = Math.min(...(zero ? [0] : []), ...arr), hi = Math.max(...(zero ? [0] : []), ...arr); const r = hi - lo || 1; return [zero && lo >= 0 ? 0 : lo - r * 0.08, hi + r * 0.08]; };
  const [plo, phi] = rng(h.p.flat(), true), [vlo, vhi] = rng([...h.v, ...h.a20, ...h.a60], true);
  const py = (v) => PP.top + (1 - (v - plo) / (phi - plo)) * PP.h, vy = (v) => VP.top + (1 - (v - vlo) / (vhi - vlo)) * VP.h;
  const parts = [];
  const axis = (P, lo, hi, y, fmt) => niceTicks(lo, hi, 3).forEach((v) => {
    const yy = y(v); if (yy < P.top - 1 || yy > P.top + P.h + 1) return;
    parts.push(`<line x1="${PL}" x2="${W - PR}" y1="${yy.toFixed(1)}" y2="${yy.toFixed(1)}" stroke="${CH.grid}"/><text x="${W - PR + 8}" y="${(yy + 4).toFixed(1)}" font-size="12" fill="${CH.sub}">${fmt(v)}</text>`);
  });
  const ttl = (P, txt) => parts.push(`<text x="${PL}" y="${P.top - 6}" font-size="12.5" font-weight="600" fill="${CH.sub}">${txt}</text>`);
  ttl(PP, "테마 주가 (기간 시작 대비 %)");
  axis(PP, plo, phi, py, (v) => `${v > 0 ? "+" : ""}${fmtN(v, 1)}%`);
  parts.push(`<line x1="${PL}" x2="${W - PR}" y1="${py(0).toFixed(1)}" y2="${py(0).toFixed(1)}" stroke="#9AA3B2" stroke-dasharray="3 3"/>`);
  const cw = Math.max(1.5, Math.min(9, step * 0.62));
  h.p.forEach(([o, hi, lo, c], i) => {
    const prev = i > 0 ? h.p[i - 1][3] : o, col = c > o || (c === o && c >= prev) ? CH.up : CH.down, cx = x(i);
    const a = py(Math.max(o, c)), b = py(Math.min(o, c));
    parts.push(`<line x1="${cx.toFixed(1)}" x2="${cx.toFixed(1)}" y1="${py(hi).toFixed(1)}" y2="${py(lo).toFixed(1)}" stroke="${col}"/><rect x="${(cx - cw / 2).toFixed(1)}" y="${a.toFixed(1)}" width="${cw.toFixed(1)}" height="${Math.max(1, b - a).toFixed(1)}" fill="${col}"/>`);
  });
  const u = h.word || "일";
  ttl(VP, W < 640 ? `거래대금 (억원) · 20${u} · 60${u} 평균` : `거래대금 (억원) · 20${u} 평균이 60${u} 평균 위면 거래가 늘어나는 중`);
  axis(VP, vlo, vhi, vy, (v) => `${fmtN(v)}억`);
  h.v.forEach((v, i) => { if (!ok(v)) return; const t = vy(v); parts.push(`<rect x="${(x(i) - cw / 2).toFixed(1)}" y="${t.toFixed(1)}" width="${cw.toFixed(1)}" height="${Math.max(0, vy(0) - t).toFixed(1)}" fill="${TV.bar}" rx="1"/>`); });
  const line = (arr, col, dash) => { let d = "", pen = false; arr.forEach((v, i) => { if (!ok(v)) { pen = false; return; } d += `${pen ? "L" : "M"}${x(i).toFixed(1)},${vy(v).toFixed(1)}`; pen = true; }); if (d) parts.push(`<path d="${d}" fill="none" stroke="${col}" stroke-width="2"${dash ? ' stroke-dasharray="5 3"' : ""}/>`); };
  line(h.a60, TV.a60, true); line(h.a20, TV.a20, false);
  const xt = Math.min(5, Math.floor((W - PL - PR) / 90));
  for (let k = 0; k <= xt; k++) {
    const i = Math.round((k / xt) * (len - 1)), ds = h.d[i];
    parts.push(`<text x="${x(i).toFixed(1)}" y="${H - 6}" font-size="12" fill="${CH.sub}" text-anchor="${k === 0 ? "start" : k === xt ? "end" : "middle"}">${ds.slice(2, 4)}.${ds.slice(5, 7)}.${ds.slice(8, 10)}</text>`);
  }
  el.innerHTML = `<div class="chart-wrap" style="position:relative">
    <svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="테마 거래대금과 주가">${parts.join("")}
      <line class="xh" x1="0" x2="0" y1="${PP.top}" y2="${VP.top + VP.h}" stroke="#191F28" stroke-opacity=".35" stroke-dasharray="3 3" visibility="hidden"/>
      <line class="yh" x1="${PL}" x2="${W - PR}" y1="0" y2="0" stroke="#191F28" stroke-opacity=".35" stroke-dasharray="3 3" visibility="hidden"/>
      ${axTagSvg()}<rect class="hit" x="${PL}" y="0" width="${W - PL - PR}" height="${H}" fill="transparent"/>
    </svg><div class="tip fixed tw" hidden></div></div>`;
  const svg = el.querySelector("svg"), tip = el.querySelector(".tip"), xh = el.querySelector(".xh"), yh = el.querySelector(".yh");
  const AXP = [{ ...PP, lo: plo, hi: phi, fmt: (v) => `${v > 0 ? "+" : ""}${fmtN(v, 2)}%` }, { ...VP, lo: vlo, hi: vhi, fmt: (v) => `${fmtN(v, 0)}억` }];
  const sg = (v, d) => (ok(v) ? `${v > 0 ? "+" : ""}${fmtN(v, d)}` : "–"), cls = (v) => (v > 0 ? "up" : v < 0 ? "down" : "");
  const show = (evt) => {
    const r = svg.getBoundingClientRect(), i = Math.max(0, Math.min(len - 1, Math.round((evt.clientX - r.left - PL) / step))), p = h.p[i];
    xh.setAttribute("x1", x(i)); xh.setAttribute("x2", x(i)); xh.setAttribute("visibility", "visible");
    crossY(yh, evt.clientY - r.top, PP.top, VP.top + VP.h);
    axTagSet(svg, { W, PR, yy: evt.clientY - r.top, yt: axVal(AXP, evt.clientY - r.top), xx: x(i), dt: axDate(h.d[i]), dy: H - 10 });
    tip.innerHTML = `<b>${h.d[i]}</b>
      <div class="r"><span><i style="background:${TV.bar}"></i>거래대금</span><span>${ok(h.v[i]) ? fmtN(h.v[i]) + "억" : "–"}</span></div>
      <div class="r"><span><i style="background:${TV.a20}"></i>20${h.word || "일"} 평균</span><span>${ok(h.a20[i]) ? fmtN(h.a20[i]) + "억" : "–"}</span></div>
      <div class="r"><span><i style="background:${TV.a60}"></i>60${h.word || "일"} 평균</span><span>${ok(h.a60[i]) ? fmtN(h.a60[i]) + "억" : "–"}</span></div>
      <div class="r mw"><span>테마 종가</span><span class="${cls(p[3])}">${sg(p[3], 2)}%</span></div>`;
    tip.classList.toggle("at-r", evt.clientX - r.left < r.width / 2); tip.hidden = false;
  };
  const hit = el.querySelector(".hit");
  hit.addEventListener("pointermove", show); hit.addEventListener("pointerdown", show);
  hit.addEventListener("pointerleave", () => { tip.hidden = true; xh.setAttribute("visibility", "hidden"); yh.setAttribute("visibility", "hidden"); axTagSet(svg, null); });
}

// ───────── 기간 · 일/주/월 (지표 확대 차트와 개별 ETF 차트 공통) ─────────
const RANGES = [[1, "1개월"], [3, "3개월"], [6, "6개월"], [12, "1년"], [24, "2년"], [36, "3년"], [0, "전체"]];
const UNITS = [["D", "일"], ["W", "주"], ["M", "월"]];
const UNIT_MA = { D: "일선", W: "주선", M: "개월선" };
const UNIT_PREV = { D: "전일 대비", W: "전주 대비", M: "전월 대비" };
function periodBar(prefix, unit, range) {
  return `<div class="filters pbar">${UNITS.map(([u, l]) => `<button data-${prefix}u="${u}" class="${u === unit ? "on" : ""}">${l}</button>`).join("")}<span class="fsep"></span>${RANGES.map(([m, l]) => `<button data-${prefix}r="${m}" class="${m === range ? "on" : ""}">${l}</button>`).join("")}</div>`;
}
// 일봉 → 주봉(월요일 시작 주) · 월봉. 시가=첫날, 고가=최고, 저가=최저, 종가=마지막날, 거래대금=합계
function periodKey(s, unit) {
  if (unit === "M") return s.slice(0, 7);
  if (unit !== "W") return s;
  const t = new Date(s + "T00:00:00Z"); t.setUTCDate(t.getUTCDate() - ((t.getUTCDay() + 6) % 7));
  return t.toISOString().slice(0, 10);
}
function aggregate(z, unit) {
  if (unit === "D") return z;
  const key = (s) => periodKey(s, unit);
  const ok = (x) => x !== null && x !== undefined && isFinite(x);
  const out = { ...z, d: [], v: [], o: z.o ? [] : null, h: z.h ? [] : null, l: z.l ? [] : null, vol: z.vol ? [] : null, v2: z.v2 ? [] : null };
  let cur = null, j = -1;
  z.d.forEach((ds, i) => {
    const k = key(ds);
    if (k !== cur) {
      cur = k; j++;
      out.d.push(ds); out.v.push(z.v[i]);
      if (out.o) { out.o.push(ok(z.o[i]) ? z.o[i] : z.v[i]); out.h.push(z.h[i]); out.l.push(z.l[i]); }
      if (out.vol) out.vol.push(z.vol[i] || 0);
      if (out.v2) out.v2.push(z.v2[i]);
      return;
    }
    out.d[j] = ds;
    if (ok(z.v[i])) out.v[j] = z.v[i];
    if (out.o) {
      if (ok(z.h[i])) out.h[j] = ok(out.h[j]) ? Math.max(out.h[j], z.h[i]) : z.h[i];
      if (ok(z.l[i])) out.l[j] = ok(out.l[j]) ? Math.min(out.l[j], z.l[i]) : z.l[i];
    }
    if (out.vol) out.vol[j] += z.vol[i] || 0;
    if (out.v2 && ok(z.v2[i])) out.v2[j] = z.v2[i];
  });
  if (out.vol) out.vol = out.vol.map((x) => Math.round(x * 10) / 10);
  return out;
}
// 기간 시작 위치: 마지막 날짜에서 months 개월 전 이후 첫 봉 (0 = 전체)
function rangeStart(dates, months) {
  if (!months || !dates.length) return 0;
  const t = new Date(dates[dates.length - 1] + "T00:00:00Z"); t.setUTCMonth(t.getUTCMonth() - months);
  const cut = t.toISOString().slice(0, 10), i = dates.findIndex((x) => x >= cut);
  return i < 0 ? 0 : i;
}

// 확대 차트: 캔들(또는 선 1~2개) + 이동평균 + 기준선 + (있으면) 거래대금, 십자선 툴팁.
// z = {title, unit, dec, d, v, o?, h?, l?, v2?, vol?, name?, name2?, ma?:bool, mas?:[[기간,색]], refs?, unitKey?:"D"|"W"|"M"}
const ZMA = [[20, "#D4A017"], [60, "#1B7F3B"], [120, "#4B5563"], [200, "#1E4FD8"]];
const SHOW_TREND_W = false;
// 추세선 목록: 이전 선(회색 점선)을 먼저, 마지막 장기 선(검은 실선)·마지막 단기 선(파란 실선)을 위에 그림(12.23 사용자)
function trLines(T) {
  if (!T) return [];
  const sh = T.shorts || [], G = "#ADB5BD";
  // 단기 선은 단(lv)마다 마지막 선만 파란 실선(계단식, 12.29 사용자), 나머지는 회색 점선
  const last = sh.map((t, i) => i === sh.length - 1 || (sh[i + 1].lv || 1) !== (t.lv || 1));
  return [...(T.prev || []).map((t) => [t, G, 1]), ...sh.filter((_, i) => !last[i]).map((t) => [t, G, 1]), [T, CH.ink, 0], ...sh.filter((_, i) => last[i]).map((t) => [t, "#228BE6", 0])];
}
function drawZoom(el, z, n) {
  const W = Math.max(280, el.clientWidth || 800), HP = z.hp || (W < 560 ? 260 : 340);
  const VH = z.vol ? 64 : 0, VG = z.vol ? 22 : 0;
  const ov = !!(z.sub && z.sub.overlay);   // overlay: 같은 칸에 겹쳐 그림(왼쪽 눈금), 아니면 아래 칸
  const SH = z.sub && !ov ? (W < 560 ? 110 : 140) : 0, SG = z.sub && !ov ? 30 : 0;
  const s2t = !!(z.sub2 && z.sub2.d) && W >= 560;   // 두 번째 겹침 선 눈금(왼쪽 바깥 칸) — 휴대폰은 정보창 값만
  const PL = ov ? (s2t ? 104 : 58) : 12, PR = 64, PT = 16, PB = 28, H = PT + HP + VG + VH + SG + SH + PB;
  const all = z.v.length, s0 = Math.max(0, all - n), uk = z.unitKey || "D";
  const d = z.d.slice(s0), v = z.v.slice(s0), v2 = z.v2 ? z.v2.slice(s0) : null, vol = z.vol ? z.vol.slice(s0) : null;
  const ok = (x) => x !== null && x !== undefined && isFinite(x);
  // 캔들: 시가·고가·저가가 있으면 종가선 대신 봉으로 그림
  const cdl = !z.line && z.o && z.h && z.l ? { o: z.o.slice(s0), h: z.h.slice(s0), l: z.l.slice(s0) } : null;
  const sma = (k) => { const r = []; let sum = 0, cnt = 0; z.v.forEach((x, i) => { sum += ok(x) ? x : 0; cnt += ok(x) ? 1 : 0; if (i >= k) { const y = z.v[i - k]; sum -= ok(y) ? y : 0; cnt -= ok(y) ? 1 : 0; } r.push(i + 1 >= k && cnt === k ? sum / k : null); }); return r.slice(s0); };
  const mas = z.ma || z.mas ? (z.mas || ZMA).map(([k, col]) => ({ k, col, a: sma(k) })) : [];
  const vals = [...v, ...(v2 || []), ...(cdl ? [...cdl.h, ...cdl.l] : []), ...mas.flatMap((m) => m.a), ...(z.refs || []).map((r) => r[0])].filter(ok);
  let lo = Math.min(...vals), hi = Math.max(...vals); const pad = (hi - lo) * 0.06 || 1; lo -= pad; hi += pad;
  if (z.bars) lo = 0;  // 막대는 0에서 시작
  const N = v.length, bw = cdl || z.bars ? Math.max(1, ((W - PL - PR) / N) * 0.65) : 0;
  const lgY = !!z.logY && !z.bars && Math.min(...vals) > 0;   // 로그 눈금(가격 차트)
  if (lgY) { const L0 = Math.log(Math.min(...vals)), L1 = Math.log(Math.max(...vals)), r = L1 - L0 || 0.01; lo = Math.exp(L0 - r * 0.06); hi = Math.exp(L1 + r * 0.06); }
  const x = (i) => PL + bw / 2 + (N < 2 ? 0 : (i / (N - 1)) * (W - PL - PR - bw)), y = lgY ? (val) => PT + (1 - (Math.log(val) - Math.log(lo)) / (Math.log(hi) - Math.log(lo))) * HP : (val) => PT + (1 - (val - lo) / (hi - lo)) * HP;
  const path = (a) => { let s = "", pen = false; a.forEach((val, i) => { if (!ok(val)) { pen = false; return; } s += `${pen ? "L" : "M"}${x(i).toFixed(1)},${y(val).toFixed(1)}`; pen = true; }); return s; };
  const up = v[N - 1] >= v[0], c1 = z.color || (up ? CH.up : CH.down);
  const dd = z.dec ?? 2, p = [];
  const AXP = [{ top: PT, h: HP, lo, hi, log: lgY, fmt: (q) => fmtN(q, dd) }];
  niceTicks(lo, hi, 5).forEach((t) => p.push(`<line x1="${PL}" x2="${W - PR}" y1="${y(t)}" y2="${y(t)}" stroke="${CH.grid}"/><text x="${W - PR + 8}" y="${y(t) + 4}" font-size="12" fill="${CH.sub}">${fmtN(t, dd)}</text>`));
  (z.refs || []).forEach(([rv, lbl, rc]) => { if (rv < lo || rv > hi) return; const col = rc || CH.high; p.push(`<line x1="${PL}" x2="${W - PR}" y1="${y(rv)}" y2="${y(rv)}" stroke="${col}" stroke-width="${rc ? 1.4 : 1}" stroke-dasharray="4 3"/><text x="${PL + 4}" y="${y(rv) - 4}" font-size="12" font-weight="${rc ? 700 : 400}" fill="${col}">${lbl}</text>`); });
  if (!v2 && !cdl && !z.bars) p.push(`<path d="${path(v)}L${x(N - 1)},${PT + HP}L${x(0)},${PT + HP}Z" fill="${c1}" opacity=".08"/>`);
  const drawMas = () => mas.slice().reverse().forEach((m) => p.push(`<path d="${path(m.a)}" fill="none" stroke="${m.col}" stroke-width="1.4"/>`));
  const subAt = p.length;   // 겹침 캔들을 넣을 자리 (본 선보다 뒤)
  if (!z.bars) drawMas();
  if (v2) p.push(`<path d="${path(v2)}" fill="none" stroke="${CH.sig}" stroke-width="2"/>`);
  if (cdl) {
    v.forEach((c, i) => {
      const o = cdl.o[i], h = cdl.h[i], l = cdl.l[i];
      if (!ok(c)) return;
      if (!ok(o) || !ok(h) || !ok(l)) { p.push(`<line x1="${x(i) - bw / 2}" x2="${x(i) + bw / 2}" y1="${y(c)}" y2="${y(c)}" stroke="${CH.sub}"/>`); return; }
      const col = c >= o ? CH.up : CH.down, top = y(Math.max(o, c)), bh = Math.max(1, Math.abs(y(o) - y(c)));
      p.push(`<line x1="${x(i)}" x2="${x(i)}" y1="${y(Math.max(h, o, c))}" y2="${y(Math.min(l, o, c))}" stroke="${col}" stroke-width="1"/><rect x="${(x(i) - bw / 2).toFixed(1)}" y="${top.toFixed(1)}" width="${bw.toFixed(1)}" height="${bh.toFixed(1)}" fill="${col}"/>`);
    });
  } else if (z.bars) {
    // 막대: 0부터 그날 값까지 (이동평균선이 잘 보이도록 옅은 색)
    v.forEach((q, i) => { if (!ok(q) || q <= 0) return; const t = y(q); p.push(`<rect x="${(x(i) - bw / 2).toFixed(1)}" y="${t.toFixed(1)}" width="${bw.toFixed(1)}" height="${Math.max(1, y(0) - t).toFixed(1)}" fill="${z.barColor || TV.bar}"/>`); });
    drawMas();  // 이동평균선은 막대 위에
  } else p.push(`<path d="${path(v)}" fill="none" stroke="${c1}" stroke-width="2.2" stroke-linejoin="round"/>`);
  // 주봉·월봉 추세선 (주봉 종가 기준, 선만 · 판정 표시 없음): 날짜 → 그 날짜가 든 봉 위치
  if (z.tlong) trLines(z.tlong).forEach(([T, tcol, dash], q) => {   // 검은 선(장기)·파란 선(단기): 일봉과 같은 선을 주봉·월봉 위치에 그림
    if (!T || T.hide) return;
    const fj = (ds) => { const k = periodKey(ds, uk); const j = z.d.findIndex((q) => periodKey(q, uk) === k); return j < 0 ? null : j - s0; };
    const a0 = fj(T.d0), b0 = fj(T.d1);
    if (a0 !== null && b0 !== null && b0 > a0 && b0 >= 0) {
      const val = (j) => T.p0 * Math.pow(T.p1 / T.p0, (j - a0) / (b0 - a0)), pts = [];   // 봉 위치 기준 직선(로그 눈금)
      const e0 = dash && T.db ? fj(T.db) : null, je = e0 !== null ? Math.min(b0, e0 + ({ W: 3, M: 1 }[uk] ?? 3)) : b0;   // 지난 선은 돌파 뒤 조금까지만
      if (je < Math.max(a0, 0)) return;
      for (const j of [Math.max(a0, 0), je]) pts.push(`${x(j).toFixed(1)},${y(val(j)).toFixed(1)}`);
      p.push(`<defs><clipPath id="tlw${q}"><rect x="${PL}" y="${PT}" width="${W - PL - PR}" height="${HP}"/></clipPath></defs><polyline points="${pts.join(" ")}" fill="none" stroke="${tcol}" stroke-width="${dash ? 1.3 : 1.8}"${dash ? ' stroke-dasharray="5 4"' : ""} clip-path="url(#tlw${q})"/>`);
    }
  });
  if (SHOW_TREND_W && z.tlines && z.tlines.length) {   // 주봉·월봉 추세선도 숨김(12.23)
    const fi = (ds) => { const k = periodKey(ds, uk); let j = z.d.findIndex((q) => periodKey(q, uk) === k); return j < 0 ? null : j - s0; };
    const TS = { now: ["#3182F6", ""], low: ["#868E96", "4 3"], big: ["#495057", ""], biglow: ["#868E96", "4 3"], ref: ["#3182F6", "4 3"], past: ["#ADB5BD", ""], abs: ["#7048E8", ""], trs: ["#495057", ""] };
    const HL = { abs: ["절대지지선", -5], trs: ["추세지지선", 14] };
    const HLs = [];
    const cid = "tlc" + Math.random().toString(36).slice(2, 8);
    p.push(`<defs><clipPath id="${cid}"><rect x="${PL}" y="${PT}" width="${W - PL - PR}" height="${HP}"/></clipPath></defs><g clip-path="url(#${cid})">`);
    z.tlines.forEach((L) => {
      let a0 = fi(L.d0), b0 = fi(L.d1), ya = L.p0, yb = L.p1;
      if (a0 === null || b0 === null || b0 < 0) return;
      if (a0 < 0) { if (b0 === a0) return; ya = ya > 0 && yb > 0 ? ya * Math.pow(yb / ya, (0 - a0) / (b0 - a0)) : ya + (yb - ya) * (0 - a0) / (b0 - a0); a0 = 0; }   // 로그 기준 보간
      const [col, dash] = TS[L.k] || TS.now;
      if (HL[L.k]) {   // 수평 지지선: 시작 봉부터 오른쪽 끝까지 + 이름
        if (ya < lo || ya > hi) return;
        const xr = W - PR - 2, yy = y(ya);
        const xs = x(Math.max(a0, 0));
        p.push(`<line x1="${xs.toFixed(1)}" y1="${yy.toFixed(1)}" x2="${xr}" y2="${yy.toFixed(1)}" stroke="${col}" stroke-width="2.4"/>`);   // 절대·추세지지선: 실선 · 굵게
        HLs.push({ xs, xr, yy, col, txt: `${HL[L.k][0]} ${fmtN(ya, dd)}`, dy: HL[L.k][1] });
        return;
      }
      if (b0 === a0) return;
      const pts = []; for (let k = 0; k <= 24; k++) { const j = a0 + (b0 - a0) * k / 24, v = ya > 0 && yb > 0 ? ya * Math.pow(yb / ya, k / 24) : ya + (yb - ya) * k / 24; pts.push(`${x(j).toFixed(1)},${y(v).toFixed(1)}`); }   // 로그 기준 직선
      p.push(`<polyline points="${pts.join(" ")}" fill="none" stroke="${col}" stroke-width="${L.k === "big" || L.k === "now" ? 1.8 : 1.3}"${dash ? ` stroke-dasharray="${dash}"` : ""}/>`);
    });
    p.push("</g>");
    // 지지선 이름: 선이 시작하는 곳(왼쪽 여유가 있으면) 아니면 오른쪽 끝, 겹치면 위아래로 비켜 씀
    const used = [];
    HLs.sort((m, n) => m.yy - n.yy).forEach((h) => {
      const left = h.xs < W - PR - 150, tx = left ? h.xs + 4 : h.xr;
      let ty = h.yy + h.dy;
      for (let k = 0; k < 6 && used.some((u) => Math.abs(u.y - ty) < 12 && Math.abs(u.x - tx) < 130); k++) ty += h.dy > 0 ? 12 : -12;
      used.push({ x: tx, y: ty });
      p.push(`<text x="${tx.toFixed(1)}" y="${ty.toFixed(1)}" font-size="11" font-weight="700" fill="${h.col}" text-anchor="${left ? "start" : "end"}" paint-order="stroke" stroke="#fff" stroke-width="3">${h.txt}</text>`);
    });
  }
  // 거래대금 칸
  const vt = PT + HP + VG;
  if (vol) {
    const vmax = Math.max(...vol.filter(ok), 1);
    AXP.push({ top: vt, h: VH, lo: 0, hi: vmax, fmt: (q) => fmtN(q, 0) });
    const vw = Math.max(1, ((W - PL - PR) / N) * 0.65);
    p.push(`<text x="${PL}" y="${vt - 6}" font-size="12" fill="${CH.sub}">${esc(z.volLabel || "거래대금")}</text><text x="${W - PR + 8}" y="${vt + 10}" font-size="12" fill="${CH.sub}">${fmtN(vmax, 0)}</text>`);
    vol.forEach((q, i) => { if (!ok(q) || q <= 0) return; const hh = (q / vmax) * VH; p.push(`<rect x="${(x(i) - vw / 2).toFixed(1)}" y="${(vt + VH - hh).toFixed(1)}" width="${vw.toFixed(1)}" height="${hh.toFixed(1)}" fill="${CH.bar}"/>`); });
  }
  // 비교 칸: 각 봉의 날짜(주·월봉은 마지막 거래일) 또는 그 직전 값
  const st = vt + VH + SG;
  let sv = null;
  if (z.sub) {
    const sd = z.sub.d, sa = z.sub.v; let j = 0; sv = d.map((ds) => { while (j + 1 < sd.length && sd[j + 1] <= ds) j++; return sd[j] <= ds ? sa[j] : null; });
    // 겹침 캔들: 본 차트 각 점(일·주·월)의 기간에 든 봉을 묶어 시가·고가·저가를 만든다
    let sc = null;
    if (z.sub.candle && z.sub.o) {
      sc = { o: [], h: [], l: [] }; let q = 0;
      d.forEach((ds, i) => {
        // 이 점의 기간: 앞 점 날짜 다음 ~ 이 점 날짜 (첫 점은 같은 날·주·월)
        const inP = (t) => (i > 0 ? t > d[i - 1] : uk === "D" ? t === ds : periodKey(t, uk) === periodKey(ds, uk));
        while (q < sd.length && sd[q] <= ds && !inP(sd[q])) q++;
        let o0 = null, hh = -Infinity, ll = Infinity;
        for (let r = q; r < sd.length && sd[r] <= ds; r++, q = r) { if (o0 === null && ok(z.sub.o[r])) o0 = z.sub.o[r]; if (ok(z.sub.h[r])) hh = Math.max(hh, z.sub.h[r]); if (ok(z.sub.l[r])) ll = Math.min(ll, z.sub.l[r]); }
        sc.o.push(o0); sc.h.push(isFinite(hh) ? hh : null); sc.l.push(isFinite(ll) ? ll : null);
      });
    }
    const fv = [...sv, ...(sc ? [...sc.h, ...sc.l] : [])].filter(ok);
    if (fv.length > 1) {
      let a0 = Math.min(...fv), a1 = Math.max(...fv); const pd = (a1 - a0) * 0.08 || 1; a0 -= pd; a1 += pd;
      const top = ov ? PT : st, hh = ov ? HP : SH;
      const sy = (q) => top + (1 - (q - a0) / (a1 - a0)) * hh;
      if (!ov) AXP.push({ top, h: hh, lo: a0, hi: a1, fmt: (q) => fmtN(q, z.sub.dec ?? 0) });
      if (ov) niceTicks(a0, a1, 5).forEach((t) => { const yy = sy(t); if (yy < top - 1 || yy > top + hh + 1) return; p.push(`<text x="${PL - 8}" y="${yy + 4}" font-size="12" fill="${z.sub.color}" text-anchor="end">${fmtN(t, z.sub.dec ?? 0)}</text>`); });
      else {
        p.push(`<text x="${PL}" y="${st - 8}" font-size="12.5" font-weight="600" fill="${CH.sub}">${esc(z.sub.label)}</text>`);
        niceTicks(a0, a1, 3).forEach((t) => { const yy = sy(t); if (yy < st - 1 || yy > st + SH + 1) return; p.push(`<line x1="${PL}" x2="${W - PR}" y1="${yy}" y2="${yy}" stroke="${CH.grid}"/><text x="${W - PR + 8}" y="${yy + 4}" font-size="12" fill="${CH.sub}">${fmtN(t, z.sub.dec ?? 0)}</text>`); });
      }
      if (sc) {
        // 겹침 캔들은 ADR 선 뒤에 옅게 (선이 가려지지 않게 앞쪽에 끼워 넣음)
        const cw = Math.max(1, ((W - PL - PR) / N) * 0.65), g = [];
        sv.forEach((c, i) => {
          const o0 = sc.o[i], h0 = sc.h[i], l0 = sc.l[i];
          if (!ok(c) || !ok(o0) || !ok(h0) || !ok(l0)) return;
          const col = c >= o0 ? CH.up : CH.down, t0 = sy(Math.max(o0, c)), bh = Math.max(1, Math.abs(sy(o0) - sy(c)));
          g.push(`<line x1="${x(i).toFixed(1)}" x2="${x(i).toFixed(1)}" y1="${sy(Math.max(h0, o0, c)).toFixed(1)}" y2="${sy(Math.min(l0, o0, c)).toFixed(1)}" stroke="${col}"/><rect x="${(x(i) - cw / 2).toFixed(1)}" y="${t0.toFixed(1)}" width="${cw.toFixed(1)}" height="${bh.toFixed(1)}" fill="${col}"/>`);
        });
        p.splice(subAt, 0, `<g opacity="0.45">${g.join("")}</g>`);
      } else {
        let sp = "", pen = false; sv.forEach((q, i) => { if (!ok(q)) { pen = false; return; } sp += `${pen ? "L" : "M"}${x(i).toFixed(1)},${sy(q).toFixed(1)}`; pen = true; });
        p.push(`<path d="${sp}" fill="none" stroke="${z.sub.color}" stroke-width="1.8" stroke-linejoin="round"/>`);
      }
    }
  }
  // 두 번째 겹침 선(z.sub2): 자기 눈금으로 같은 칸에 그림 (예: ADR 위 코스피 + 코스닥 지수)
  let sv2 = null;
  if (ov && z.sub2 && z.sub2.d) {
    const sd = z.sub2.d, sa = z.sub2.v; let j = 0; sv2 = d.map((ds) => { while (j + 1 < sd.length && sd[j + 1] <= ds) j++; return sd[j] <= ds ? sa[j] : null; });
    const fv = sv2.filter(ok);
    if (fv.length > 1) {
      let a0 = Math.min(...fv), a1 = Math.max(...fv); const pd = (a1 - a0) * 0.08 || 1; a0 -= pd; a1 += pd;
      const sy = (q) => PT + (1 - (q - a0) / (a1 - a0)) * HP;
      if (s2t) niceTicks(a0, a1, 5).forEach((t) => { const yy = sy(t); if (yy < PT - 1 || yy > PT + HP + 1) return; p.push(`<text x="${PL - 58}" y="${yy + 4}" font-size="12" fill="${z.sub2.color}" text-anchor="end">${fmtN(t, z.sub2.dec ?? 0)}</text>`); });
      let sp = "", pen = false; sv2.forEach((q, i) => { if (!ok(q)) { pen = false; return; } sp += `${pen ? "L" : "M"}${x(i).toFixed(1)},${sy(q).toFixed(1)}`; pen = true; });
      p.push(`<path d="${sp}" fill="none" stroke="${z.sub2.color}" stroke-width="1.8" stroke-linejoin="round"/>`);
    }
  }
  const xt = Math.min(6, Math.floor((W - PL - PR) / 90));
  const dl = (s) => (uk === "M" ? s.slice(2, 7) : s.slice(2)).replace(/-/g, ".");
  for (let k = 0; k <= xt; k++) { const i = Math.round((k / xt) * (N - 1)); p.push(`<text x="${x(i)}" y="${H - 8}" font-size="12" fill="${CH.sub}" text-anchor="${k === 0 ? "start" : k === xt ? "end" : "middle"}">${dl(d[i] || "")}</text>`); }
  p.push(`<line id="zx" y1="${PT}" y2="${z.sub && !ov ? st + SH : vol ? vt + VH : PT + HP}" stroke="${CH.sub}" stroke-dasharray="3 3" visibility="hidden"/><line id="zy" x1="${PL}" x2="${W - PR}" stroke="${CH.sub}" stroke-dasharray="3 3" visibility="hidden"/><circle id="zc" r="4" fill="#fff" stroke="${c1}" stroke-width="2" visibility="hidden"/>`);
  el.style.position = "relative";
  el.innerHTML = `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" style="display:block;touch-action:pan-y">${p.join("")}<rect id="zh" x="${PL}" y="0" width="${W - PL - PR}" height="${H}" fill="transparent"/>${axTagSvg()}</svg><div class="tip fixed" style="display:none"></div>`;
  const svg = el.querySelector("svg"), tip = el.querySelector(".tip"), lx = el.querySelector("#zx"), cc = el.querySelector("#zc"), ly = el.querySelector("#zy");
  const row = (lbl, val, col) => `<div class="r${lbl.includes("·") || lbl.length > 12 ? " w" : ""}"><span>${col ? `<i style="background:${col}"></i>` : ""}${lbl}</span><b>${val}</b></div>`;
  const sgn = (q) => `<span class="${q > 0 ? "up" : q < 0 ? "down" : ""}">${q > 0 ? "+" : ""}${q.toFixed(2)}%</span>`;
  const show = (ev) => {
    const r = svg.getBoundingClientRect(), mx = (ev.clientX - r.left) * (W / r.width);
    const i = Math.max(0, Math.min(N - 1, Math.round(((mx - PL - bw / 2) / (W - PL - PR - bw)) * (N - 1))));
    let onC = true;
    if (cdl) {   // 캔들 차트: 정보창은 캔들(고가~저가) 위에 마우스가 있을 때만
      const tol = ev.pointerType === "touch" ? 14 : 4, my0 = (ev.clientY - r.top) * (H / r.height);
      const hiV = Math.max(cdl.h[i] ?? -Infinity, cdl.o[i] ?? -Infinity, v[i]), loV = Math.min(cdl.l[i] ?? Infinity, cdl.o[i] ?? Infinity, v[i]);
      onC = ok(v[i]) && Math.abs(mx - x(i)) <= Math.max(bw / 2, 3) + tol / 2 && my0 >= y(hiV) - tol && my0 <= y(loV) + tol;
    }
    lx.setAttribute("x1", x(i)); lx.setAttribute("x2", x(i)); lx.setAttribute("visibility", "visible");
    const my = (ev.clientY - r.top) * (H / r.height);
    crossY(ly, my, PT, z.sub && !ov ? st + SH : vol ? vt + VH : PT + HP);
    axTagSet(svg, { W, PR, yy: my, yt: axVal(AXP, my), xx: x(i), dt: dl(d[i] || ""), dy: H - 12 });
    if (!onC) { tip.style.display = "none"; return; }   // 날짜·오른쪽 축 값은 항상, 정보창은 캔들 위에서만
    if (ok(v[i]) && !cdl && !z.bars) { cc.setAttribute("cx", x(i)); cc.setAttribute("cy", y(v[i])); cc.setAttribute("visibility", "visible"); }
    const chg = ok(v[i]) && ok(v[0]) && v[0] !== 0 && !z.noPct ? (v[i] / v[0] - 1) * 100 : null;
    const head = uk === "D" ? d[i] : `${d[i]} ${uk === "W" ? "주봉" : "월봉"} (마지막 거래일)`;
    tip.innerHTML = `<b>${head}</b>${cdl ? row("시가 · 종가", `${fmtN(cdl.o[i], dd)} · ${fmtN(v[i], dd)}${z.unit ? " " + z.unit : ""}`) + row("고가 · 저가", `${fmtN(cdl.h[i], dd)} · ${fmtN(cdl.l[i], dd)}`) + (i > 0 && ok(v[i - 1]) && v[i - 1] ? row(UNIT_PREV[uk], sgn((v[i] / v[i - 1] - 1) * 100)) : "") : row(z.name || z.title, `${fmtN(v[i], dd)}${z.unit ? " " + z.unit : ""}`, c1)}${v2 ? row(z.name2, fmtN(v2[i], dd), CH.sig) : ""}${mas.filter((m) => ok(m.a[i])).map((m) => row(`${m.k}${UNIT_MA[uk]}`, fmtN(m.a[i], dd), m.col)).join("")}${vol && ok(vol[i]) ? row(z.volLabel || "거래대금", fmtN(vol[i], 0)) : ""}${sv && ok(sv[i]) ? row(z.sub.label, fmtN(sv[i], z.sub.dec ?? 0), z.sub.color) : ""}${sv2 && ok(sv2[i]) ? row(z.sub2.label, fmtN(sv2[i], z.sub2.dec ?? 0), z.sub2.color) : ""}${chg !== null ? row("기간 시작 대비", sgn(chg)) : ""}`;
    tip.classList.toggle("at-r", ev.clientX - r.left < r.width / 2);
    tip.style.display = "grid";
  };
  const hide = () => { tip.style.display = "none"; [lx, cc, ly].forEach((n) => n.setAttribute("visibility", "hidden")); axTagSet(svg, null); };
  const hit = el.querySelector("#zh");
  hit.addEventListener("pointermove", show); hit.addEventListener("pointerdown", show); hit.addEventListener("pointerleave", hide);
}

// ── 국내 공포·탐욕 지수 (자체 산출) ─────────────────────────
const FGZ = [[25, "극단적 공포", "#1B64DA"], [45, "공포", "#6FA0EE"], [55, "중립", "#8B95A1"], [75, "탐욕", "#F07C86"], [100, "극단적 탐욕", "#CC2B3A"]];
const fgZone = (v) => FGZ.find((z) => v <= z[0]) || FGZ[FGZ.length - 1];
// 반원 게이지 (SVG 문자열)
function fgGauge(v) {
  const cx = 160, cy = 160, R = 130, r0 = 88, p = [];
  const pt = (a, rr) => [cx - rr * Math.cos(a), cy - rr * Math.sin(a)];
  let s0 = 0;
  const cur = fgZone(v)[0];
  FGZ.forEach(([e, l, c]) => {
    const a0 = (s0 / 100) * Math.PI, a1 = (e / 100) * Math.PI, [x0, y0] = pt(a0, R), [x1, y1] = pt(a1, R), [x2, y2] = pt(a1, r0), [x3, y3] = pt(a0, r0), on = cur === e;
    p.push(`<path d="M${x0},${y0}A${R},${R} 0 0 1 ${x1},${y1}L${x2},${y2}A${r0},${r0} 0 0 0 ${x3},${y3}Z" fill="${c}" opacity="${on ? 1 : 0.42}" stroke="#fff" stroke-width="2.5"/>`);
    const [tx, ty] = pt((a0 + a1) / 2, (R + r0) / 2);
    p.push(`<text x="${tx}" y="${ty + 4}" font-size="${l.length > 3 ? 11.5 : 13}" font-weight="700" fill="${on ? "#fff" : "#333D4B"}" text-anchor="middle">${l.replace("극단적 ", "극단")}</text>`);
    s0 = e;
  });
  [0, 25, 50, 75, 100].forEach((t) => { const [tx, ty] = pt((t / 100) * Math.PI, r0 - 12); p.push(`<text x="${tx}" y="${ty + 4}" font-size="11.5" fill="#6B7684" text-anchor="middle">${t}</text>`); });
  const [nx, ny] = pt((Math.max(0, Math.min(100, v)) / 100) * Math.PI, r0 - 22);
  p.push(`<line x1="${cx}" y1="${cy}" x2="${nx}" y2="${ny}" stroke="#191F28" stroke-width="4.5" stroke-linecap="round"/><circle cx="${cx}" cy="${cy}" r="8" fill="#191F28"/>`);
  return `<svg viewBox="0 0 320 172" width="100%" style="max-width:460px;display:block" role="img" aria-label="공포·탐욕 지수 ${v.toFixed(0)}">${p.join("")}</svg>`;
}
// 추이 차트: 지수(0~100, 오른쪽 눈금) + 코스피(보라, 왼쪽 눈금), 십자선 정보창
function drawFgHist(el, h, n) {
  if (!el || !h || !h.d) return;
  const all = h.d.length, s0 = Math.max(0, all - (n || all));
  const d = h.d.slice(s0), v = h.v.slice(s0), k = (h.kospi || []).slice(s0), N = d.length;
  const ok = (x) => x !== null && x !== undefined && isFinite(x);
  const W = Math.max(280, el.clientWidth), H = W < 560 ? 240 : 300, PL = 8, PR = 44, PT = 10, PB = 24, HP = H - PT - PB;
  const X = (i) => PL + (N < 2 ? 0 : (i / (N - 1)) * (W - PL - PR)), Y = (q) => PT + (1 - q / 100) * HP;
  const kv = k.filter(ok), klo = Math.min(...kv) * 0.97, khi = Math.max(...kv) * 1.02, KY = (q) => PT + (1 - (q - klo) / (khi - klo)) * HP, q = [];
  let b0 = 0;
  FGZ.forEach(([e, , c]) => { q.push(`<rect x="${PL}" y="${Y(e)}" width="${W - PL - PR}" height="${Y(b0) - Y(e)}" fill="${c}" opacity=".42"/>`); b0 = e; });
  [25, 45, 55, 75].forEach((t) => q.push(`<line x1="${PL}" x2="${W - PR}" y1="${Y(t)}" y2="${Y(t)}" stroke="#4E5968" stroke-width="1.2" stroke-dasharray="4 3" opacity=".75"/>`));
  [0, 25, 50, 75, 100].forEach((t) => q.push(`<text x="${W - PR + 6}" y="${Y(t) + 4}" font-size="12" fill="${CH.sub}">${t}</text>`));
  if (kv.length > 1) {
    let s = "", pen = false; k.forEach((x, i) => { if (!ok(x)) { pen = false; return; } s += `${pen ? "L" : "M"}${X(i).toFixed(1)},${KY(x).toFixed(1)}`; pen = true; });
    q.push(`<path d="${s}" fill="none" stroke="#7C3AED" stroke-width="1.6" opacity=".75"/>`);
  }
  q.push(`<path d="${v.map((x, i) => (i ? "L" : "M") + X(i).toFixed(1) + "," + Y(x).toFixed(1)).join("")}" fill="none" stroke="${CH.ink}" stroke-width="2" stroke-linejoin="round"/>`);
  const XT = W < 560 ? 2 : 4;
  for (let j = 0; j <= XT; j++) { const i = Math.round((j / XT) * (N - 1)); q.push(`<text x="${X(i)}" y="${H - 6}" font-size="12" fill="${CH.sub}" text-anchor="${j === 0 ? "start" : j === XT ? "end" : "middle"}">${d[i].slice(2).replace(/-/g, ".")}</text>`); }
  q.push(`<circle cx="${X(N - 1)}" cy="${Y(v[N - 1])}" r="4" fill="${fgZone(v[N - 1])[2]}"/>`);
  q.push(`<line id="fgx" y1="${PT}" y2="${PT + HP}" stroke="#191F28" stroke-width="1.2" stroke-dasharray="3 3" visibility="hidden"/><line id="fgy" x1="${PL}" x2="${W - PR}" stroke="#191F28" stroke-width="1.2" stroke-dasharray="3 3" visibility="hidden"/><circle id="fgc" r="4.5" fill="#fff" stroke="${CH.ink}" stroke-width="2" visibility="hidden"/>`);
  el.innerHTML = `<div class="chart-wrap" style="position:relative"><svg width="${W}" height="${H}" style="display:block;touch-action:pan-y">${q.join("")}<rect class="fgh" x="${PL}" y="0" width="${W - PL - PR}" height="${H}" fill="transparent"/>${axTagSvg()}</svg><div class="tip fixed" hidden></div></div>`;
  const svg = el.querySelector("svg"), tip = el.querySelector(".tip"), lx = el.querySelector("#fgx"), ly = el.querySelector("#fgy"), cc = el.querySelector("#fgc");
  const show = (ev) => {
    const r = svg.getBoundingClientRect(), mx = (ev.touches ? ev.touches[0].clientX : ev.clientX) - r.left;
    const i = Math.max(0, Math.min(N - 1, Math.round(((mx - PL) / (W - PL - PR)) * (N - 1)))), z = fgZone(v[i]);
    lx.setAttribute("x1", X(i)); lx.setAttribute("x2", X(i)); lx.setAttribute("visibility", "visible");
    const my = (ev.touches ? ev.touches[0].clientY : ev.clientY) - r.top;
    crossY(ly, my, PT, PT + HP);
    axTagSet(svg, { W, PR, yy: my, yt: my >= PT && my <= PT + HP ? ((1 - (my - PT) / HP) * 100).toFixed(0) : null, xx: X(i), dt: axDate(d[i]), dy: H - 10 });
    cc.setAttribute("cx", X(i)); cc.setAttribute("cy", Y(v[i])); cc.setAttribute("visibility", "visible");
    tip.hidden = false; tip.classList.toggle("at-r", mx < W / 2);
    tip.innerHTML = `<b>${d[i]}</b><div class="r"><span><i style="background:${CH.ink}"></i>공포·탐욕</span><span style="color:${z[2]}">${v[i].toFixed(0)} · ${z[1]}</span></div><div class="r"><span><i style="background:#7C3AED"></i>코스피</span><span>${ok(k[i]) ? fmtN(k[i], 0) : "–"}</span></div>`;
  };
  const hide = () => { tip.hidden = true; [lx, ly, cc].forEach((n) => n.setAttribute("visibility", "hidden")); axTagSet(svg, null); };
  const hit = el.querySelector(".fgh");
  hit.addEventListener("mousemove", show); hit.addEventListener("touchstart", show, { passive: true }); hit.addEventListener("touchmove", show, { passive: true });
  hit.addEventListener("mouseleave", hide);
}

// ── 드래그 확대/축소(HTS식, 12.25 사용자) ─────────────────────────────
// 마우스로 오른쪽 드래그 = 드래그한 기간만 확대, 왼쪽 드래그 = 데이터 전체 기간. 휴대폰(손가락)은 기존 기간 버튼만.
// zoomable(el, total, a0, b0, render[, init]): render(a, b) = 전체 자료의 a~b번째(포함)만 그림. init이 있으면 처음 그림은 init().
function zoomable(el, total, a0, b0, render, init) {
  if (!el) return;
  const go = (a, b, first) => {
    el._zw = [a, b];
    if (first && init) init(); else render(a, b);
    el.style.position = el.style.position || "relative";
    let hint = el.querySelector(":scope > .zhint");
    const zoomed = !first;
    if (zoomed && !(a === 0 && b === total - 1)) {
      if (!hint) { hint = document.createElement("div"); hint.className = "zhint"; el.appendChild(hint); }
      hint.textContent = "확대 중 · 왼쪽으로 드래그하면 전체 기간";
    } else if (zoomed) {
      if (!hint) { hint = document.createElement("div"); hint.className = "zhint"; el.appendChild(hint); }
      hint.textContent = "전체 기간 · 오른쪽으로 드래그하면 확대";
    }
    hook(a, b);
  };
  const hook = (a, b) => {
    const hit = el.querySelector("rect.hit, #zh, rect.fgh"); if (!hit) return;
    const svg = hit.ownerSVGElement, len = b - a + 1;
    let x0 = null, sel = null;
    const fx = (cx) => { const r = hit.getBoundingClientRect(); return Math.max(0, Math.min(1, (cx - r.left) / r.width)); };
    hit.addEventListener("pointerdown", (e) => {
      if (e.pointerType !== "mouse" || e.button !== 0) return;
      x0 = e.clientX; try { hit.setPointerCapture(e.pointerId); } catch (_) {}
      sel = document.createElementNS("http://www.w3.org/2000/svg", "rect");
      sel.setAttribute("y", hit.getAttribute("y") || 0); sel.setAttribute("height", hit.getAttribute("height"));
      sel.setAttribute("fill", "rgba(49,130,246,.12)"); sel.setAttribute("stroke", "rgba(49,130,246,.5)"); sel.setAttribute("pointer-events", "none");
      sel.setAttribute("width", 0); svg.insertBefore(sel, hit);
      e.preventDefault();
    });
    hit.addEventListener("pointermove", (e) => {
      if (x0 === null || !sel) return;
      const r = svg.getBoundingClientRect(), sx = svg.viewBox && svg.viewBox.baseVal && svg.viewBox.baseVal.width ? svg.viewBox.baseVal.width / r.width : 1;
      const p0 = (Math.min(x0, e.clientX) - r.left) * sx, p1 = (Math.max(x0, e.clientX) - r.left) * sx;
      sel.setAttribute("x", p0); sel.setAttribute("width", p1 - p0);
      sel.setAttribute("fill", e.clientX >= x0 ? "rgba(49,130,246,.12)" : "rgba(139,149,161,.15)");
    });
    const end = (e) => {
      if (x0 === null) return;
      const dx = e.clientX - x0, f0 = fx(Math.min(x0, e.clientX)), f1 = fx(Math.max(x0, e.clientX));
      x0 = null; if (sel) { sel.remove(); sel = null; }
      if (dx > 8) {
        const i0 = Math.round(f0 * (len - 1)), i1 = Math.round(f1 * (len - 1));
        if (i1 - i0 >= 4) go(a + i0, a + i1);   // 5개 봉 이상일 때만 확대
      } else if (dx < -8) go(0, total - 1);
    };
    hit.addEventListener("pointerup", end);
    hit.addEventListener("pointercancel", () => { x0 = null; if (sel) { sel.remove(); sel = null; } });
  };
  go(a0, b0, true);
}
// 자료 객체의 길이 L인 배열을 모두 a~b로 자름(한 단계 안쪽 객체는 그대로)
function sliceAll(o, L, a, b) { const r = {}; for (const k in o) r[k] = Array.isArray(o[k]) && o[k].length === L ? o[k].slice(a, b + 1) : o[k]; return r; }
// 추세선(장기·단기·지난 선)을 b번째 날까지로 자름: b 뒤에 시작한 선은 빼고, 오늘까지 이어지던 선은 b에서 끝냄(로그 선)
function cutTL(T, dates, b) {
  if (!T) return null;
  const idx = (ds) => { const j = dates.findIndex((q) => q >= ds); return j; };
  const one = (L) => {
    if (!L) return null;
    const ja = idx(L.d0), jB = idx(L.d1); if (ja < 0 || ja > b) return null;
    const o = { ...L };
    if (jB < 0 || jB > b) { const J = jB < 0 ? dates.length - 1 : jB; o.p1 = J > ja ? L.p0 * Math.pow(L.p1 / L.p0, (b - ja) / (J - ja)) : L.p1; o.d1 = dates[b]; }
    if (o.db && (idx(o.db) < 0 || idx(o.db) > b)) delete o.db;
    return o;
  };
  const m = one(T); if (!m) return null;
  m.prev = (T.prev || []).map(one).filter(Boolean); m.shorts = (T.shorts || []).map(one).filter(Boolean);
  return m;
}
// 일봉 ETF 자료를 b번째 날까지로 자름(지표·신호·구간 모두)
function cutEtf(c, b) {
  const N = c.dates.length, o = sliceAll(c, N, 0, b), ok = (i) => i <= b;
  o.events = Object.fromEntries(Object.entries(c.events || {}).map(([k, a]) => [k, a.filter(ok)]));
  o.theme_events = (c.theme_events || []).filter((e) => e.i <= b);
  o.high_runs = (c.high_runs || []).filter((r) => r.from <= b).map((r) => ({ ...r, to: Math.min(r.to, b) }));
  o.traps = (c.traps || []).filter((r) => r.from <= b).map((r) => ({ ...r, to: Math.min(r.to, b) }));
  o.div_lines = (c.div_lines || []).filter((d) => (d.at ?? Math.max(...(d.price || [0]))) <= b);
  o.trend = null; o.trend_w = null; o.trend_long = cutTL(c.trend_long, c.dates, b);
  return o;
}
// 확대 차트 자료(z)를 b번째 봉까지로 자름
function cutZ(z, b) { const o = sliceAll(z, z.v.length, 0, b); if (z.tlong) o.tlong = cutTL(z.tlong, z.d, b); o.tlines = null; return o; }
