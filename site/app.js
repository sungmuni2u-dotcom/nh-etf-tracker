"use strict";
let D = null;
const $app = document.getElementById("app");

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const num = (v, d = 1) => (v === null || v === undefined || Number.isNaN(v) ? "–" : Number(v).toLocaleString("ko-KR", { maximumFractionDigits: d, minimumFractionDigits: 0 }));
const pct = (v, d = 1) => (v === null || v === undefined ? "–" : `<span class="${v > 0 ? "up" : v < 0 ? "down" : ""}">${v > 0 ? "+" : ""}${num(v, d)}%</span>`);
const eok = (won) => (won === null || won === undefined ? "–" : Math.abs(won) >= 1e12 ? `${won > 0 ? "+" : ""}${num(won / 1e12, 2)}조` : `${won > 0 ? "+" : ""}${num(won / 1e8, 0)}억`);
const num2 = (v) => (v === null || v === undefined || Number.isNaN(v) ? "–" : Number(v).toLocaleString("ko-KR", { minimumFractionDigits: 2, maximumFractionDigits: 2 }));
// 시가총액(원) → "1.23조" / "4,567억"
const capFmt = (won) => (won === null || won === undefined ? "–" : won >= 1e12 ? `${num(won / 1e12, 2)}조` : `${num(won / 1e8, 0)}억`);
const jo = (won) => (won === null || won === undefined ? "–" : `${won > 0 ? "+" : ""}${num(won / 1e12, 2)}조`);
const safeUrl = (u) => (/^https?:\/\//i.test(u || "") ? esc(u) : "#");

let _sid = 0;
const BROAD = ["시장대표지수", "국내 지수", "대형주·그룹주", "해외 지수"];   // 테마 판정에서 빠지는 묶음
function spark(vals, w = 110, h = 28, color = null, fill = true) {
  const v = (vals || []).filter((x) => x !== null && x !== undefined);
  if (v.length < 2) return "";
  const c = color || (v[v.length - 1] >= v[0] ? "#F04452" : "#3182F6");
  const mn = Math.min(...v), mx = Math.max(...v), r = mx - mn || 1;
  const xy = v.map((x, i) => [((i / (v.length - 1)) * w).toFixed(1), (h - 2 - ((x - mn) / r) * (h - 4)).toFixed(1)]);
  const pts = xy.map((p) => p.join(",")).join(" ");
  const id = "g" + (++_sid);
  const area = fill ? `<defs><linearGradient id="${id}" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="${c}" stop-opacity=".22"/><stop offset="1" stop-color="${c}" stop-opacity="0"/></linearGradient></defs><polygon fill="url(#${id})" points="0,${h} ${pts} ${w},${h}"/>` : "";
  return `<svg class="spark" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true">${area}<polyline fill="none" stroke="${c}" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round" points="${pts}"/></svg>`;
}

const verdictBadge = (v) => {
  const cls = { "진입 신호": "b-up-s", "매수 검토": "b-down", "매도 검토": "b-event", "이탈 신호": "b-event-s" }[v] || "";
  return `<span class="badge ${cls}">${esc(vl(v))}</span>`;
};
// 화면 표시용 이름: 매매 권유로 읽히지 않게 '상태'로 표시 (내부 값은 그대로)
const VL = { "진입 신호": "강세 전환", "매수 검토": "과매도", "매도 검토": "과매수", "이탈 신호": "과열 경계" };
const vl = (v) => VL[v] || v;
const vtxt = (t) => String(t).replace(/매수 검토/g, "과매도 구간").replace(/매도 검토/g, "과매수 구간");
// 오늘의 ETF 3번 칸: 같은 줄의 1·2번 칸 높이에 맞추고 안쪽만 스크롤
function fitFocus() {
  // 오늘의 ETF 3번 칸: 같은 줄의 1·2번 칸 높이에 맞추고 안쪽만 스크롤
  const fits = [...document.querySelectorAll(".card.fit")];
  if (!fits.length) return;
  fits.forEach((c) => { c.style.height = "0px"; c.style.overflow = "hidden"; });  // 접어서 1·2번 칸 본래 높이를 잰다
  const hs = fits.map((c) => {
    const peers = [...c.parentElement.children].filter((x) => !x.classList.contains("fit") && Math.abs(x.offsetTop - c.offsetTop) < 4);
    return peers.length ? Math.max(...peers.map((x) => x.offsetHeight)) + "px" : "";
  });
  fits.forEach((c, k) => { c.style.height = hs[k]; c.style.overflow = ""; });
  // 넘칠 때만 아래쪽 흐림 표시, 안 넘치면 줄을 고르게 펼쳐 1번 칸 아래 끝에 맞춘다
  fits.forEach((c) => { const b = c.querySelector(".fbody"); if (b) { b.classList.remove("ovf"); b.classList.toggle("ovf", b.scrollHeight > b.clientHeight + 1); } });
}
addEventListener("resize", () => requestAnimationFrame(fitFocus));
const statusBadge = (s) => {
  const cls = { "유입 확인": "b-up-s", "유입 초기": "b-up", "이벤트성": "b-event", "이탈": "b-down" }[s] || "";
  return `<span class="badge ${cls}">${esc(s || "–")}</span>`;
};
const ox = (b) => (b === null || b === undefined ? '<span class="no">–</span>' : b ? '<span class="ok">O</span>' : '<span class="no">X</span>');
const sigBadges = (e) => (e.signals || []).map((x) => `<span class="badge ${x.startsWith("③") ? "b-event" : "b-up"}">${esc(x)}</span>`).join(" ");
// 지금 켜진 신호가 없을 때: 마지막 강세 전환이 며칠(거래일) 전이었는지
// 250일 고점과의 괴리로 본 국면 (정보 표시용)
const PHASE_CLS = { "신고가권": "b-up-s", "수렴": "b-event", "반등": "b-in", "횡보": "", "하락": "b-down" };
const PHASE_TIP = { "신고가권": "최근 20거래일 안에 250일 신고가", "수렴": "오래 횡보하며 250일 고점이 내려와 괴리가 줄어드는 구간", "반등": "괴리는 줄었지만 횡보(바닥 다지기) 기간이 짧음", "횡보": "괴리 변화가 작음", "하락": "250일 고점과의 괴리가 커지는 중" };
// (옛 추세 판단 — 지금은 쓰지 않음, 12.23 추세 판정으로 바뀜)
const TR_CLS = { "추세전환": "tr-upk", "추세확인": "tr-cf", "추세회복": "tr-rc", "하락 추세": "tr-dnk", "상승추세": "tr-hi" };
const TR_TIP = { "추세전환": "추세확인 뒤 직전 고점을 종가로 돌파 — 이후 추세확인 저점을 지키는 동안 유지", "추세확인": "하락 추세선을 넘은 뒤 눌림이 절대지지선(추세회복 때 돌파한 추세선 가격) 위에서 지지받거나, 그 아래로 내려갔다가 다시 올라섬 — 직전 고점(회복 뒤 고점)을 넘으면 추세전환", "추세회복": "종가가 하락 추세선 위로 올라섬 — 눌림이 절대지지선(돌파 지점) 위에서 멈추거나 그 아래에서 다시 올라서면 추세확인, 추세지지선(직전 추세 최저점 · 회복 직전 저점)을 깨면 실패", "하락 추세": "고점·저점이 낮아지는 중, 하락 추세선 아래", "상승추세": "의미 있는 하락 파동 없이 오르는 중 — 추세가 본격 상승하는 구간(고점 근처)" };
// 추세 판정(12.23 사용자): 장기·단기 하락 추세선(차트의 검은 선·파란 선) 기준
const TR2_CLS = { "상승추세": "tr-hi", "장기추세전환": "tr-upk", "단기추세전환": "tr-rc", "하락추세": "tr-dnk" };
const TR2_TIP = { "상승추세": "1년 최고점 뒤 장기 하락 추세선이 없음 — 고점 근처에서 오르는 중", "장기추세전환": "종가가 마지막 장기 하락 추세선(검은 선)을 돌파한 뒤 그 위에 있음", "단기추세전환": "종가가 마지막 단기 하락 추세선(파란 선)을 돌파한 뒤 그 위에 있음(장기 추세선은 아직 아래)", "하락추세": "장기·단기 하락 추세선 아래" };
const trendKey = (e) => (e && e.trend2 ? e.trend2.stage : null);
const trendBadge = (t) => !t ? '<span class="badge">–</span>' : `<span class="badge ${TR_CLS[t.stage] || ""}" title="${esc(TR_TIP[t.stage] || "")}">${esc(t.stage)}</span>${t.note ? `<span class="tr-note">${esc(t.note)}</span>` : ""}`;
const SHOW_TR = true;   // 12.23: 새 추세 판정(장기·단기 하락 추세선 기준)으로 다시 표시
const trBrk = (t) => (t && t.bd ? `${t.bd.slice(5).replace("-", "/")} 돌파 · 돌파 가격 ${num(t.bp, 0)} · 직전 저점 ${num(t.low, 0)}` : "");
const trendCell = (e) => { const k = trendKey(e), t = e && e.trend2; if (!k) return '<span class="badge">–</span>';
  const b = trBrk(t); return `<span class="badge ${TR2_CLS[k] || ""}" title="${esc((TR2_TIP[k] || "") + (b ? "\n" + b : ""))}">${esc(k)}</span>${t && t.bd ? `<span class="tr-note">${t.days === 0 ? "오늘" : t.days + "일 전"} 돌파</span>` : ""}`; };
const phaseBadge = (p) => (p ? `<span class="badge ${PHASE_CLS[p] || ""}" title="${esc(PHASE_TIP[p] || "")}">${esc(p)}</span>` : '<span class="badge" title="상장 1년 미만이라 250일 고점이 없음">1년 미만</span>');
const gapChgTxt = (v) => (v === null || v === undefined ? "–" : `${v > 0 ? "+" : ""}${num(v, 1)}%p`);
const lastSig = (e) => { if ((e.signals || []).length || !e.last_entry) return ""; const n = String(e.last_entry.name || ""), m = n.match(/^[①-⑳]/); return `<div class="faint lastsig" title="마지막 강세 전환: ${esc(n)}">최근 신호 ${m ? m[0] : esc(n)} · ${e.last_entry.days}일 전</div>`; };
// 순매수 누계 그래프: 0선을 점선으로 그리고, 누계가 + 면 빨강, - 면 파랑
function flowSpark(vals, w = 110, h = 28) {
  const v = (vals || []).filter((x) => x !== null && x !== undefined);
  if (v.length < 2) return "";
  const mn = Math.min(0, ...v), mx = Math.max(0, ...v), r = mx - mn || 1;
  const y = (x) => (h - 2 - ((x - mn) / r) * (h - 4)).toFixed(1);
  const pts = v.map((x, i) => `${((i / (v.length - 1)) * w).toFixed(1)},${y(x)}`).join(" ");
  const color = v[v.length - 1] >= 0 ? "#F04452" : "#3182F6";
  return `<svg class="spark" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" aria-hidden="true"><line x1="0" x2="${w}" y1="${y(0)}" y2="${y(0)}" stroke="#9AA3B2" stroke-dasharray="2 2" stroke-width="1"/><polyline fill="none" stroke="${color}" stroke-width="1.6" points="${pts}"/></svg>`;
}
const flowCell = (t) => t.flow_cum
  ? `${flowSpark(t.flow_cum, 90, 24)} <span class="muted">${eok(t.flow_cum[t.flow_cum.length - 1] * 1e8)}</span>`
  : `${spark(t.spark, 90, 24, "#B0B8C1", false)} <span class="muted">거래대금</span>`;
const empty = (msg, title) => `<div class="empty">${title ? `<b>${esc(title)}</b>` : ""}${esc(msg)}</div>`;
const pageHead = (title, sub) => `<div class="page-head"><h1>${title}</h1>${sub ? `<span class="muted">${sub}</span>` : ""}</div>`;
const scoreBar = (v) => `<div class="score"><b>${v ?? "–"}</b><span class="bar"><i style="width:${Math.max(0, Math.min(100, v || 0))}%"></i></span></div>`;
// 카드 클릭 → 확대 차트. ZOOM[key] = drawZoom 에 넘길 시계열(날짜·값)
const ZOOM = {};
const zkey = (z) => { if (!z || (!z.src && (!z.d || z.d.length < 2))) return ""; const k = "z" + Object.keys(ZOOM).length; ZOOM[k] = z; return k; };
const bpTxt = (v) => (v === null || v === undefined ? "–" : `<span class="${v > 0 ? "up" : v < 0 ? "down" : ""}">${v > 0 ? "+" : ""}${num(v, 0)}bp</span>`);
const tile = (title, val, sub, sp, zk, spl) => `<div class="tile${zk ? " zoomable" : ""}"${zk ? ` data-zoom="${zk}" role="button" tabindex="0" title="클릭하면 확대 차트"` : ""}><span class="t">${title}${zk ? '<span class="zi">⤢</span>' : ""}</span><span class="v${spl ? " vrow" : ""}"><span>${val}</span>${spl ? `<span class="spl">${spl}</span>` : ""}</span>${sp || ""}<span class="s">${sub}</span></div>`;
// 글로벌·매크로 지표는 장기 시세(약 10년)를 data/hist/키.json 에 따로 두고 카드를 누를 때 받는다
// VIX: 선 차트 + 나스닥100 지수 겹쳐 보기(왼쪽 눈금)
const VIXZ = () => ({ refs: [[20, "20 경계", CH.down], [30, "30 공포", CH.up]], line: true,
  sub: { src: `data/hist/ndx.json?v=${encodeURIComponent(D.global_updated || "")}`, label: "나스닥100 지수 (왼쪽 눈금)", unit: "", dec: 0, color: "#7C3AED", overlay: true } });
const histZ = (x, extra = {}) => (x && x.hist ? { title: x.name, unit: x.unit || "", src: `data/hist/${encodeURIComponent(x.key)}.json?v=${encodeURIComponent(D.global_updated || "")}`, ma: true, dec: 2, ...(x.key === "vix" ? VIXZ() : {}), ...extra } : null);
let zoomUnit = "D", zoomRange = 12;
function openZoom(k) {
  const z = ZOOM[k]; if (!z) return;
  closeZoom();
  const o = document.createElement("div"); o.className = "zoom-ov"; o.id = "zoom"; o.dataset.k = k;
  o.innerHTML = `<div class="zoom-card" role="dialog" aria-modal="true" aria-label="${esc(z.title)} 확대 차트">
    <div class="card-head"><h2>${esc(z.title)} ${help("menus/zoom")}</h2><div style="display:flex;gap:6px;align-items:center">${periodBar("z", zoomUnit, zoomRange)}<button class="zoom-x" aria-label="닫기">✕</button></div></div>
    <div class="legend" id="zlegend"></div>
    <div id="zchart" class="chart-wrap"><div class="empty">불러오는 중…</div></div>
    <span class="muted" id="znote"></span></div>`;
  document.body.appendChild(o); document.body.style.overflow = "hidden";
  o.addEventListener("click", (ev) => {
    if (ev.target === o || ev.target.closest(".zoom-x")) return closeZoom();
    const bu = ev.target.closest("[data-zu]"), br = ev.target.closest("[data-zr]");
    if (bu) { zoomUnit = bu.dataset.zu; o.querySelectorAll("[data-zu]").forEach((x) => x.classList.toggle("on", x === bu)); drawZoomNow(); }
    if (br) { zoomRange = +br.dataset.zr; o.querySelectorAll("[data-zr]").forEach((x) => x.classList.toggle("on", x === br)); drawZoomNow(); }
  });
  // 아래 칸에 함께 그릴 비교 선(z.sub.src)도 같이 받는다. {d,v} 또는 개별 ETF 차트 형식 {dates, close}
  const subP = z.sub && z.sub.src && !z.sub.d ? fetch(z.sub.src).then((r) => (r.ok ? r.json() : null)).catch(() => null)
    .then((h) => { if (h) { z.sub.d = h.d || h.dates; z.sub.v = h.v || h.close; if (z.sub.candle && h.o) Object.assign(z.sub, { o: h.o, h: h.h, l: h.l }); } delete z.sub.src; }) : Promise.resolve();
  const sub2P = z.sub2 && z.sub2.src && !z.sub2.d ? fetch(z.sub2.src).then((r) => (r.ok ? r.json() : null)).catch(() => null)
    .then((h) => { if (h) { z.sub2.d = h.d || h.dates; z.sub2.v = h.v || h.close; } delete z.sub2.src; }) : Promise.resolve();
  if (z.src && !z.d) {
    Promise.all([fetch(z.src).then((r) => (r.ok ? r.json() : Promise.reject(r.status))), subP, sub2P]).then(([h]) => { Object.assign(z, h); delete z.src; if (document.getElementById("zoom")?.dataset.k === k) drawZoomNow(); })
      .catch(() => { const el = document.getElementById("zchart"); if (el) el.innerHTML = empty("확대 차트 자료를 아직 받지 못했습니다. 다음 갱신 뒤 다시 열어 보세요."); });
  } else { drawZoomNow(); Promise.all([subP, sub2P]).then(() => { if (document.getElementById("zoom")?.dataset.k === k) drawZoomNow(); }); }   // 겹침 선은 받는 대로 다시 그림
}
// 현재 열린 확대 차트를 고른 단위(일·주·월)와 기간으로 다시 그림
function drawZoomNow() {
  const o = document.getElementById("zoom"); if (!o) return;
  const z = ZOOM[o.dataset.k]; if (!z || !z.d) return;
  const a = { ...aggregate(z, zoomUnit), unitKey: zoomUnit, sub: z.sub && z.sub.d ? z.sub : null, sub2: z.sub2 && z.sub2.d ? z.sub2 : null };
  const n = a.d.length - rangeStart(a.d, zoomRange);
  const lg = [...(a.o ? [] : [[a.color || "#F04452", a.name || a.title]]), ...(a.v2 ? [[CH.sig, a.name2]] : []), ...(a.ma ? ZMA.map(([m, c]) => [c, `${m}${UNIT_MA[zoomUnit]}`]) : []), ...(a.sub ? [[a.sub.color, a.sub.label]] : []), ...(a.sub2 ? [[a.sub2.color, a.sub2.label]] : [])];
  o.querySelector("#zlegend").innerHTML = lg.map(([c, l]) => `<span><i style="background:${c}"></i>${esc(l)}</span>`).join("");
  o.querySelector("#znote").textContent = `보관 데이터 ${z.d[0]} ~ ${z.d[z.d.length - 1]} · ${zoomUnit === "D" ? "일봉" : zoomUnit === "W" ? "주봉" : "월봉"} ${n}개 · 선 위에 마우스를 올리거나 눌러 값을 확인하세요`;
  const ze = o.querySelector("#zchart"), NZ = a.d.length;
  zoomable(ze, NZ, NZ - n, NZ - 1, (x, y) => drawZoom(ze, cutZ(a, y), y - x + 1), () => drawZoom(ze, a, n));
}
function closeZoom() { const o = document.getElementById("zoom"); if (o) { o.remove(); document.body.style.overflow = ""; } }

// 글로벌 지수 카드 순서: 윗줄 S&P500·나스닥100·코스피·코스닥, 아랫줄 반도체·러셀2000·VIX·달러인덱스
const IDX_KEYS = ["sp500", "ndx", "kospi", "kosdaq", "sox", "rut", "vix", "dxy"];
const IDX_ORD = (x) => { const i = IDX_KEYS.indexOf(x.key); return i < 0 ? 99 : i; };
function header() {
  const st = D.status || {};
  const bad = Object.entries(st).filter(([, v]) => v && v.ok === false).map(([k]) => k);
  const u = D.universe || {};
  document.getElementById("meta").innerHTML = [
    `국내 ${esc((D.kr_updated || "–").slice(5))}`,
    `글로벌 ${esc((D.global_updated || "–").slice(5))}`,
    `뉴스 ${esc(((st.news || {}).time || D.global_updated || "–").slice(5))}`,
    `ETF 목록 ${esc(u.asof || "–")} · ${u.count || 0}개`,
    bad.length ? `<span class="bad">갱신 실패: ${esc(bad.join(", "))}</span>` : "",
  ].filter(Boolean).map((x) => `<span>${x}</span>`).join("");
  aiBar();
}
// AI 해설이 멈추면(키 중단·호출 실패) 모든 화면 위쪽에 알림. 숫자·차트·신호는 AI와 무관하게 계속 갱신된다
const hrsAgo = (t) => (t ? (Date.now() - new Date(t.replace(" ", "T") + ":00+09:00")) / 36e5 : Infinity);
function aiBar() {
  const el = document.getElementById("aibar");
  if (!el) return;
  const B = D.brief || {}, A = D.theme_ai || {}, ai = B.ai || {};
  const msg = [];
  if (B.ai_fail_since || hrsAgo(ai.time) > 30) msg.push(`시장분석 AI 해설이 <b>${esc((ai.time || "–").slice(5))}</b> 이후 새로 만들어지지 않고 있습니다${B.ai_fail_since ? ` (${esc(B.ai_fail_since.slice(5))}부터 작성 실패)` : ""}.`);
  if (A.time && (A.fail_since || hrsAgo(A.time) > 96)) msg.push(`테마 AI 해설은 <b>${esc(A.time.slice(5))}</b> 작성분이 마지막입니다.`);
  el.innerHTML = msg.length ? `<div class="aibar" role="status">⚠ ${msg.join(" ")} 숫자·차트·신호는 정상 갱신되며, 해설은 이전 내용 또는 자동 문장으로 표시됩니다.</div>` : "";
}
// ───────── 테마 AI 해설 · 뉴스 논조 ─────────
const taiOf = (th) => ((D.theme_ai || {}).themes || {})[th];
const sgn0 = (v) => (v === null || v === undefined ? "–" : `<span class="${v > 0 ? "up" : v < 0 ? "down" : ""}">${v > 0 ? "+" : ""}${v}</span>`);
function toneLine(th, short) {
  const x = taiOf(th), n = x && x.news;
  if (!n) return "";
  return short ? `논조 ${sgn0(n.tone)} · 점수 ${sgn0(n.score)}`
    : `<b>뉴스 논조</b> 긍정 ${n.pos} · 중립 ${n.neu} · 부정 ${n.neg} <span class="muted">(최근 제목 ${n.n}건)</span> → 논조 <b>${sgn0(n.tone)}</b> · 뉴스 점수 <b>${sgn0(n.score)}</b> <span class="faint">(관심도 가중치 ×${n.weight})</span>`;
}
function themeAiCard(name) {
  const A = D.theme_ai || {}, x = taiOf(name);
  if (!x) return "";
  const list = (a) => (a || []).map((v) => `<li>${esc(v)}</li>`).join("");
  const old = hrsAgo(A.time) > 96 ? `<span class="faint">이 해설은 ${esc(A.time)} 작성분으로, 지금 숫자와 다를 수 있습니다.</span>` : "";
  return `<section class="card tai"><div class="card-head"><h2>AI 테마 해설 ${help("flow/ai")}</h2><span class="badge b-brand">${esc(x.state || "")}</span></div>
    <p class="mk-text">${esc(x.now || "")}</p>
    <div class="tai-g"><div><h3 class="mk-sub">거시 연결고리</h3><ul class="mk-list">${list(x.links)}</ul></div><div><h3 class="mk-sub">점검 포인트</h3><ul class="mk-list">${list(x.watch)}</ul></div></div>
    ${x.news ? `<div class="tai-news">${toneLine(name)}</div>` : ""}${old}
    <span class="faint">AI 작성 · ${esc(A.time || "")} · 사이트 수치, 연결한 거시 지표, 최근 뉴스 제목만 근거로 정리한 참고 정보입니다. 전망이나 매수·매도 권유가 아니며, 틀릴 수 있습니다.</span></section>`;
}

// ───────── 홈 ─────────
function home() {
  const r = D.regime || {};
  const rcls = r.label === "공격" ? "b-attack" : r.label === "방어" ? "b-defend" : "b-neutral";
  const nParts = (r.parts || []).length || 6;
  const pos = 50 + ((r.score || 0) / nParts) * 50;
  const regimeMsg = { "공격": "시장 지표 대부분이 우호적", "중립": "시장 지표가 엇갈림", "방어": "시장 지표 대부분이 비우호적" }[r.label] || "";
  const parts = (r.parts || []).map((p) => `<div class="factor"><span>${esc(p.name)}</span><span class="muted">${esc(p.detail)}</span><span class="dot ${p.score > 0 ? "p" : p.score < 0 ? "m" : "z"}">${p.score > 0 ? "+" : ""}${p.score}</span></div>`).join("");

  const themeMap = Object.fromEntries((D.themes || []).map((t) => [t.theme, t]));
  const rising = (D.rising || []).map((t, i) => {
    const full = themeMap[t.theme] || t;
    const chart = full.flow_cum ? flowSpark(full.flow_cum, 84, 30) : spark(full.spark, 84, 30, "#B0B8C1", false);
    return `<div class="kv clickable" data-href="#theme/${encodeURIComponent(t.theme)}"><span style="display:flex;gap:12px;align-items:center;min-width:0"><span class="rank">${i + 1}</span><span style="min-width:0"><b>${esc(t.theme)}</b><div class="muted">${statusBadge(t.status)} ${t.us_lead && t.us_lead.length ? '<span class="badge b-ok">미국 선행</span>' : ""} 점수 ${t.score}</div></span></span>${chart}</div>`;
  }).join("");

  const picks = (D.picks || []).map((e) => `<div class="kv clickable ${(e.entry_count || 0) >= 2 ? "hl" : ""}" data-href="#etf/${esc(e.code)}"><span style="min-width:0"><b>${esc(e.name)}</b><div>${sigBadges(e)}</div></span><span style="text-align:right">${spark(e.spark, 70, 26)}<span class="muted">RSI ${num(e.rsi, 0)}</span></span></div>`).join("");
  const watch = (D.etfs || []).filter((e) => e.verdict === "진입 신호" && !e.theme_ok).slice(0, 3)
    .map((e) => `<div class="kv clickable" data-href="#etf/${esc(e.code)}"><span><b>${esc(e.name)}</b><div>${sigBadges(e)} <span class="muted">테마 ${esc(e.theme_status || "–")}</span></div></span></div>`).join("");

  // 3번 칸이 비는 날: 유입 초기·확인 테마에 속한 ETF를 참고로 (신호 대기 · 추천 아님)
  const near = (D.etfs || []).filter((e) => ["유입 확인", "유입 초기"].includes(e.theme_status) && e.disparity != null)
    .sort((a, b) => a.disparity - b.disparity).slice(0, 4)
    .map((e) => `<div class="kv clickable" data-href="#etf/${esc(e.code)}"><span style="min-width:0"><b>${esc(e.name)}</b><div class="muted">${esc((e.themes || []).join(", "))} · ${statusBadge(e.theme_status)}</div>${e.mktcap ? `<div class="capv">시가총액 <b>${capFmt(e.mktcap)}</b></div>` : ""}</span><span style="text-align:right">${spark(e.spark, 70, 26)}<span class="muted" style="white-space:nowrap">이격도 ${num(e.disparity)} · RSI ${num(e.rsi, 0)}</span></span></div>`).join("");
  const dom = D.domestic || {};
  const mac = Object.fromEntries(((D.global || {}).macro || []).map((m) => [m.key, m]));
  const mtile = (k) => {
    const m = mac[k];
    if (!m) return tile(k, "–", "수집 전");
    return tile(esc(m.name), `${num2(m.last)}<span class="muted" style="font-size:13px;font-weight:600"> ${esc(m.unit || "")}</span>`, `20일 전 대비 ${m.chg_20d_bp !== undefined ? bpTxt(m.chg_20d_bp) : pct(m.chg_20d)}${m.check && !["일치", "교차 확인 못 함"].includes(m.check) ? ` · <span class="faint">${esc(m.check)}</span>` : ""}`, spark(m.spark, 160, 36), zkey(histZ(m)), "60일");
  };
  const alerts = [];
  if (D.universe && D.universe.stale) alerts.push(`매매가능 ETF 목록이 ${D.universe.stale_days}일 지났습니다. 관리자가 목록을 갱신하기 전까지 일부 ETF가 빠지거나 남아 있을 수 있습니다.`);
  const modeName = { kr: "국내", global: "글로벌", all: "전체", site: "화면" };
  Object.entries(D.status || {}).forEach(([k, v]) => {
    if (!v || v.ok !== false) return;
    const crit = (v.errors || []).filter((e) => /국내 수집 실패|글로벌 수집 실패|KRX/.test(e));
    alerts.push(`${modeName[k] || k} 갱신 실패 (${v.time}): ${(crit.length ? crit : v.errors || []).slice(0, 2).join(" / ")}`);
  });

  $app.innerHTML = `
  ${alerts.map((a) => `<div class="alert">${esc(a)}</div>`).join("")}
  <div class="page-head"><div><span class="muted">${esc(D.kr_asof || "")} 기준</span><h1>오늘의 ETF</h1></div><span class="muted">매일 이 3칸만 확인하세요</span></div>${favCard()}
  <div class="grid">
    <section class="card">
      <span class="eyebrow"><span class="n">1</span>오늘의 국면 ${help("quick")}</span>
      <div style="display:flex;align-items:center;gap:12px"><span class="badge ${rcls}" style="font-size:22px;padding:8px 16px;border-radius:12px">${esc(r.label || "–")}</span><div><b style="font-size:20px">${r.score > 0 ? "+" : ""}${r.score ?? "–"}점</b><div class="muted">${esc(regimeMsg)}</div></div></div>
      <div><div class="gauge"><i style="left:${pos}%"></i></div><div class="gauge-lbl"><span>방어</span><span>중립</span><span>공격</span></div></div>
      <div>${parts || empty("지표 수집 전")}</div>
      ${dom.fear_greed ? (() => { const fz = fgZone(dom.fear_greed.now); return `<a class="fg-line" href="#market/fg"><span>국내 공포·탐욕 지수</span><b style="color:${fz[2]}">${num(dom.fear_greed.now, 0)} · ${fz[1]}</b><span class="muted">›</span></a>`; })() : ""}
    </section>
    <section class="card">
      <div class="card-head"><span class="eyebrow"><span class="n">2</span>새로 떠오르는 테마 ${help("flow")}</span><a href="#themes" class="muted">테마 전체 보기 ›</a></div>
      <div class="list">${rising || empty("돈이 새로 들어오는 테마가 없습니다.", "조용한 날")}</div>
      <span class="muted">오른쪽 선: 외국인·기관 순매수 ${D.settings.theme.flow_chart_days || 20}일 누계 (빨강 유입 · 파랑 유출)</span>
    </section>
    <section class="card focus fit">
      <div class="card-head"><span class="eyebrow" style="color:var(--brand-ink)"><span class="n" style="background:var(--brand)">3</span>강세 전환 ETF ${help("process")}</span><a href="#signals" class="muted">신호 전체 보기 ›</a></div>
      <div class="fbody">
      <div class="list">${picks || empty("강세 전환과 테마 자금유입을 함께 갖춘 ETF가 없습니다. 하락장이나 횡보장에서는 강세 전환 신호가 드문 것이 정상입니다.", "오늘 해당 ETF 없음")}</div>
      ${watch ? `<span class="muted">신호는 났지만 테마 자금유입이 없는 ETF</span><div class="list">${watch}</div>` : ""}
      ${!picks && !watch && near ? `<span class="muted">참고 · 자금유입 테마의 ETF (아직 강세 전환 신호 없음, 이격도 낮은 순)</span><div class="list">${near}</div>` : ""}
    </div>
    </section>
  </div>
  <div class="sec-title"><h2>시장 지표 ${help("menus/home")}</h2><a href="#global" class="muted">글로벌 · 지표 ›</a></div>
  <section class="grid small">
    ${mtile("usdkrw")}${mtile("us10y")}${mtile("gold")}${mtile("vix")}${mtile("wti")}
    ${tile("외국인 20일 누적", jo(dom.foreign_20d), `기관 ${jo(dom.inst_20d)}`, spark(dom.foreign_spark, 160, 36), zkey(dom.foreign_hist && { title: "외국인·기관 20일 누적 순매수", name: "외국인 20일 누적", name2: "기관 20일 누적", unit: "억", dec: 0, noPct: true, color: "#191F28", refs: [[0, "0"]], ...dom.foreign_hist }))}
    ${tile("시장 거래대금", dom.market_value ? num(dom.market_value / 1e12, 1) + "조" : "–", `20일 평균 대비 ${pct(dom.market_value_vs20)}`, spark(dom.market_value_spark, 160, 36), zkey(dom.market_value_hist && { title: "시장 거래대금 (코스피+코스닥)", unit: "조", dec: 2, ma: true, bars: true, color: TV.bar, ...dom.market_value_hist }))}
    ${tile("ADR 20일", `${num(dom.adr_kospi, 0)} <span class="muted" style="font-size:14px">/ ${num(dom.adr_kosdaq, 0)}</span>`, "코스피 / 코스닥 · 120 과열 · 75 침체", dom.adr_hist ? spark(dom.adr_hist.v.slice(-60), 160, 36) : "", zkey(dom.adr_hist && { title: "ADR 20일 (상승 종목 수 ÷ 하락 종목 수)", name: "코스피", name2: "코스닥", dec: 0, noPct: true, color: "#191F28", refs: [[120, "120 과열", CH.up], [100, "100"], [75, "75 침체", CH.down]], ...dom.adr_hist, sub: { src: `data/hist/kosdaq.json?v=${encodeURIComponent(D.global_updated || "")}`, label: "코스닥 지수 (왼쪽 눈금)", unit: "", dec: 0, color: "#0891B2", overlay: true } }))}
  </section>
  ${themeTable((D.themes || []).filter((t) => !t.broad).slice(0, 10), "테마 자금유입 상위 10")}
  ${usThemeTable(5)}
  ${newsBlock(5, true)}`;
  requestAnimationFrame(fitFocus);
}

// ───────── 테마 ─────────
// 지수형 순위 칸: 국내 = 태극기, 해외 = 성조기(12.29 사용자). 윈도우는 국기 이모지가 글자로 보여 SVG로 그림
function flagIcon(ov) {
  if (ov) {
    const st = Array.from({ length: 13 }, (_, i) => (i % 2 ? "" : `<rect y="${(i * 24 / 13).toFixed(2)}" width="36" height="${(24 / 13).toFixed(2)}" fill="#B22234"/>`)).join("");
    const dots = Array.from({ length: 12 }, (_, i) => `<circle cx="${2 + (i % 4) * 3.4}" cy="${2 + Math.floor(i / 4) * 3.6}" r=".6" fill="#fff"/>`).join("");
    return `<svg class="flag" viewBox="0 0 36 24" width="30" height="20" role="img" aria-label="미국"><rect width="36" height="24" fill="#fff"/>${st}<rect width="14.4" height="12.9" fill="#3C3B6E"/>${dots}<rect width="36" height="24" fill="none" stroke="#D0D5DB" stroke-width=".8"/></svg>`;
  }
  const bars = (p) => p.map((b, k) => { const y = (k - 1) * 1.5 - 0.45; return b ? `<rect x="-3" y="${y}" width="6" height=".9"/>` : `<rect x="-3" y="${y}" width="2.6" height=".9"/><rect x=".4" y="${y}" width="2.6" height=".9"/>`; }).join("");
  const tri = (x, y, ang, p) => `<g transform="translate(${x} ${y}) rotate(${ang})" fill="#111">${bars(p)}</g>`;
  return `<svg class="flag" viewBox="0 0 36 24" width="30" height="20" role="img" aria-label="대한민국"><rect width="36" height="24" fill="#fff" stroke="#D0D5DB" stroke-width=".8"/>
    <g transform="rotate(33.69 18 12)"><path d="M12 12a6 6 0 0 1 12 0a3 3 0 0 1-6 0a3 3 0 0 0-6 0z" fill="#CD2E3A"/><path d="M12 12a6 6 0 0 0 12 0a3 3 0 0 0-6 0a3 3 0 0 1-6 0z" fill="#0047A0"/></g>
    ${tri(9.4, 6.3, 123.69, [1, 1, 1])}${tri(26.6, 17.7, 123.69, [0, 0, 0])}${tri(26.6, 6.3, 56.31, [0, 1, 0])}${tri(9.4, 17.7, 56.31, [1, 0, 1])}</svg>`;
}
function themeTable(rows, title, note, flat, tools) {
  if (!rows.length) return `<section class="card"><h2>${title}${tools || ""}</h2>${empty(tools ? "해당하는 테마가 없습니다." : "국내 데이터 수집 전입니다.")}</section>`;
  const w = D.settings.theme.weights;
  const GRP = { "유입 확인": "유입 확인 · 자금유입이 이어지는 테마", "유입 초기": "유입 초기 · 자금이 새로 들어오기 시작한 테마", "관찰": "관찰 · 아직 기준을 다 넘지 못한 테마", "이탈": "이탈 · 유입이 끝난 테마" };
  const body = rows.map((t, i) => `${!flat && (i === 0 || rows[i - 1].status !== t.status) ? `<tr class="grp"><td colspan="11"><span class="g-lab g-${{"유입 확인":"conf","유입 초기":"early","관찰":"watch","이탈":"out"}[t.status] || "watch"}">${esc(t.status)}</span> <span class="g-d">${esc((GRP[t.status] || t.status).split(" · ")[1] || "")} · 같은 판정 안에서 점수순</span></td></tr>` : ""}<tr class="clickable" data-href="#theme/${encodeURIComponent(t.theme)}">
    <td class="rank">${t.broad ? flagIcon(themeIsOv(t.theme)) : t.rank ?? "–"}</td><td><b>${esc(t.theme)}</b><div class="muted">${esc(t.region)} · ${esc(t.basis)} 기준${t.n_stocks ? " " + t.n_stocks + "종목" : ""}</div>${attBadge(t.theme, true) ? `<div>${attBadge(t.theme, true)}</div>` : ""}<div class="m-only">${statusBadge(t.status)}</div></td>
    <td>${scoreBar(t.score)}</td>
    <td>${ox(t.criteria.value_trend)} ${num(t.value_ratio, 2)}배 · ${t.weeks_up}주</td>
    <td>${t.criteria.flow === undefined ? '<span class="no">자료 없음</span>' : ox(t.criteria.flow) + " " + eok(t.flow_amt) + (t.flow_src === "cr" ? '<div class="faint">설정·환매</div>' : "")}</td>
    <td>${ox(t.criteria.excess_return)} ${t.excess === null ? "–" : (t.excess > 0 ? "+" : "") + num(t.excess, 1) + "%p"}</td>
    <td>${ox(t.criteria.breadth)} ${num(t.breadth, 0)}%</td>
    <td>${t.streak_days ? `<b>${t.streak_days}일</b>` : '<span class="faint">–</span>'}</td>
    <td>${(t.us_lead || []).length ? `<span class="badge b-ok">${t.us_lead.map(esc).join(", ")}</span>` : '<span class="faint">–</span>'}</td>
    <td>${statusBadge(t.status)}</td>
    <td>${flowCell(t)}</td></tr>`).join("");
  return `<section class="card"><div class="card-head"><h2>${title} ${help("menus/themes")}${tools || ""}</h2><span class="muted">${note ? esc(note) : `통과: ${D.settings.theme.pass_ratio * 100}% 이상 · ${D.settings.theme.confirm_days}거래일 이상 이어지면 유입 확인`}</span></div>
  <div class="tbl"><table><thead><tr><th>순위</th><th>테마</th><th>점수</th><th>거래대금 지속 <span class="faint">${w.value_trend}</span></th><th>외국인·기관 <span class="faint">${w.flow}</span></th><th>4주 초과수익 <span class="faint">${w.excess_return}</span></th><th>확산 <span class="faint">${w.breadth}</span></th><th>연속</th><th>미국 선행</th><th>판정</th><th>순매수 누계 ${D.settings.theme.flow_chart_days || 20}일</th></tr></thead><tbody>${body}</tbody></table></div></section>`;
}

let thRegion = "전체", nwRegion = "전체", thFlow = "전체", thStatus = "전체";
// 두 묶음 필터 (묶음마다 하나씩 고를 수 있고, 둘 다 고르면 둘 다 맞는 테마만)
//  자금흐름: 유입전환 = 지금 '유입 늘어나는 구간'(테마 차트 ▲ 뒤 ▼ 전) · 유입둔화 = 그 밖(▼ 뒤)
//  테마판정: 4가지 기준 판정
const TH_FL = ["유입전환", "유입둔화"], TH_ST = ["유입 초기", "유입 확인", "이탈", "이벤트성", "관찰"];
const thFlOk = (t, g) => g === "전체" || (!!t.flow_cum_ma && (g === "유입전환") === !!themeFlowState(t).now);
const thStOk = (t, g) => g === "전체" || t.status === g;
function themesPage() {
  const inR = (t) => thRegion === "전체" || (thRegion === "해외") === themeIsOv(t.theme);
  const R0 = (D.themes || []).filter((t) => !t.broad && inR(t));
  const tools = `<span class="filters th-rg">${["전체", "국내", "해외"].map((r) => `<button data-thr="${r}" class="${r === thRegion ? "on" : ""}">${r}</button>`).join("")}</span><span class="th-grp"><span class="th-gl">자금흐름</span><span class="filters th-rg th-st">${["전체", ...TH_FL].map((g) => `<button data-thf="${g}" class="${g === thFlow ? "on" : ""}" title="${g === "전체" ? "자금흐름 구분 없이 모두" : g === "유입전환" ? "지금 유입 늘어나는 구간(테마 차트 ▲ 유입 전환 뒤)" : "유입 늘어나는 구간이 아님(테마 차트 ▼ 유입 둔화 뒤)"}">${g} <span class="fn">${R0.filter((t) => thFlOk(t, g) && thStOk(t, thStatus)).length}</span></button>`).join("")}</span></span><span class="th-grp"><span class="th-gl">테마판정</span><span class="filters th-rg th-st">${["전체", ...TH_ST].map((g) => `<button data-ths="${g}" class="${g === thStatus ? "on" : ""}" title="${g === "전체" ? "테마판정 구분 없이 모두" : `판정이 '${g}'인 테마`}">${g.replace(" ", "")} <span class="fn">${R0.filter((t) => thStOk(t, g) && thFlOk(t, thFlow)).length}</span></button>`).join("")}</span></span>`;
  const TH = R0.filter((t) => thFlOk(t, thFlow) && thStOk(t, thStatus)), BR = (D.themes || []).filter((t) => t.broad);
  $app.innerHTML = pageHead("테마 자금흐름", "어느 테마에 돈이 꾸준히 들어오는지") + (BR.length ? themeTable(BR, "국내·해외 지수형", "코스피(KODEX 200)·코스닥(KODEX 코스닥150) · 미국 S&P500·나스닥100(TIGER) · 테마 순위와 개별 ETF 판정에는 넣지 않음", true) : "") + themeTable(TH, "전체 테마", "", false, tools)
    + (() => { const cs = (D.themes || []).filter((t) => t.top_stocks && t.top_stocks.length && inR(t) && !t.broad && thFlOk(t, thFlow) && thStOk(t, thStatus)); return [...cs.filter((t) => !themeIsOv(t.theme)), ...cs.filter((t) => themeIsOv(t.theme))]; })().map((t) =>
    `<section class="card clickable" data-href="#theme/${encodeURIComponent(t.theme)}"><h3>${esc(t.theme)} ${statusBadge(t.status)} <span class="muted">ETF 보기 ›</span></h3><span class="muted">주요 구성종목: ${t.top_stocks.map((s) => esc(s.name)).join(", ")}</span>
     <span class="muted">관련 ETF: ${themeEtfs(t.theme).map((e) => esc(e.name)).join(", ")}</span></section>`).join("");
  $app.querySelectorAll("[data-thr]").forEach((b) => b.addEventListener("click", (ev) => { ev.stopPropagation(); const y = scrollY; thRegion = b.dataset.thr; themesPage(); scrollTo(0, y); }));
  // 묶음 버튼: 다시 누르면 해제(전체)
  $app.querySelectorAll("[data-thf]").forEach((b) => b.addEventListener("click", (ev) => { ev.stopPropagation(); const y = scrollY; thFlow = thFlow === b.dataset.thf ? "전체" : b.dataset.thf; themesPage(); scrollTo(0, y); }));
  $app.querySelectorAll("[data-ths]").forEach((b) => b.addEventListener("click", (ev) => { ev.stopPropagation(); const y = scrollY; thStatus = thStatus === b.dataset.ths ? "전체" : b.dataset.ths; themesPage(); scrollTo(0, y); }));
}

// ───────── 신호 ─────────
let sigFilter = "전체", phFilter = "전체", sgRegion = "전체", trFilter = "전체", dpFilter = "전체";
let sfFilter = "전체", shFilter = "전체";   // 기술적 신호: 테마 자금흐름 · 테마판정(테마 자금흐름 화면과 같은 버튼, 12.25)
// ETF의 테마(들) 중 하나라도 유입전환이면 유입전환
const etfFlOk = (e, g) => { if (g === "전체") return true; const ts = (D.themes || []).filter((t) => (t.etf_codes || []).includes(e.code) && t.flow_cum_ma); if (!ts.length) return false; const on = ts.some((t) => !!themeFlowState(t).now); return (g === "유입전환") === on; };
function signalsPage() {
  const groups = ["전체", "진입 신호", "이탈 신호", "매수 검토", "매도 검토", "관찰"];
  const PHS = ["전체", "신고가권", "수렴", "반등", "횡보", "하락", "1년 미만"], TRS = ["전체", "상승추세", "장기추세전환", "단기추세전환", "하락추세"];
  // 지역: 해외형 ETF = 해외, 나머지(국내형·금 등 실물자산) = 국내. 국내 먼저, 해외 뒤
  const rgE = (e) => sgRegion === "전체" || (sgRegion === "해외") === (e.region === "해외");
  const EE = (D.etfs || []).filter(rgE);
  const phN = (p) => EE.filter((e) => e.phase === p).length;
  // 100일 이격도: 기본 돌파 기준(112) 이상 · ETF별 평균 이격도(과거 고점이 몰린 값의 평균 = 저항 이격도, 자동으로 찾은 것만) 이상
  const DPS = ["전체", `${D.settings.signal.disparity_break}이상`, "평균 이격도 돌파"];
  const dpOk = (e, g) => g === "전체" || (e.disparity != null && (g === DPS[1] ? e.disparity >= D.settings.signal.disparity_break : e.disp_level_auto && e.disp_level != null && e.disparity >= e.disp_level));
  // 네 기준(이격도·신호 판정·250일 신고가·추세 판정)을 서로 연결: 각 줄의 숫자는 나머지 줄에서 고른 조건을 함께 적용한 개수(12.24 사용자)
  const okD = (e) => dpOk(e, dpFilter), okS = (e) => sigFilter === "전체" || e.verdict === sigFilter || e.region === sigFilter,
    okP = (e) => phFilter === "전체" || (phFilter === "1년 미만" ? !e.phase : e.phase === phFilter), okT = (e) => trFilter === "전체" || trendKey(e) === trFilter,
    okF = (e) => etfFlOk(e, sfFilter), okH = (e) => shFilter === "전체" || e.theme_status === shFilter;
  const OK = [okD, okS, okP, okT, okF, okH], but = (f) => (e) => OK.every((g) => g === f || g(e));   // 자기 줄만 빼고 나머지 조건 모두 적용
  const fD = EE.filter(but(okD)), fS = EE.filter(but(okS)), fP = EE.filter(but(okP)), fT = EE.filter(but(okT)), fF = EE.filter(but(okF)), fH = EE.filter(but(okH));
  const fR = (D.etfs || []).filter(but(null));
  const rows0 = EE.filter(but(null));
  const rows = [...rows0.filter((e) => e.region !== "해외"), ...rows0.filter((e) => e.region === "해외")];
  const body = rows.map((e) => `<tr class="clickable" data-href="#etf/${esc(e.code)}">
    <td class="wrap"><b>${esc(e.name)}</b><div class="muted">${esc(e.code)} · ${esc(e.region)} · ${e.grade}등급${e.tags ? " · " + esc(e.tags) : ""}</div>
      <div class="muted">${(e.themes || []).map(esc).join(", ")} ${statusBadge(e.theme_status)}</div></td>
    <td>${e.mktcap ? capFmt(e.mktcap) : "–"}</td>
    <td class="vcol">${verdictBadge(e.verdict)} ${sigBadges(e)}${lastSig(e)}<div class="muted">${(e.reasons || []).map((r) => esc(vtxt(r))).join(" · ")}</div></td>
    <td>${num(e.close, 0)} ${pct(e.chg_1d, 2)}<div>${spark(e.spark, 90, 22)}</div></td>
    <td><b>${num(e.disparity)}</b><div class="muted">저항 ${num(e.disp_level)}${e.disp_level_auto ? "" : " 기본"}</div></td>
    <td>${e.high_gap === null || e.high_gap === undefined ? "–" : `<b class="${e.high_gap >= -D.settings.signal.high_near_pct ? "up" : ""}">${num(e.high_gap, 1)}%</b>`} ${phaseBadge(e.phase)}<div class="muted">20일 괴리 ${gapChgTxt(e.gap_chg)} · 횡보 ${e.base_days ?? "–"}일</div><div class="muted">${D.settings.signal.trend_ma ?? 60}일선 ${e.trend_days ?? "–"}일↑</div></td>
    ${SHOW_TR ? `<td>${trendCell(e)}</td>` : ""}
    <td>${e.macd_above_zero === undefined ? "–" : ox(e.macd_above_zero)}</td>
    <td>${num(e.rsi)}${e.rsi_zone ? `<div><span class="badge ${e.rsi_zone === "과매수" ? "b-event" : "b-down"}">${esc(e.rsi_zone)}</span></div>` : ""}</td>
    <td>${e.ma_order === "정배열" ? '<span class="badge b-ok">정배열</span>' : `<span class="badge">${esc(e.ma_order || "–")}</span>`}</td>
    <td>${!e.aux ? "–" : e.aux.value ? '<span class="badge b-up">증가</span>' : '<span class="no">–</span>'}</td>
    </tr>`).join("");
  $app.innerHTML = `${pageHead("기술적 신호", "매매가능 ETF " + (D.etfs || []).length + "개")}<section class="card" id="sig-list"><h2>신호 판정 ${help("indicators")}<span class="filters th-rg">${["전체", "국내", "해외"].map((g) => `<button class="${g === sgRegion ? "on" : ""}" data-sgr="${g}">${g} <span class="fn">${g === "전체" ? fR.length : fR.filter((e) => (g === "해외") === (e.region === "해외")).length}</span></button>`).join("")}</span><button class="pc-open" id="pc-open" title="아래 목록의 ETF 차트를 한 종목씩 넘겨 보기">차트 전체보기</button><button class="pc-open pc-brk" id="pc-brk"></button></h2>
    <div class="muted">각 신호를 따로 판단합니다 (최근 ${D.settings.signal.signal_recent_days}거래일 안에 난 신호 표시).<br>
    강세 ① MACD 0선 위 눌림 후 시그널선 상향 돌파 · ② ${D.settings.signal.disparity_ma}일 이격도가 ETF별 저항값 -${D.settings.signal.disparity_band || 1} 아래에서 저항값 이상으로 확산 (저항값을 못 찾으면 ${D.settings.signal.disparity_base} → ${D.settings.signal.disparity_break}) · ④ RSI ${D.settings.signal.rsi_oversold} 이하 과매도, 상승 다이버전스면 강세 전환<br>
    강세 ⑤ 신고가 직전: 최근 ${D.settings.signal.high_quiet_days}일 신고가 없이 ${D.settings.signal.high_days}일 고점 -${D.settings.signal.high_near_pct}% 이내 + ${D.settings.signal.trend_ma}일선 ${D.settings.signal.trend_ma_days}일 이상 상승 · ⑥ 첫 ${D.settings.signal.high_days}일 신고가 + ${D.settings.signal.trend_ma}일선 상승<br>
    과열 경계 ③ RSI ${D.settings.signal.rsi_overbought} 이상 과매수에서 하락 다이버전스 (하락 예고가 아니라 과열 경계) · 이평배열·거래대금은 참고</div>
    <div class="frows fcols"><div class="fcol">
      <div class="frow"><span class="flabel">${D.settings.signal.disparity_ma}일 이격도 ${help("indicators/disp")}</span><div class="filters">${DPS.map((g) => `<button class="${g === dpFilter ? "on" : ""}" data-dp="${esc(g)}" title="${g === DPS[1] ? `이격도가 기본 돌파 기준 ${D.settings.signal.disparity_break} 이상` : g === DPS[2] ? "이격도가 이 ETF의 평균 이격도(과거 고점이 몰린 값의 평균 = 저항 이격도) 이상 · 평균을 아직 못 찾은 ETF는 제외" : ""}">${esc(g)} <span class="fn">${fD.filter((e) => dpOk(e, g)).length}</span></button>`).join("")}</div></div>
      <div class="frow"><span class="flabel">신호 판정 ${help("menus/signals")}</span><div class="filters">${groups.map((g) => `<button class="${g === sigFilter ? "on" : ""}" data-f="${esc(g)}">${esc(vl(g))} <span class="fn">${g === "전체" ? fS.length : fS.filter((e) => e.verdict === g).length}</span></button>`).join("")}</div></div>
      <div class="frow"><span class="flabel">250일 신고가 ${help("trend/structure")}</span><div class="filters">${PHS.map((g) => `<button class="${g === phFilter ? "on" : ""}" data-ph="${esc(g)}">${esc(g)} <span class="fn">${g === "전체" ? fP.length : fP.filter((e) => (g === "1년 미만" ? !e.phase : e.phase === g)).length}</span></button>`).join("")}</div></div></div><div class="fcol">
      <div class="frow"><span class="flabel">자금 흐름 ${help("menus/themes")}</span><div class="filters">${["전체", ...TH_FL].map((g) => `<button class="${g === sfFilter ? "on" : ""}" data-sff="${g}" title="${g === "전체" ? "자금흐름 구분 없이 모두" : g === "유입전환" ? "이 ETF의 테마가 지금 유입 늘어나는 구간(테마 차트 ▲ 유입 전환 뒤)" : "이 ETF의 테마가 유입 늘어나는 구간이 아님(▼ 유입 둔화 뒤)"}">${g} <span class="fn">${g === "전체" ? fF.length : fF.filter((e) => etfFlOk(e, g)).length}</span></button>`).join("")}</div></div>
      <div class="frow"><span class="flabel">테마 판정 ${help("menus/themes")}</span><div class="filters">${["전체", ...TH_ST].map((g) => `<button class="${g === shFilter ? "on" : ""}" data-shf="${g}" title="${g === "전체" ? "테마판정 구분 없이 모두" : `이 ETF의 테마 판정이 '${g}'`}">${g.replace(" ", "")} <span class="fn">${g === "전체" ? fH.length : fH.filter((e) => e.theme_status === g).length}</span></button>`).join("")}</div></div>
      ${SHOW_TR ? `<div class="frow"><span class="flabel">추세 판정 ${help("trend/wave")}</span><div class="filters">${TRS.map((g) => `<button class="${g === trFilter ? "on" : ""}" data-tr="${esc(g)}">${esc(g)} <span class="fn">${g === "전체" ? fT.length : fT.filter((e) => trendKey(e) === g).length}</span></button>`).join("")}</div></div>` : ""}
    </div>
    </div>
    <div class="tbl"><table><thead><tr><th>ETF · 테마</th><th>시가총액</th><th>신호판정</th><th>종가 · 60일</th><th>이격도${D.settings.signal.disparity_ma}</th><th>250일 고점 대비</th>${SHOW_TR ? "<th>추세 판정</th>" : ""}<th>MACD</th><th>RSI</th><th>이평배열</th><th>거래대금</th></tr></thead><tbody>${body || `<tr><td colspan="10">${empty(`최근 ${D.settings.signal.signal_recent_days}거래일 안에 이 조건에 해당하는 ETF가 없습니다. 하락장·횡보장에서는 강세 전환 신호가 드뭅니다. 「전체」를 누르면 ETF마다 마지막 강세 전환이 며칠 전이었는지 볼 수 있습니다.`, "해당 ETF 없음")}</td></tr>`}</tbody></table></div></section>
    ${backtestBlock()}`;
  $app.querySelectorAll("[data-f]").forEach((b) => b.addEventListener("click", () => { sigFilter = b.dataset.f; signalsPage(); }));
  $app.querySelectorAll("[data-dp]").forEach((b) => b.addEventListener("click", () => { dpFilter = b.dataset.dp; signalsPage(); }));
  $app.querySelectorAll("[data-ph]").forEach((b) => b.addEventListener("click", () => { phFilter = b.dataset.ph; signalsPage(); }));
  $app.querySelectorAll("[data-tr]").forEach((b) => b.addEventListener("click", () => { trFilter = b.dataset.tr; signalsPage(); }));
  $app.querySelectorAll("[data-sff]").forEach((b) => b.addEventListener("click", () => { const y = scrollY; sfFilter = b.dataset.sff; signalsPage(); scrollTo(0, y); }));
  $app.querySelectorAll("[data-shf]").forEach((b) => b.addEventListener("click", () => { const y = scrollY; shFilter = b.dataset.shf; signalsPage(); scrollTo(0, y); }));
  const po = document.getElementById("pc-open");
  if (po) po.addEventListener("click", () => { const codes = [...$app.querySelectorAll("#sig-list tr[data-href]")].map((r) => r.dataset.href.replace("#etf/", ""));
    popTitle = [sgRegion, dpFilter, sigFilter === "전체" ? "전체" : vl(sigFilter), phFilter, trFilter, sfFilter, shFilter].filter((x) => x && x !== "전체").join(" · ") || "전체";
    popChart(codes.length ? codes : (D.etfs || []).map((e) => e.code), 0); });
  const pb = document.getElementById("pc-brk");   // 추세선 돌파 종목만 차트로(12.29 사용자) — 아래 목록 안에서, 최신 거래일이 돌파한 날인 종목
  if (pb) {
    const xn = (c) => ((D.etfs || []).find((e) => e.code === c)?.trend2 || {}).xn;
    const cs = [...$app.querySelectorAll("#sig-list tr[data-href]")].map((r) => r.dataset.href.replace("#etf/", "")).filter((c) => xn(c) === 0);
    pb.innerHTML = `추세선 돌파 <span class="fn">${cs.length}</span>`; pb.disabled = !cs.length;
    pb.title = "최신 거래일에 장기·단기 하락 추세선을 종가로 돌파한 ETF만 차트로 보기";
    pb.addEventListener("click", () => { popTitle = "추세선 돌파"; popChart(cs, 0); });
  }
  $app.querySelectorAll("[data-sgr]").forEach((b) => b.addEventListener("click", () => { const y = scrollY; sgRegion = b.dataset.sgr; signalsPage(); scrollTo(0, y); }));
}

function backtestBlock() {
  const b = D.backtest || {};
  const H = ["5일", "10일", "20일"];
  const types = b.types || [];
  const base = types.find((t) => t.key === "_base");
  const cell = (t, k) => {
    const v = (t.horizons || {})[k];
    if (!v) return "<td>–</td>";
    const bv = base && t !== base ? (base.horizons || {})[k] : null;
    const diff = bv ? v.avg - bv.avg : null;
    return `<td>${pct(v.avg, 2)} <span class="muted">· 상승 ${num(v.win, 0)}%</span>${diff === null ? "" : `<div class="muted">기준 대비 ${diff >= 0 ? "+" : ""}${num(diff, 2)}%p</div>`}</td>`;
  };
  // 표본: 신호 난 날 수(같은 날 여러 ETF는 하루) · ETF 수 · 시장 국면(KODEX 200이 120일선 위=상승장/아래=하락장)별 횟수와 20일 뒤 평균
  const smp = (t) => { const m = t.sample; if (!m) return "";
    const mr = ((D.settings || {}).backtest || {}).min_regime || 30;
    const r = (n, v) => `${n}회${v === null || v === undefined ? "" : ` (20일 ${pct(v, 1)})`}${n < mr ? ' <span class="badge b-event">적음</span>' : ""}`;
    return `<div class="muted bt-smp">${m.low ? '<span class="badge b-event">표본 적음 · 참고 수준</span> ' : ""}신호 난 날 ${num(m.days, 0)}일 · ETF ${m.etfs}개<br>상승장 ${r(m.up, m.up_r20)} · 하락장 ${r(m.down, m.down_r20)}</div>`; };
  const rows = types.map((t) => `<tr${t === base ? ' style="background:var(--line2)"' : ""}><td class="wrap"><b>${esc(t.name)}</b>${t === base ? "" : ` <span class="muted">${esc({ "진입": "강세 전환", "이탈": "과열 경계" }[t.kind] || t.kind)}</span>`}${smp(t)}</td><td>${num(t.signals, 0)}</td>${H.map((k) => cell(t, k)).join("")}</tr>`).join("");
  return `<section class="card"><h2>신호별 과거 검증 ${help("limits/backtest")}</h2><span class="muted">${esc(b.period_from || "")} ~ ${esc(b.period_to || "")} · 추적 대상 ETF 전체 · 신호가 난 날 종가 기준 이후 평균 수익률과 상승 확률 · <b>기준</b>은 같은 기간 아무 날에나 샀을 때로, 신호가 평소보다 나았는지 비교하는 잣대입니다 · 과거 결과가 미래를 보장하지 않습니다</span>
  <div class="tbl"><table class="bt-tbl"><thead><tr><th>신호</th><th>횟수</th><th>5일 뒤</th><th>10일 뒤</th><th>20일 뒤</th></tr></thead><tbody>${rows || `<tr><td colspan="5">${empty("검증할 데이터가 아직 부족합니다")}</td></tr>`}</tbody></table></div>
  ${types.some((t) => t.kind === "이탈") ? `<div class="bt-note"><b>③ 과열 경계를 읽는 법:</b> ③은 과열(RSI ${D.settings.signal.rsi_overbought} 이상) 뒤 오르는 힘이 약해지는 모양을 표시합니다. 위 표처럼 과거에는 신호 뒤에도 평균적으로 올랐습니다. '곧 떨어진다'는 예고가 아니라 '과열 구간이니 추격은 조심'하라는 경계 표시로 보세요.</div>` : ""}</section>`;
}

// ───────── 시장분석 ─────────
const BRIEF_GROUPS = [["us", "미국 증시"], ["kr", "국내 증시"], ["fx", "환율 · 달러"], ["rate", "미국 금리"], ["oil", "원유"], ["gold", "금"]];
const BRIEF_KEYS = { us: ["sp500", "ndx", "sox", "rut", "vix"], kr: ["kospi", "kosdaq"], fx: ["usdkrw", "dxy", "jpykrw"], rate: ["us10y", "us2y", "t10y2y", "us3m"], oil: ["wti"], gold: ["gold"] };
const stateBadge = (s) => {
  const t = String(s || "");
  const cls = /상승|강세|반등|회복/.test(t) && !/하락 추세/.test(t) ? "b-up" : /하락|약세|조정|급락/.test(t) ? "b-down" : "";
  return t ? `<span class="badge ${cls}">${esc(t)}</span>` : "";
};
const chgCell = (f, k) => {
  const v = f[k];
  if (v === null || v === undefined) return "<td>–</td>";
  return f.chg_unit === "bp" ? `<td><span class="${v > 0 ? "up" : v < 0 ? "down" : ""}">${v > 0 ? "+" : ""}${num(v, 0)}bp</span></td>` : `<td>${pct(v)}</td>`;
};
const posBar = (p) => (p === null || p === undefined ? "–" : `<span class="pos1y" title="1년 최저 0 ~ 최고 100 중 ${num(p, 0)}"><i style="left:${Math.max(0, Math.min(100, p))}%"></i></span>`);
// 다가오는 주요 일정 (config/calendar.yaml) : D-n 표시
function evRows(n) {
  const today = new Date((D.kr_asof || new Date().toISOString().slice(0, 10)) + "T00:00:00Z");
  return (D.events || []).slice(0, n).map((e) => {
    const dd = Math.round((new Date(e.date + "T00:00:00Z") - today) / 864e5);
    return `<div class="kv ev"><span><span class="badge ${e.region === "한국" ? "b-in" : "b-review"}">${esc(e.region || "")}</span> ${esc(e.title)}</span><span class="muted" style="white-space:nowrap">${esc(e.date.slice(5).replace("-", "/"))} · <b>${dd <= 0 ? "오늘" : "D-" + dd}</b></span></div>`;
  }).join("");
}
// 테마 강약: 1주·1개월 테마 가격 변화(구성 ETF 평균)와 자금흐름 판정
// 시장 신고가 흐름: 추적 ETF 중 250일 신고가·근접 비율과 국면 분포
function highsCard() {
  const h = (D.domestic || {}).highs;
  if (!h) return "";
  const PH = ["신고가권", "수렴", "반등", "횡보", "하락"];
  const COL = { "신고가권": "#F04452", "수렴": "#E8A33D", "반등": "#F7B3B9", "횡보": "#C9CED6", "하락": "#3182F6" };
  const tot = PH.reduce((a, p) => a + (h.phases[p] || 0), 0) || 1;
  const bar = `<div class="phbar">${PH.filter((p) => h.phases[p]).map((p) => `<span style="flex:${h.phases[p]};background:${COL[p]}" title="${p} ${h.phases[p]}개"></span>`).join("")}</div>
    <div class="phleg">${PH.map((p) => `<a href="#signals/list" onclick="phFilter='${p}';sigFilter='전체';trFilter='전체';sgRegion='전체';sfFilter='전체';shFilter='전체';dpFilter='전체'"><i style="background:${COL[p]}"></i>${p} <b>${h.phases[p] || 0}</b></a>`).join("")}${(D.etfs || []).length > tot ? `<span class="faint">1년 미만 ${(D.etfs || []).length - tot}개</span>` : ""}</div>`;
  const d20 = h.near_pct_20d === null || h.near_pct_20d === undefined ? "" : ` <span class="muted" style="font-size:14px">20일 전 ${num(h.near_pct_20d, 0)}%</span>`;
  const z = zkey({ title: `250일 고점 ${h.near_high_pct}% 이내 ETF 비율 (%)`, name: `고점 ${h.near_high_pct}% 이내`, name2: "오늘 신고가", dec: 1, noPct: true, color: "#191F28", ...h.hist });
  HS_Z = z;
  return `<div class="mk-grid hs-grid"><section class="card hs-l"><div class="card-head"><h2>ETF 신고가 흐름 ${help("trend/structure")}</h2><a href="#signals" class="muted">기술적 신호 ›</a></div>
    <div><div class="muted">250일 고점 ${h.near_high_pct}% 이내</div><div class="big">${num(h.near_pct, 0)}%${d20}</div><div class="muted">${h.near}개 / ${h.total}개 · 오늘 250일 신고가 ${h.new}개</div></div>
    <div class="mk-sub"><b>국면 분포</b> <span class="muted" style="font-size:13px">250일 고점과의 괴리로 본 상태 · 누르면 기술적 신호의 해당 ETF 목록으로 이동</span></div>${bar}
    <span class="faint">비율이 높을수록 많은 ETF가 1년 고점 가까이에 있다는 뜻(시장 전반이 강함). 매수·매도 신호가 아닌 상태 정보입니다.</span></section>
    <section class="card hs-r"><div class="card-head"><h2>신고가 비율 추이</h2><button class="hzbtn" data-zoom="${z}">최근 6개월 · 크게 보기 ⤢</button></div>
    <div class="legend"><span><i style="background:#191F28"></i>고점 ${h.near_high_pct}% 이내 비율 (%)</span><span><i style="background:${CH.sig}"></i>오늘 신고가 비율 (%)</span></div><div id="hschart"></div></section></div>`;
}
let HS_Z = null;
function drawHighs() {
  const el = document.getElementById("hschart"), z = HS_Z && ZOOM[HS_Z];
  if (!el || !z || !z.d) return;
  const zz = { ...z, unitKey: "D", hp: 200 }, NH = z.d.length, nh = Math.min(120, NH);
  zoomable(el, NH, NH - nh, NH - 1, (x, y) => drawZoom(el, cutZ(zz, y), y - x + 1), () => drawZoom(el, zz, nh));
}
function themeStrength(n) {
  const ch = (p, k) => (p && p.length > k ? ((1 + p[p.length - 1] / 100) / (1 + p[p.length - 1 - k] / 100) - 1) * 100 : null);
  const rows = (D.themes || []).filter((t) => t.region === "국내").slice(0, n).map((t) => `<tr class="clickable" data-href="#theme/${encodeURIComponent(t.theme)}"><td><b>${esc(t.theme)}</b>${taiOf(t.theme) ? ` <span class="tai-st" title="AI 테마 해설 상태 (누르면 테마 화면)">${esc(taiOf(t.theme).state || "")}</span>` : ""}${(() => { const r = repEtf(t); return r ? `<div><a class="rep" href="#etf/${esc(r.code)}" title="이 테마 시가총액 1위 ETF">${esc(r.name)} ›</a></div>` : ""; })()}</td><td>${statusBadge(t.status)}</td><td>${pct(ch(t.price_pct, 5))}</td><td>${pct(ch(t.price_pct, 20))}</td><td>${t.flow_amt !== null && t.flow_amt !== undefined ? `<span class="${t.flow_amt > 0 ? "up" : "down"}">${eok(t.flow_amt)}</span>` : "–"}</td></tr>`).join("");
  return rows ? `<div class="tbl"><table class="mk-tbl ts-tbl"><thead><tr><th>테마</th><th>판정</th><th>1주</th><th>1개월</th><th>외국인·기관 20일</th></tr></thead><tbody>${rows}</tbody></table></div>` : "";
}
// 처음 방문자 안내 (닫으면 이 브라우저에서는 다시 안 보임)
function welcomeBox() {
  let seen = false;
  try { seen = localStorage.getItem("welcome1") === "1"; } catch (e) { /* 저장 불가 브라우저 */ }
  if (seen) return "";
  return `<section class="card welcome"><div class="card-head"><h2>처음이신가요? 이렇게 보면 됩니다</h2><button type="button" class="wclose" onclick="try{localStorage.setItem('welcome1','1')}catch(e){};this.closest('.welcome').remove()" aria-label="안내 닫기">닫기 ✕</button></div>
    <ol class="wsteps">
      <li><b>시장분석</b> (지금 화면) — 오늘 시장 분위기와 주요 자산 흐름을 먼저 봅니다.</li>
      <li><a href="#home"><b>오늘의 ETF</b></a> — 3칸(오늘의 국면 · 새로 떠오르는 테마 · 강세 전환 ETF)만 확인합니다.</li>
      <li>관심 있는 ETF를 눌러 <b>가격 차트</b>와 신호, 구성종목 자금흐름을 확인합니다.</li>
    </ol>
    <span class="muted">화면 곳곳의 <span class="help help-demo">?</span> 버튼을 누르면 그 화면 설명으로 갑니다. 처음부터 차근차근 보려면 <a href="#guide/intro">가이드</a>를 읽어 보세요. 갱신 시간표와 색 규칙도 가이드 1장에 있습니다.</span></section>`;
}
// 국내 공포·탐욕 지수 카드 (시장분석). 시장 심리 상태 정보이며 매수·매도 판단 기준이 아님
let fgRange = 12, fgUnit = "D";   // 기간(개월, 0 = 전체) · 일/주/월
function fgSection() {
  const fg = (D.domestic || {}).fear_greed;
  if (!fg) return "";
  const z = fgZone(fg.now);
  const cmp = Object.entries(fg.cmp || {}).map(([l, x]) => `<span>${esc(l)}<b style="color:${fgZone(x)[2]}">${num(x, 0)}</b></span>`).join("");
  const fmt = { mom: (x) => pct(x, 1), adr: (x) => num(x, 0), flow: (x) => `${x > 0 ? "+" : ""}${num(x, 2)}조`, vol: (x, it) => (it.name.includes("VKOSPI") ? num(x, 1) : `${num(x, 1)}%`), hl: (x) => `${num(x, 0)}%`, psy: (x) => `${num(x, 0)}%`, fx: (x) => pct(x, 2) };
  const rows = fg.items.map((it) => {
    const zz = it.score === null ? null : fgZone(it.score);
    return `<tr><td><b>${esc(it.name)}</b><div class="muted fg-d">${esc(it.desc)}</div></td><td class="mx">${it.raw === null ? "–" : (fmt[it.key] || num)(it.raw, it)}</td>
      <td>${zz ? `<div class="fg-bar"><i style="left:${it.score}%"></i></div>` : '<span class="muted">과거 자료 쌓는 중</span>'}</td>
      <td class="fg-st" style="color:${zz ? zz[2] : "inherit"}">${zz ? `${it.score} · ${zz[1]}` : "–"}</td></tr>`;
  }).join("");
  const rb = periodBar("fg", fgUnit, fgRange);
  return `<div class="fg-top" id="fg">
  <section class="card"><div class="card-head"><h2>국내 공포·탐욕 지수 ${help("menus/fg")}</h2><span class="badge">자체 산출</span></div>
    <div class="fg-g">${fgGauge(fg.now)}<div class="fg-now" style="color:${z[2]}">${num(fg.now, 0)}</div><div class="fg-lbl" style="color:${z[2]}">${z[1]}</div>
    <div class="fg-cmp">${cmp}</div><span class="faint">${esc(fg.date)} 기준</span></div></section>
  <section class="card"><div class="card-head"><h2>항목별 점수</h2><span class="muted fg-d">0 공포 · 50 중립 · 100 탐욕 (최근 3년 범위 안 위치)</span></div>
    <table class="fg-t"><thead><tr><th>항목</th><th class="mx">현재 값</th><th style="width:36%">점수</th><th>상태</th></tr></thead><tbody>${rows}</tbody></table></section>
</div>
<section class="card"><div class="card-head"><h2>공포·탐욕 지수 추이</h2>${rb}</div>
  <div class="legend"><span><i style="background:${CH.ink}"></i>공포·탐욕 지수 (오른쪽 눈금)</span><span><i style="background:#7C3AED"></i>코스피 지수 (흐름 비교용)</span></div>
  <div id="fgh"></div>
  <p class="faint">7개 항목을 각각 최근 3년(${fg.window || 750}거래일) 값 중 어디쯤인지 0~100으로 바꾼 뒤 평균합니다(시장 폭 ADR은 절대 기준 100=중립과 반반 섞음). 25 이하 극단적 공포 · 45 이하 공포 · 55 이하 중립 · 75 이하 탐욕 · 그 위 극단적 탐욕. 시장 심리 상태를 보여주는 참고 정보이며 매수·매도 판단 기준이 아닙니다.</p></section>`;
}
function drawFgNow() {
  const fg = (D.domestic || {}).fear_greed, el = document.getElementById("fgh");
  if (!fg || !el || !fg.hist) return;
  const z = aggregate({ d: fg.hist.d, v: fg.hist.v, v2: fg.hist.kospi }, fgUnit), s0 = rangeStart(z.d, fgRange);
  const NF = z.d.length, fgw = (a, b) => drawFgHist(el, { d: z.d.slice(a, b + 1), v: z.v.slice(a, b + 1), kospi: z.v2.slice(a, b + 1) }, 0);
  zoomable(el, NF, s0, NF - 1, fgw, () => fgw(s0, NF - 1));
}
function marketPage() {
  const B = D.brief || {};
  const F = B.facts || {}, S = F.series || {};
  if (!S || !Object.keys(S).length) { $app.innerHTML = pageHead("시장분석") + empty("다음 자동 갱신 뒤 표시됩니다."); return; }
  // AI 해설이 숫자보다 3시간 넘게 오래됐으면(키 중단·실패 등) 문장과 숫자가 어긋나므로 규칙 문장으로 대신한다
  const hrs = (a, b) => (new Date(b.replace(" ", "T")) - new Date(a.replace(" ", "T"))) / 36e5;
  const aiRaw = B.ai && B.ai.sections ? B.ai : null;
  const aiOld = aiRaw && B.updated && aiRaw.time && hrs(aiRaw.time, B.updated) > 3;
  const ai = aiOld ? null : aiRaw;
  const txt = ai || B.rule || {};
  const secText = (k) => (txt.sections || []).find((s) => s.key === k) || ((B.rule || {}).sections || []).find((s) => s.key === k) || {};
  const card = ([k, title]) => {
    const fs = (BRIEF_KEYS[k] || []).map((x) => S[x]).filter(Boolean);
    if (!fs.length) return "";
    const st = secText(k);
    const rows = fs.map((f) => {
      const zk = zkey({ title: f.name, unit: f.unit === "%" ? "%" : f.unit, src: `data/hist/${encodeURIComponent(f.key)}.json?v=${encodeURIComponent(D.global_updated || "")}`, ma: true, dec: 2, ...(f.key === "vix" ? VIXZ() : {}) });
      return `<tr class="clickable" data-zoom="${zk}" title="클릭하면 확대 차트"><td><b>${esc(f.name)}</b></td><td class="r"><b>${num2(f.last)}</b><span class="muted">${esc(f.unit === "%" ? "%" : f.unit)}</span></td>${chgCell(f, "chg_5d")}${chgCell(f, "chg_20d")}${chgCell(f, "chg_60d")}${chgCell(f, "chg_250d")}<td>${posBar(f.pos_1y)}</td></tr>`;
    }).join("");
    const fl = F.flows || {};
    const flows = k === "kr" && fl.foreign_20d_eok !== null && fl.foreign_20d_eok !== undefined
      ? `<div class="mk-flows"><span>외국인 20일 <b>${eok(fl.foreign_20d_eok * 1e8)}</b></span><span>기관 20일 <b>${eok(fl.inst_20d_eok * 1e8)}</b></span><span>ADR 코스피 <b>${num(fl.adr_kospi)}</b> · 코스닥 <b>${num(fl.adr_kosdaq)}</b></span></div>` : "";
    return `<section class="card mk-card"><div class="card-head"><h2>${esc(title)}</h2>${stateBadge(st.state || fs[0].trend)}</div>
      <p class="mk-text">${esc(st.text || "")}</p>${flows}
      <div class="tbl"><table class="mk-tbl"><thead><tr><th>지표</th><th class="r">현재</th><th>1주</th><th>1개월</th><th>3개월</th><th>1년</th><th>1년 범위</th></tr></thead><tbody>${rows}</tbody></table></div><span class="faint">기준일 ${esc(fs[0].asof)} · 줄을 누르면 확대 차트 · 1년 범위 = 최근 1년 최저~최고 중 지금 위치</span></section>`;
  };
  const list = (a) => (a || []).map((x) => `<li>${esc(x)}</li>`).join("");
  const countries = (F.countries || []).map((c) => `<tr><td><b>${esc(c.name)}</b></td><td>${pct(c.chg_1d, 2)}</td><td>${pct(c.chg_20d)}</td><td>${c.above_ma60 === null || c.above_ma60 === undefined ? "–" : c.above_ma60 ? '<span class="badge b-up">60일선 위</span>' : '<span class="badge b-down">60일선 아래</span>'}</td></tr>`).join("");
  const src = ai ? `AI 해설 · ${esc(ai.time)} 작성` : "자동 요약 (규칙 문장)";
  const stale = aiOld ? `<span class="faint">AI 해설이 ${esc(aiRaw.time)} 이후 갱신되지 않아, 최신 숫자(${esc(B.updated)})로 자동으로 만든 문장을 보여줍니다.</span>` : ai && B.updated && ai.time < B.updated ? `<span class="faint">숫자는 ${esc(B.updated)} 기준으로 다시 계산됐고, 해설 문장은 ${esc(ai.time)}에 쓴 것입니다.</span>` : "";
  $app.innerHTML = `${welcomeBox()}<div class="page-head"><h1>시장분석 ${help("menus/market")}</h1><span class="muted">국내 ${esc(F.kr_asof || "–")} · 글로벌 ${esc((F.global_updated || "–").slice(5))} 갱신 자료 기준</span></div>${favCard()}
  <section class="card mk-hero"><div class="card-head"><h2>한눈에 보기</h2><span class="badge ${ai ? "b-brand" : ""}">${src}</span></div>
    <p class="mk-headline">${esc(txt.headline || "")}</p>
    <ul class="mk-list">${list(txt.summary)}</ul>
    ${ai && (ai.changes || []).length ? `<h3 class="mk-sub">직전 해설 이후 달라진 점</h3><ul class="mk-list">${list(ai.changes)}</ul>` : ""}
    ${stale}
    ${(B.archive || []).length ? `<details class="more"><summary>지난 해설 보기 (최근 7일)</summary>${B.archive.map((a) => `<div class="mk-arch"><span class="faint">${esc(a.time)}</span><b>${esc(a.headline || "")}</b><ul class="mk-list">${list(a.summary)}</ul></div>`).join("")}</details>` : ""}
    <p class="faint">최종 갱신 자료를 바탕으로 시장 상태를 정리한 참고 정보입니다. 앞으로의 가격을 예측하거나 매수·매도를 권하지 않습니다.</p></section>
  ${fgSection()}
  ${ai && ((ai.links || []).length || (ai.watch || []).length) ? `<div class="grid">
    ${(ai.links || []).length ? `<section class="card"><h2>자산 사이 연결</h2><ul class="mk-list">${list(ai.links)}</ul></section>` : ""}
    ${(ai.watch || []).length ? `<section class="card"><h2>지켜볼 부분</h2><ul class="mk-list">${list(ai.watch)}</ul></section>` : ""}</div>` : ""}
  <div class="mk-grid">
    <section class="card"><div class="card-head"><h2>테마 강약 한눈에</h2><a href="#themes" class="muted">테마 자금흐름 ›</a></div>${themeStrength(8) || empty("수집 전")}<span class="faint">테마 아래 작은 글씨 = 시가총액 1위 대표 ETF(누르면 차트) · 1주·1개월 = 테마 ETF 평균 가격 변화 · 외국인·기관 20일 = 구성종목 순매수 합계 · 줄을 누르면 테마 상세</span></section>
    <section class="card"><div class="card-head"><h2>기간별 테마 순위</h2><a href="#themes" class="muted">테마 자금흐름 ›</a></div>${themeRank() || empty("수집 전")}<span class="faint">테마 가격 = 테마 ETF 평균 · 테마 아래 = 시가총액 1위 대표 ETF(PC 화면) · 칸을 누르면 테마 상세. 순위는 지난 가격 변화이며 앞으로를 뜻하지 않습니다.</span></section>
  </div>
  <div class="mk-grid">
    <section class="card"><div class="card-head"><h2>오늘의 주도·약세 구성종목</h2><span class="muted" style="font-size:13px">${esc(D.kr_asof || "")} 장마감</span></div>${leaders() || empty("수집 전")}<span class="faint">ETF 구성종목(비중 상위 10) 중 2개 이상 ETF에 들어 있는 국내 종목의 당일 등락률(해외 종목은 전일 미국장 기준이라 제외). 테마 = 그 종목을 담은 ETF가 가장 많이 속한 테마.</span></section>
    <section class="card"><div class="card-head"><h2>다가오는 주요 일정</h2><a href="#news" class="muted">전체 일정 ›</a></div><div class="list">${evRows(6) || empty("등록된 일정이 없습니다.")}</div><span class="faint">FOMC·CPI는 미국 시간 기준이라 한국에서는 다음날 새벽(밤)에 발표됩니다.</span></section>
  </div>
  ${highsCard()}
  <div class="mk-grid">${BRIEF_GROUPS.map(card).join("")}</div>
  <div class="row">${countries ? `<section class="card"><h2>주요국 증시</h2><div class="tbl"><table><thead><tr><th>국가</th><th>1일</th><th>1개월(20일)</th><th>추세</th></tr></thead><tbody>${countries}</tbody></table></div></section>` : ""}
  ${flowGuide()}</div>`;
  drawHighs();
  drawFgNow();
  $app.querySelectorAll("[data-fgr]").forEach((bt) => bt.addEventListener("click", () => { fgRange = +bt.dataset.fgr; $app.querySelectorAll("[data-fgr]").forEach((x) => x.classList.toggle("on", x === bt)); drawFgNow(); }));
  $app.querySelectorAll("[data-fgu]").forEach((bt) => bt.addEventListener("click", () => { fgUnit = bt.dataset.fgu; $app.querySelectorAll("[data-fgu]").forEach((x) => x.classList.toggle("on", x === bt)); drawFgNow(); }));
}

// 시장 흐름 이해하기: 자산 사이의 일반적인 연결 고리 (고정 설명)
function flowGuide() {
  const items = [
    ["금리 → 주식", "금리가 오르면 예금·채권의 매력이 커지고, 기업의 이자 부담과 미래 이익의 현재 가치가 줄어 주식, 특히 성장주(기술주)에 부담이 됩니다. 금리가 내리면 반대로 작용하는 경우가 많습니다. 다만 '경기가 나빠서' 금리가 내리는 경우에는 주식도 함께 약할 수 있습니다."],
    ["달러 · 환율 → 외국인 수급", "달러가 강해지면(원/달러 상승) 외국인 입장에서는 원화 자산의 가치가 환율만큼 깎이므로 국내 주식을 파는 경향이 있습니다. 원화가 강해지면 외국인 순매수가 늘기 쉽습니다. 수출 기업에는 원/달러 상승이 실적에 도움이 되기도 해, 업종별로 영향이 다릅니다."],
    ["유가 → 물가 → 금리", "유가가 오르면 운송·생산 비용이 올라 물가를 밀어 올리고, 물가가 높으면 중앙은행이 금리를 낮추기 어려워집니다. 에너지 기업에는 이익 증가 요인이지만, 항공·화학 등 원료를 사는 업종에는 비용 부담입니다."],
    ["금", "금은 이자가 없는 자산이라 실질금리(금리 - 물가)가 내리거나, 불안감이 커지거나, 달러가 약할 때 강한 경향이 있습니다. 주식과 다르게 움직일 때가 많아 분산 자산으로 쓰입니다."],
    ["VIX (변동성 지수)", "미국 S&P500 옵션 가격으로 계산한 '앞으로 30일 동안 예상되는 흔들림'입니다. 20 아래면 평온, 20~30은 경계, 30 위는 공포 구간으로 봅니다. 급등은 주로 주가 급락과 함께 나타납니다."],
    ["미국 증시 → 한국 증시", "한국 증시는 밤사이 미국 증시, 특히 반도체 지수(필라델피아 반도체)의 흐름에 영향을 많이 받습니다. 코스피에서 반도체 대형주 비중이 커서, 반도체 업황이 지수 전체를 좌우하는 경우가 많습니다."],
    ["외국인 · 기관 수급과 ADR", "외국인·기관 순매수는 큰 자금의 방향을 보여줍니다. ADR(오른 종목 수 ÷ 내린 종목 수)은 지수가 아니라 '얼마나 많은 종목이 함께 오르는지'를 보여줘, 지수는 오르는데 ADR이 낮으면 일부 대형주만 오르는 장이라는 뜻입니다."],
    ["추세와 1년 범위 위치 읽는 법", "이 화면의 '상승 추세'는 가격이 20일·60일 이동평균선 위에 있고 3개월 변화가 플러스라는 뜻, '하락 추세'는 그 반대입니다. '1년 범위 위치'는 최근 1년 최저가를 0, 최고가를 100으로 놓았을 때 지금 가격의 자리입니다."],
  ];
  return `<section class="card"><h2>시장 흐름 이해하기</h2><span class="muted">자산 사이의 일반적인 연결 고리입니다. 시장 상황에 따라 다르게 움직일 때도 많으니, 원리를 이해하는 참고로 보세요.</span>
  ${items.map(([t, b]) => `<details class="more mk-learn"><summary>${esc(t)}</summary><p>${esc(b)}</p></details>`).join("")}</section>`;
}

// ───────── 글로벌 ─────────
function usThemeTable(limit) {
  const all = (D.global || {}).us_themes || [];
  const rows = all.slice(0, limit || all.length).map((u) => `<tr><td><b>${esc(u.name)}</b><div class="muted">${u.symbols.map(esc).join(", ")}</div></td>
    <td>${pct(u.excess_20d)}p</td><td>${num(u.value_ratio, 2)}배 · ${u.weeks_up}주</td><td>${u.streak_days}일</td><td>${u.theme ? esc(u.theme) : '<span class="faint">–</span>'}</td><td>${u.theme ? u.nh_etfs + "개" : '<span class="faint">–</span>'}</td><td>${u.strong ? '<span class="badge b-in">강세</span>' : '<span class="badge">–</span>'}</td></tr>`).join("");
  return `<section class="card"><div class="card-head"><h2>미국 테마 강도 → 국내 영향 ${help("menus/us")}</h2>${limit && all.length > limit ? `<a href="#global" class="muted">전체 ${all.length}개 보기 ›</a>` : ""}</div><span class="muted">미국 테마 ETF의 S&amp;P500 대비 4주 초과수익과 거래대금 추세. 미국에서 먼저 강해진 테마는 국내 선행 신호로 봅니다.</span>
  <div class="tbl"><table><thead><tr><th>미국 테마</th><th>4주 초과수익</th><th>거래대금 추세</th><th>연속</th><th>국내 영향 테마</th><th>관련 ETF</th><th>판정</th></tr></thead><tbody>${rows || `<tr><td colspan="7">${empty("글로벌 데이터 수집 전")}</td></tr>`}</tbody></table></div></section>`;
}

function globalPage() {
  const g = D.global || {};
  // 기준일 설명: 미국 시장 지표는 한국보다 하루 늦은 날짜. 한국 장중(09:00~15:30)에는 국내 지수·환율이 장중 값
  const US_KEYS = new Set(["sp500", "ndx", "sox", "rut", "vix", "dxy", "us10y", "us3m", "gold", "wti"]);
  const KR_LIVE = new Set(["kospi", "kosdaq", "usdkrw", "jpykrw"]);
  const kst = new Date(Date.now() + 9 * 3600e3), kToday = kst.toISOString().slice(0, 10), kMin = kst.getUTCHours() * 60 + kst.getUTCMinutes();
  const live = (x) => KR_LIVE.has(x.key) && x.asof === kToday && kMin >= 540 && kMin < 930 && kst.getUTCDay() % 6 !== 0;
  const asofNote = (x) => (live(x) ? " · 장중 값(마감 전)" : x.source === "FRED" ? " · FRED 공식, 하루~며칠 늦게 반영" : x.source === "Treasury" ? " · 미국 재무부 공식" : US_KEYS.has(x.key) ? ` · 미국 장 마감 기준` : "");
  const box = (x, extra = "") => tile(esc(x.name), `${num2(x.last)}${x.unit === "%" || x.unit === "%p" ? `<span class="muted" style="font-size:14px;font-weight:600">${esc(x.unit)}</span>` : ""} <span style="font-size:14px">${x.chg_1d_bp !== undefined ? bpTxt(x.chg_1d_bp) : pct(x.chg_1d, 2)}</span>`, `20일 전 대비 ${x.chg_20d_bp !== undefined ? bpTxt(x.chg_20d_bp) : pct(x.chg_20d)} · <span class="nw">20일선 ${x.above_ma20 ? "위" : "아래"}</span>${extra}<br><span class="faint">${esc(x.asof || "")}${asofNote(x)}</span>`, spark(x.spark, 160, 36), zkey(histZ(x)), "60일");
  const chk = (m) => (m.check === "일치" ? ' <span class="faint" title="FRED(공식) 값과 일치">✓FRED</span>' : m.check && m.check !== "교차 확인 못 함" ? ` <span class="badge b-event" title="FRED ${num(m.fred_last, 2)} (${esc(m.fred_asof || "")})">${esc(m.check)}</span>` : "");
  // 왼쪽 환율·원자재 2×2, 오른쪽 미국 금리 2×2 (아직 못 받은 금리는 자리만 표시)
  const mk = Object.fromEntries((g.macro || []).map((m) => [m.key, m]));
  const RNAME = { us10y: "미국 10년 금리", us2y: "미국 2년 금리", t10y2y: "미국 금리차(10년-2년)", us3m: "미국 3개월 금리" };
  const mbox = (k) => (mk[k] ? box(mk[k], chk(mk[k])) : RNAME[k] ? tile(esc(RNAME[k]), '<span class="faint" style="font-size:15px">수집 대기</span>', '<span class="faint">미국 재무부(공식) 자료 수집 대기 · 매시간 재시도</span>') : "");
  const fxGrid = ["usdkrw", "jpykrw", "gold", "wti"].map(mbox).join("");
  const rtGrid = ["us10y", "us2y", "t10y2y", "us3m"].map(mbox).join("");
  const macro = (g.macro || []).length ? `<div class="mk2"><div><h3 class="mk2-h">환율 · 원자재</h3><div class="grid2">${fxGrid}</div></div><div><h3 class="mk2-h">미국 금리</h3><div class="grid2">${rtGrid}</div></div></div>` : "";
  $app.innerHTML = `<div class="page-head"><h1>글로벌 · 지표 ${help("menus/global")}</h1></div><section><div class="sec-title" style="margin-bottom:12px"><h2>미국·국내 지수 · 위험 지표</h2></div><div class="grid small">${[...(g.indices || [])].sort((a, b) => IDX_ORD(a) - IDX_ORD(b)).map((x) => box(x)).join("") || empty("수집 전")}</div></section>
  <section><div class="sec-title" style="margin-bottom:12px"><h2>매크로 · 금리 · 환율 · 금 · 원유</h2></div>${macro || empty("수집 전")}<p class="muted">환율·금·원유·10년·3개월 금리는 Yahoo 시세, 2년 금리와 금리차는 미국 재무부 공식 값입니다. 미국 지표는 한국보다 하루 늦은 날짜(미국 장 마감)입니다.</p></section>
  ${usThemeTable()}`;
}

// ───────── 뉴스 ─────────
// 영문 기사는 번역한 한글 제목을 보여주고 원문 제목은 마우스를 올리면 보이게 (번역 실패 시 원문 그대로)
const newsTitle = (x) => (x.title_ko ? `<span title="${esc(x.title)}">${esc(x.title_ko)}</span> <span class="badge" style="font-size:12px;padding:1px 6px">번역</span>` : esc(x.title));
function newsBlock(limit, more, rg) {
  const n = D.news || {};
  const rows = (n.themes || []).filter((x) => rgOk(x.theme, rg)).slice(0, limit).map((x) => `<tr><td>${esc((x.time || "").slice(5))}</td><td><a href="#news/${encodeURIComponent(x.theme)}">${esc(x.theme)}</a></td><td class="wrap"><a href="${safeUrl(x.link)}" target="_blank" rel="noopener noreferrer">${newsTitle(x)}</a> <span class="muted">${esc(x.source)}</span></td><td>${x.nh_etfs}개</td><td>${x.after && x.after.d1 !== undefined ? pct(x.after.d1) : "–"} / ${x.after && x.after.w1 !== undefined ? pct(x.after.w1) : "–"}</td></tr>`).join("");
  return `<section class="card"><div class="card-head"><h2>돈의 흐름 관련 뉴스 ${help("menus/news")}</h2>${more ? '<a href="#news" class="muted">뉴스 전체 보기 ›</a>' : ""}</div><span class="muted">테마 키워드 기준 · 제목과 링크만 · 오른쪽은 뉴스가 나온 뒤 그 테마 ETF 거래대금이 평소(뉴스 직전 20거래일 평균)보다 얼마나 늘었나·줄었나입니다. 1일 = 뉴스 뒤 첫 거래일, 1주 = 첫 5거래일 평균. 장 마감(15:30) 뒤 기사는 다음 거래일부터 세며, 아직 거래일이 오지 않았으면 –로 표시합니다</span>
  <div class="tbl"><table><thead><tr><th>시각</th><th>테마</th><th>제목 (출처)</th><th>관련 ETF</th><th>뉴스 뒤 거래대금 <span class="faint">1일 / 1주</span></th></tr></thead><tbody>${rows || `<tr><td colspan="5">${empty("뉴스 수집 전")}</td></tr>`}</tbody></table></div></section>`;
}

// ───────── 뉴스 관심도 (테마별 보도량을 자기 평소와 비교 · 신호 아님) ─────────
const ATT_CLS = { "크게 늘어남": "att-hi", "늘어남": "att-up", "평소 수준": "", "줄어듦": "att-lo", "기준 쌓는 중": "att-lo" };
const attOf = (th) => ((D.news || {}).attention || {})[th];
function attBadge(th, onlyUp, short) {
  const a = attOf(th);
  if (!a) return "";
  if (onlyUp && !["크게 늘어남", "늘어남"].includes(a.level)) return "";
  const txt = a.ratio === null ? a.level : `${short ? "" : "뉴스 "}${a.level === "평소 수준" || a.level === "줄어듦" ? a.level : (short ? "" : "평소의 ") + num(a.ratio, 1) + "배"}`;
  return `<span class="badge ${ATT_CLS[a.level] || ""}" title="뉴스 관심도: 최근 기사 수를 이 테마의 평소 기사 수와 비교 (매수·매도 신호 아님)">${esc(txt)}</span>`;
}
function attBars(a, w = 112, h = 24) {
  if (!a || !a.v || !a.v.length) return "";
  const mx = Math.max(1, ...a.v), bw = w / a.v.length;
  return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" aria-label="최근 하루별 기사 수">${a.v.map((v, i) => {
    const bh = Math.max(1, (v / mx) * (h - 2)), last = i === a.v.length - 1;
    return `<rect x="${(i * bw + 1).toFixed(1)}" y="${(h - bh).toFixed(1)}" width="${Math.max(1, bw - 2).toFixed(1)}" height="${bh.toFixed(1)}" rx="1" fill="${last ? "#C5CBD3" : "var(--brand)"}"><title>${esc(a.d[i])} · ${v}건${last ? " (오늘, 수집 중)" : ""}</title></rect>`;
  }).join("")}</svg>`;
}
// 테마 지역 (새 테마도 자동 분류): 이름이 '해외'로 시작하거나, 그 테마 ETF가 모두 해외형이면 해외.
// 나머지(국내형·금 등 실물자산)는 국내. 국내 = 위쪽, 해외 = 아래쪽에 표시
const themeIsOv = (th) => { if (th.startsWith("해외")) return true; const es = themeEtfs(th); return es.length > 0 && es.every((e) => e.region === "해외"); };
const rgOk = (th, rg) => !rg || rg === "전체" || (rg === "해외") === themeIsOv(th);
const rgBtns = (attr, cur) => `<span class="filters th-rg">${["전체", "국내", "해외"].map((r) => `<button data-${attr}="${r}" class="${r === cur ? "on" : ""}">${r}</button>`).join("")}</span>`;
function attentionCard(rg) {
  const at = (D.news || {}).attention || {}, c = (D.news || {}).attention_cfg || {};
  const names = new Set((D.themes || []).map((t) => t.theme));
  const ord = { "크게 늘어남": 0, "늘어남": 1, "평소 수준": 2, "줄어듦": 3, "기준 쌓는 중": 4 };
  const rows = Object.entries(at).filter(([th]) => (!names.size || names.has(th)) && rgOk(th, rg))
    .sort((a, b) => (ord[a[1].level] - ord[b[1].level]) || ((b[1].ratio || 0) - (a[1].ratio || 0)) || ((b[1].recent || 0) - (a[1].recent || 0)))
    .map(([th, a]) => [th, a, themeIsOv(th)]);
  const card = ([th, a]) => { const today = a.v && a.v.length ? a.v[a.v.length - 1] : 0;
      const info = (a.recent === null ? `오늘 ${today}건 (수집 중)` : `최근 ${num(a.recent, 1)}건 · 평소 ${a.base === null ? "–" : num(a.base, 1) + "건"}${a.ratio === null ? ` · 기준 ${a.base_n}/${a.min_base}일` : ""}`) + (toneLine(th, true) ? `<br>${toneLine(th, true)}` : "");
      return `<div class="att-c clickable" data-href="#news/${encodeURIComponent(th)}" title="${esc(th)} 관련 뉴스·발언 모아 보기"><div class="att-t"><b>${esc(th)}</b>${attBadge(th, false, true) || ""}</div><div class="att-b"><span class="muted">${info}</span>${(a.v || []).length >= 2 ? attBars(a, 84, 22) : ""}</div></div>`; };
  if (!rows.length && !rg) return "";
  // 국내(위) · 해외(아래)로 나눠 보여줌
  const dom = rows.filter((x) => !x[2]), ov = rows.filter((x) => x[2]);
  const part = (lab, list) => list.length ? `<div class="att-sec"><span class="att-sl">${lab}</span><span class="uv-n">${list.length}</span></div><div class="att-g">${list.map(card).join("")}</div>` : "";
  const building = Object.values(at).some((a) => a.ratio === null);
  // 배수가 처음 나오는 날 = 시작일 + (최근 일수 + 기준 최소 일수) 일
  const firstDay = (() => { if (!c.start) return ""; const d = new Date(c.start + "T00:00:00"); d.setDate(d.getDate() + (c.recent_days || 3) + (c.min_base_days || 5)); return `${d.getMonth() + 1}월 ${d.getDate()}일`; })();
  return `<section class="card"><h2>테마별 뉴스 관심도 ${help("menus/news")}${rg ? rgBtns("nwr", rg) : ""}</h2><span class="muted">테마를 누르면 그 테마 뉴스·발언을 모아 보고, 이어서 자금흐름·기술적 신호로 넘어갈 수 있습니다. 테마 뉴스 기사 수를 그 테마의 평소와 비교합니다 (최근 ${c.recent_days || 3}일 하루 평균 ÷ 그 전 최대 ${c.base_days || 60}일 하루 평균, 오늘은 수집 중이라 제외). 보도량 참고값이며 매수·매도 신호가 아닙니다.${building ? ` 비교 기준이 ${c.min_base_days || 5}일 쌓이기 전에는 '기준 쌓는 중'으로 표시합니다.` : ""}</span>${building && c.start ? `<div class="gbox gtip" style="margin:0"><b>기준 쌓는 중</b>${esc(c.start.slice(5).replace("-", "월 "))}일부터 하루 기사 수를 새로 모으고 있습니다(수집 방식 개선). 평소 대비 배수는 <b>${firstDay}경</b>부터 표시됩니다. 그때까지는 오늘 모인 기사 수만 보여줍니다.</div>` : ""}
  ${part("국내 테마", dom)}${part("해외 테마", ov)}</section>`;
}

// 주식이 아닌 ETF 테마(금 등) 보조 지표: ETF 괴리율 · (금 테마) GLD 금 보유량 — 카드를 누르면 확대 차트
function goldAux(name, etfs) {
  const v = encodeURIComponent(D.kr_updated || "");
  const sg = (x, d = 2, u = "") => (x === null || x === undefined ? "–" : `<span class="${x > 0 ? "up" : x < 0 ? "down" : ""}">${x > 0 ? "+" : ""}${num(x, d)}${u}</span>`);
  const prem = etfs.filter((e) => e.premium).map((e) => tile(`괴리율 · ${esc(e.name)}`, sg(e.premium.now, 2, "%"),
    `20일 평균 ${sg(e.premium.avg20, 2, "%")} · + = 시장가가 NAV보다 비쌈`, spark(e.premium.spark, 160, 36),
    zkey({ title: `괴리율 (종가 ÷ NAV − 1, %) · ${e.name}`, unit: "%", dec: 2, noPct: true, color: "#191F28", refs: [[0, "0"]], src: `data/prem/${encodeURIComponent(e.code)}.json?v=${v}`,
      sub: { src: `data/etf/${encodeURIComponent(e.code)}.json?v=${v}`, label: `${e.name} 가격 (원, 왼쪽 눈금)`, unit: "원", dec: 0, color: "#B8860B", overlay: true } })));
  const g = name === "금" ? ((D.global || {}).gld || null) : null;
  const gl = g ? tile("GLD 금 보유량 (세계 최대 금 ETF)", `${num(g.tonnes, 1)}톤`, `20일 ${sg(g.chg20, 1, "톤")} · 60일 ${sg(g.chg60, 1, "톤")} · ${esc(g.asof)}`, spark(g.spark, 160, 36),
    zkey({ title: "GLD 금 보유량 (톤) · SPDR Gold Shares 공식 자료", unit: "톤", dec: 1, color: "#B8860B", src: `data/hist/gld_tonnes.json?v=${encodeURIComponent(D.global_updated || "")}`,
      sub: { src: `data/hist/gold.json?v=${encodeURIComponent(D.global_updated || "")}`, label: "국제 금 가격 ($/oz, 왼쪽 눈금)", unit: "$", dec: 0, color: "#191F28", overlay: true } })) : "";
  if (!prem.length && !gl) return "";
  return `<section class="card"><div class="card-head"><h2>${name === "금" ? "금 자금 보조 지표" : "ETF 보조 지표"} ${help("flow/etf")}</h2><span class="muted">카드를 누르면 확대 차트</span></div>
    <div class="grid2 gaux">${prem.join("")}${gl}</div>
    <span class="muted"><b>괴리율</b>: ETF 시장가격이 NAV(실제 자산가치)보다 높으면 +입니다. 사려는 수요가 몰리면 +로 벌어지고, 뒤이어 설정(새 좌수 발행)이 따라오는 경우가 많아 설정·환매보다 먼저 수요를 보여줍니다. 보통 ±0.5% 안에서 움직입니다.${gl ? " <b>GLD 금 보유량</b>: 미국 상장 세계 최대 금 ETF가 실제로 보관 중인 금의 양입니다. 늘면 세계적으로 금 ETF에 돈이 들어오는 중이고, 줄면 빠지는 중입니다. 국내 금 ETF 흐름이 세계 흐름과 같은 방향인지 비교해 보세요. (미국 날짜 기준, 하루 늦음)" : ""}</span></section>`;
}

// 테마 살펴보기 흐름: ① 뉴스·발언 → ② 테마 자금흐름 → ③ ETF 기술적 신호 → ④ 개별 차트
function flowSteps(th, cur, etfName) {
  const e = encodeURIComponent(th);
  const st = [["news", "뉴스·발언", `#news/${e}`], ["flow", "테마 자금흐름", `#theme/${e}`], ["etfs", "ETF 기술적 신호", `#theme/${e}/etfs`], ["chart", etfName ? `개별 차트 · ${etfName}` : "개별 차트", ""]];
  return `<nav class="steps" aria-label="테마 살펴보기 순서">${st.map(([k, l, h], i) => {
    const inner = `<i>${i + 1}</i>${esc(l)}`;
    return `${i ? '<span class="sarr">›</span>' : ""}${k === cur ? `<b class="step on" aria-current="step">${inner}</b>` : h ? `<a class="step" href="${h}">${inner}</a>` : `<span class="step dim">${inner}</span>`}`;
  }).join("")}</nav>`;
}

function newsThemePage(name) {
  const t = (D.themes || []).find((x) => x.theme === name), a = attOf(name), e = encodeURIComponent(name);
  const etfs = themeEtfs(name);
  const sig = etfs.filter((x) => x.verdict === "진입 신호");
  const today = a && a.v && a.v.length ? a.v[a.v.length - 1] : null;
  const att = a ? `<section class="card"><h2>뉴스 관심도 ${attBadge(name) || ""}</h2>
      <div class="kv"><span>${a.ratio === null ? `오늘 ${today ?? 0}건 (수집 중) · 비교 기준 쌓는 중 (${a.base_n}/${a.min_base}일)` : `최근 하루 ${num(a.recent, 1)}건 · 평소 ${num(a.base, 1)}건`}</span>${(a.v || []).length >= 2 ? `<span>${attBars(a, 160, 32)}</span>` : ""}</div>
      ${toneLine(name) ? `<div class="tai-news">${toneLine(name)}</div>` : ""}
      <span class="muted">보도량을 이 테마의 평소와 비교한 참고값입니다. 뉴스 논조는 AI가 하루 한 번 최근 제목만 보고 판단한 값(제목 앞 ▲ 긍정 · ▼ 부정)이며 매수·매도 신호가 아닙니다. 제목을 직접 읽고 분위기를 보세요.</span></section>`
    : `<section class="card"><h2>뉴스 관심도</h2>${empty("관심도 자료가 없습니다.")}</section>`;
  const crit = t ? [["거래대금", t.criteria.value_trend], [t.flow_src === "cr" ? "설정·환매" : "외국인·기관", t.criteria.flow], ["초과수익", t.criteria.excess_return], [t.basis === "ETF" && (t.etf_codes || []).length === 1 ? "20일선" : "확산", t.criteria.breadth]]
    .filter(([, v]) => v !== undefined).map(([k, v]) => `${k} ${ox(v)}`).join(" · ") : "";
  const flow = `<section class="card" style="display:flex;flex-direction:column"><h2>다음 단계: 자금이 실제로 들어오나?</h2>
      ${t ? `<div class="kv"><span>테마 판정</span><span>${statusBadge(t.status)} 점수 ${t.score}</span></div><div class="kv"><span>기준 통과</span><span>${crit}</span></div>` : `<div class="kv"><span>테마 판정</span><span class="muted">판정 자료 없음</span></div>`}
      <div class="kv"><span>이 테마 ETF</span><span>${etfs.length}개${sig.length ? ` · 강세 전환 ${sig.length}개` : ""}</span></div>
      <div class="btns"><a class="btn" href="#theme/${e}">② 테마 자금흐름 보기 ›</a><a class="btn" href="#theme/${e}/etfs">③ ETF 기술적 신호 보기 ›</a></div></section>`;
  // 테마 칩: 지금 추적 중인 테마만 (옛 이름 제외) · 국내 먼저, 해외 뒤 · 전체/국내/해외 버튼으로 거르기
  const cur = new Set((D.themes || []).filter((x) => !x.broad).map((x) => x.theme));
  const all = Object.keys((D.news || {}).attention || {}).filter((th) => !cur.size || cur.has(th));
  const names = [...all.filter((th) => !themeIsOv(th)), ...all.filter((th) => themeIsOv(th))].filter((th) => rgOk(th, nwRegion));
  const chips = names.length ? `<div class="filters chips">${names.map((th) => `<a class="chip${th === name ? " on" : ""}" href="#news/${encodeURIComponent(th)}">${esc(th)}</a>`).join("")}</div>` : "";
  $app.innerHTML = `<a href="#news" class="muted">‹ 뉴스 · 발언</a>${pageHead(`${esc(name)} 뉴스 · 발언`, "해석 없이 제목·출처·링크만")}<div class="steps-row">${flowSteps(name, "news")}${rgBtns("ntr", nwRegion)}</div>${chips}
  <div class="row">${att}${flow}</div>${themeNews(name, 40, true)}`;
  $app.querySelectorAll("[data-ntr]").forEach((b) => b.addEventListener("click", () => { const y = scrollY; nwRegion = b.dataset.ntr; newsThemePage(name); scrollTo(0, y); }));
}

let person = "전체", personAll = false;
// 뉴스·발언 점수 3단계: 뉴스 점수와 이후 5·20거래일 테마 주가·순매수의 관계 검증 (참고 표시, 점수에는 반영 안 함)
function newsVerifyCard() {
  const v = D.news_verify; if (!v) return "";
  const f2 = (x) => (x === null || x === undefined ? "–" : (x > 0 ? "+" : "") + x.toFixed(2));
  const row = (h) => { const q = v.h[h] || {}; return `<tr><td>${h}거래일 뒤</td><td class="num">${q.n_days || 0}일</td><td class="num">${q.price ? f2(q.price.mean) : "–"}</td><td class="num">${q.flow ? f2(q.flow.mean) : "–"}</td><td class="num">${q.top_minus_bottom === null || q.top_minus_bottom === undefined ? "–" : pct(q.top_minus_bottom, 1) + "p"}</td><td class="num">${q.hit === null || q.hit === undefined ? "–" : q.hit + "%"} <span class="faint">(${q.hit_n || 0})</span></td></tr>`; };
  const cls = v.verdict === "관계 있음(후보)" ? "b-up" : v.verdict === "관계 약함" ? "" : "tr-wait";
  return `<section class="card"><h2>뉴스 점수 검증 (3단계) <span class="badge ${cls}">${esc(v.verdict)}</span></h2>
  <span class="muted">날마다 쌓이는 테마별 뉴스 점수(논조 × 관심도)가 그 뒤 테마 주가·순매수와 관계가 있는지 확인합니다. <b>테마 점수에는 아직 반영하지 않습니다</b> — 관계가 확인되면 반영 여부를 따로 정합니다.</span>
  <div class="tbl"><table><thead><tr><th>기간</th><th class="num">표본(날)</th><th class="num">주가 순위상관</th><th class="num">순매수 순위상관</th><th class="num">점수 상위−하위 주가</th><th class="num">방향 일치</th></tr></thead><tbody>${row("5")}${row("20")}</tbody></table></div>
  <span class="muted">${esc(v.note || "")} · 표본 ${esc(v.first || "")} ~ ${esc(v.last || "")} (${v.days}일). 순위상관: +1에 가까우면 뉴스 점수가 높은 테마일수록 이후 더 오름, 0 근처면 관계 없음. 5일 결과는 날짜가 겹쳐 실제보다 강해 보일 수 있어, 판단은 20일 기준(${v.min_days}일 이상 쌓인 뒤)으로 합니다.</span></section>`;
}
function newsPage() {
  const n = D.news || {};
  const PORDER = ["트럼프", "워시", "머스크", "젠슨 황"];  // 버튼 순서 (목록에 없는 인물은 뒤에)
  const po = (x) => (PORDER.indexOf(x) + 1 || 99);
  const people = ["전체", ...[...new Set((n.people || []).map((p) => p.person))].sort((a, b) => po(a) - po(b))];
  const pAll = (n.people || []).filter((p) => person === "전체" || p.person === person);
  const plist = pAll.slice(0, personAll ? 80 : 25).map((p) =>
    `<div class="kv"><span class="wrap"><b>${esc(p.person)}</b> · <a href="${safeUrl(p.link)}" target="_blank" rel="noopener noreferrer">${newsTitle(p)}</a> <span class="muted">${esc(p.source)}</span></span><span class="muted" style="white-space:nowrap">${esc((p.time || "").slice(5))}</span></div>`).join("");
  const market = (n.market || []).slice(0, 20).map((p) => `<div class="kv"><span><span class="badge">${esc(p.label)}</span> <a href="${safeUrl(p.link)}" target="_blank" rel="noopener noreferrer">${newsTitle(p)}</a> <span class="muted">${esc(p.source)}</span></span><span class="muted" style="white-space:nowrap">${esc((p.time || "").slice(5))}</span></div>`).join("");
  const ev = evRows(12);
  $app.innerHTML = `${pageHead("뉴스 · 발언", "해석 없이 제목·출처·링크만")}${attentionCard(nwRegion)}${newsBlock(80, false, nwRegion)}${newsVerifyCard()}
  <div class="row"><section class="card"><h2>주요 인사 발언 (보도 제목) ${help("menus/news")}</h2><span class="muted">해석 없이 보도 제목과 출처만 보여줍니다.</span>
  <div class="filters">${people.map((g) => `<button class="${g === person ? "on" : ""}" data-p="${esc(g)}">${esc(g)}</button>`).join("")}</div>${plist || empty("수집 전")}${!personAll && pAll.length > 25 ? `<button class="more-btn" id="pmore">${pAll.length - 25 > 55 ? 55 : pAll.length - 25}개 더 보기</button>` : ""}</section>
  <section class="card"><h2>시장 뉴스</h2>${market || empty("수집 전")}<h2>주요 일정</h2>${ev || empty("등록된 주요 일정이 없습니다.")}</section></div>`;
  $app.querySelectorAll("[data-p]").forEach((b) => b.addEventListener("click", () => { person = b.dataset.p; personAll = false; newsPage(); }));
  $app.querySelectorAll("[data-nwr]").forEach((b) => b.addEventListener("click", () => { const y = scrollY; nwRegion = b.dataset.nwr; newsPage(); scrollTo(0, y); }));
  const pm = document.getElementById("pmore"); if (pm) pm.addEventListener("click", () => { const y = window.scrollY; personAll = true; newsPage(); window.scrollTo(0, y); });
}

// ───────── 목록 · 설정 ─────────
function universePage() {
  const u = D.universe || {}, br = u.by_region || {}, E = D.etfs || [];
  const tl = (t, v, sub, cls) => `<div class="uv-t ${cls || ""}"><span class="uv-k">${t}</span><b>${v}</b>${sub ? `<span class="uv-s">${sub}</span>` : ""}</div>`;
  // 테마별 추적 ETF (테마 순위 순, 지수형은 맨 앞)
  const order = (D.themes || []).slice().sort((a, b) => (a.broad ? -1 : 0) - (b.broad ? -1 : 0) || (a.rank ?? 99) - (b.rank ?? 99));
  const seen = new Set();
  const groups = order.map((t) => { const es = themeEtfs(t.theme); es.forEach((e) => seen.add(e.code)); return [t, es]; }).filter(([, es]) => es.length);
  const rest = E.filter((e) => !seen.has(e.code));
  const chip = (e) => `<a class="uv-chip" href="#etf/${esc(e.code)}" title="${esc(e.code)}">${esc(e.name)}</a>`;
  const box = ([t, es]) => `<div class="uv-g${themeIsOv(t.theme) ? " ov" : ""}${t.broad ? " ix" : ""}"><div class="uv-gh"><a href="#theme/${encodeURIComponent(t.theme)}"><b>${esc(t.theme)}</b></a><span class="uv-n">${es.length}</span></div><div class="uv-cs">${es.map(chip).join("")}</div></div>`;
  const blk = (title, list) => list.length ? `<div class="uv-blk"><div class="uv-bt">${title}<span class="uv-n">${list.length}개 묶음</span></div><div class="uv-grid${list.length <= 3 ? " few" : ""}">${list.map(box).join("")}</div></div>` : "";
  const grid = blk("지수형", groups.filter(([t]) => t.broad)) + blk("국내 테마", groups.filter(([t]) => !t.broad && !themeIsOv(t.theme))) + blk("해외 테마", groups.filter(([t]) => !t.broad && themeIsOv(t.theme)))
    + (rest.length ? `<div class="uv-g"><div class="uv-gh"><b>기타</b><span class="uv-n">${rest.length}</span></div><div class="uv-cs">${rest.map(chip).join("")}</div></div>` : "");
  $app.innerHTML = `${pageHead("목록 · 설정", "추적 ETF와 사이트가 쓰는 기준값")}
  <section class="card"><div class="card-head"><h2>추적 ETF 목록 ${help("menus/universe")}</h2><span class="muted">퇴직연금 계좌에서 매매할 수 있는 ETF 중 추적 대상 · 해외형은 선정한 ${br["해외"] || 0}개만</span></div>
    <div class="uv-ts">${tl("전체", (u.count || E.length) + "개", "", "main")}${Object.entries(br).map(([k, v]) => tl(k === "실물자산" ? "금 (실물자산)" : k, v + "개")).join("")}${tl("목록 기준일", esc((u.asof || "").replace(/-/g, ".")), u.stale ? "갱신 필요" : "")}</div>
    <h3 class="uv-h">테마별로 보기 <span class="muted">ETF를 누르면 상세 · 테마 이름을 누르면 자금흐름</span></h3>
    ${grid}</section>
  ${settingsView(D.settings)}`;  $app.querySelectorAll("[data-st]").forEach((b) => b.addEventListener("click", () => { const el = document.getElementById("st-" + b.dataset.st); if (el) scrollTo({ top: el.getBoundingClientRect().top + scrollY - 76, behavior: "smooth" }); }));
}

function settingsView(st) {
  const s = st.signal, t = st.theme, r = st.regime, w = t.weights, fg = st.fear_greed || {};
  const kv = (a, b) => `<div class="st-i"><div class="st-k">${a}</div><div class="st-v">${b}</div></div>`;
  const etfOf = (c) => (D.etfs || []).find((e) => e.code === c);
  // 테마 직접 지정: 국내 테마 먼저, 테마 이름 · ETF 이름 순
  const ov = Object.entries(st.theme_overrides || {}).map(([c, th]) => [etfOf(c), th]).filter(([x]) => x)
    .sort(([a, ta], [b, tb]) => (themeIsOv(ta[0]) - themeIsOv(tb[0])) || ta[0].localeCompare(tb[0], "ko") || a.name.localeCompare(b.name, "ko"));
  const ig = Object.entries(st.index_groups || {});
  const fgw = Math.round((fg.adr_abs_weight ?? 0.5) * 100);
  return stWrap(`<h3>강세 전환 · 과열 경계 (신호 판정에 쓰는 기준)</h3>
    ${kv("신호 표시 기간 · 판정 순서", `최근 ${s.signal_recent_days}거래일 안에 난 신호를 표시 · 과열 경계 → 강세 전환(신호가 겹칠수록 위) → 과매도 → 과매수 → 관찰 순서로 하나만 정함`)}
    ${kv("강세 ① MACD", `MACD선이 0선 위에서 시그널선 아래로 눌렸다가(최근 ${s.macd_pullback_days}거래일 안, 눌림 동안 MACD 0선 위 유지) 시그널선을 상향 돌파한 날 · MACD ${s.macd_fast}·${s.macd_slow}·${s.macd_signal}`)}
    ${kv(`강세 ② 이격도 (${s.disparity_ma}일)`, `이격도(종가 ÷ ${s.disparity_ma}일선 × 100)가 최근 ${s.disparity_base_days}거래일 동안 (저항값 - ${s.disparity_band || 1}) 아래에 있다가 저항값 이상으로 올라선 날. 돌파 직전 ${s.disparity_approach_days || 3}일은 저항값 바로 아래까지 다가와도 인정`)}
    ${kv("② 저항값 · 지지값 (ETF별)", s.disparity_auto ? `저항값 = 이격도 고점(앞뒤 ${s.disparity_peak_window}일 중 최고)이 ${s.disparity_peak_range.join("~")} 사이에서 폭 ${s.disparity_cluster_width} 안에 ${s.disparity_cluster_min}번 이상 몰린 값의 평균(없으면 기본 ${s.disparity_base} → ${s.disparity_break}) · 지지값 = 같은 방식으로 저점 ${(s.disparity_trough_range || [80, 96]).join("~")} 사이(없으면 ${s.disparity_support_default ?? 88}) · 그날까지 확인된 고점·저점만 사용` : `모든 ETF 공통 ${s.disparity_base} → ${s.disparity_break}`)}
    ${kv(`과열 경계 ③ RSI 과매수 (${s.rsi_period}일)`, `${s.rsi_overbought} 이상 과매수 · 눌림(${s.rsi_reset_high} 이하) 후 다시 ${s.rsi_overbought} 이상인데 RSI 고점은 전고점보다 낮고 주가 고점은 전고점과 같거나 높음(하락 다이버전스). 과거 검증상 하락 예고가 아니라 '과열 구간이니 추격 조심' 표시`)}
    ${kv(`강세 ④ RSI 과매도 (${s.rsi_period}일)`, `${s.rsi_oversold} 이하 과매도 · 반등(${s.rsi_reset_low} 이상) 후 다시 ${s.rsi_oversold} 이하인데 RSI 저점은 전저점보다 높고 주가 저점은 전저점과 같거나 낮음(상승 다이버전스)`)}
    ${kv("③④ 비교 기간", `최근 ${s.rsi_div_lookback}거래일 안에 시작한 이전 과매수·과매도 구간의 고점·저점`)}
    ${kv(`강세 ⑤ 신고가 직전`, `최근 ${s.high_quiet_days}일간 ${s.high_days}일 신고가 없음 · 종가가 ${s.high_days}일 최고 종가 -${s.high_near_pct}% 이내 · ${s.trend_ma}일선 ${s.trend_ma_days}일 이상 연속 상승 (조건이 새로 갖춰진 날)`)}
    ${kv(`강세 ⑥ 첫 ${s.high_days}일 신고가`, `최근 ${s.high_quiet_days}일간 신고가 없다가 오늘 처음 ${s.high_days}일 신고가 · ${s.trend_ma}일선 ${s.trend_ma_days}일 이상 연속 상승`)}
    ${kv("⑤⑥ 신고가 기준", `장중 고가가 아니라 종가 기준 (차트의 '${s.high_days}일 고점' 점선도 최고 종가). 상장 ${s.high_days}거래일 미만 ETF는 ⑤⑥ 신호가 나오지 않음`)}
    ${st.backtest ? kv("과거 검증 표본", `신호 난 날(같은 날 여러 ETF는 하루) ${st.backtest.min_signal_days}일 미만 또는 20일 뒤 결과 ${st.backtest.min_samples}회 미만이면 「표본 적음 · 참고 수준」 · 상승장/하락장(KODEX 200 120일선 위/아래) 한쪽 ${st.backtest.min_regime}회 미만이면 「적음」`) : ""}
    <h3>차트 · 참고 표시 (신호 판정에 쓰지 않음)</h3>
    ${kv("추세 판정", `장기 하락 추세선(검은 선) = 최근 1년 최고 종가와 그 뒤 반등 고점(10% 이상 하락 뒤, 앞뒤 5일 최고 종가)을 잇고 그 사이 모든 가격이 선 아래에 오는 가장 완만한 선(종가 · 로그 직선) · 단기 하락 추세선(파란 선) = 장기 선의 마지막 고점(쌍봉이면 뒤 고점)에서 같은 기준(앞뒤 3일 고점), 장기 선보다 위면 그리지 않음 · 판정: 상승추세(1년 최고점 뒤 장기 하락 추세선 없음) → 장기추세전환(종가가 마지막 장기 선을 돌파한 뒤 그 위) → 단기추세전환(마지막 단기 선을 돌파한 뒤 그 위) → 하락추세(그 밖) · 장단기 모두 돌파면 장기추세전환`)}
    ${kv("국면 (250일 고점 기준)", `신고가권: 최근 ${s.phase_high_days}거래일 안에 250일 신고가 · 하락: 고점과의 괴리가 ${s.phase_gap_days}거래일 전보다 ${s.phase_gap_chg}%p 넘게 커짐 · 수렴: 최고·최저 차이 ${s.base_band_pct}% 안에서 ${s.base_min_days}거래일 이상 횡보 · 반등: 괴리가 ${s.phase_gap_chg}%p 넘게 줄었지만 횡보가 짧음 · 횡보: 그 밖`)}
    ${kv("ETF 신고가 흐름", `전체 ETF 중 250일 고점 -${s.near_high_pct}% 이내 비율 (시장분석)`)}
    ${kv("차트 · 다이버전스 추세선", `③④ 판정과 따로 더 긴 구간을 보는 표시용 선: 과매수(RSI ${s.rsi_overbought} 이상 · 이격도 저항값 이상) 또는 과매도(RSI ${s.rsi_oversold} 이하 · 이격도 ${s.div_disp_low} 이하) 고점·저점 뒤 ${s.div_lookback}거래일 안에 주가는 같거나(${s.div_price_tol_pct}% 이내) 더 높은데(낮은데) RSI는 ${s.div_rsi_margin} 이상, 이격도는 ${s.div_disp_margin} 이상 어긋나면 그림 · MACD는 0선에서 종가의 ${s.div_macd_min_pct ?? 1}% 이상 떨어진 고점(저점)에서 시작해 그 크기의 ${s.div_macd_margin_pct ?? 15}% 이상 어긋나면 그림 · RSI·이격도·MACD 칸에만 표시(가격 차트에는 그리지 않음)`)}
    ${kv("차트 · 돌파 실패 구간", `첫 신고가 뒤 ${s.high_trap_days}일 안에 종가가 돌파 전 고점 -${s.high_near_pct}% 아래로 밀린 구간`)}
    ${kv("차트 · 이동평균선", `${(s.chart_ma || []).join(" · ")}일선 (이격도 계산은 ${s.disparity_ma}일선 기준)`)}
    ${kv("이평배열", `정배열 = ${s.ma_periods.slice().sort((a, b) => a - b).join("일선 > ")}일선. 아니면 혼조`)}
    ${kv("거래대금 증가", `최근 ${s.value_short || 5}일 평균 > 최근 ${(s.value_compare || [10, 20]).join("일 또는 ")}일 평균`)}
    <h3>테마 자금유입</h3>
    ${kv("점수 비중", `거래대금 지속 ${w.value_trend} · 외국인·기관 ${w.flow} · 초과수익 ${w.excess_return} · 확산 ${w.breadth} · 점수(0~100) = 기준별 실제 값을 테마끼리 백분위로 비교해 비중대로 합침 (자료가 없는 기준은 빼고 다시 나눔)`)}
    ${kv("거래대금 지속", `거래대금 20일 평균 ÷ 60일 평균 ${t.value_ratio_min}배 이상 + 주간 거래대금이 직전 12주 평균을 넘은 주가 ${t.value_weeks_min}주 이상 연속`)}
    ${kv("외국인·기관", `구성종목 외국인+기관 순매수 ${t.flow_days}일 누적과 최근 5일 누적이 모두 플러스 · 해외 테마·금은 설정·환매(상장좌수 증감 × NAV)로 같은 기준`)}
    ${kv("초과수익", `테마 ETF 평균 ${t.excess_days}일 수익률 > 기준 ETF 수익률 (국내 테마 KODEX 200 · 해외 테마·금 TIGER 미국S&P500)`)}
    ${kv("확산", `구성종목 중 ${t.breadth_ma}일선 위 종목 ${t.breadth_min_pct}% 이상 · ETF로 보는 테마(해외·금)는 ETF가 ${t.breadth_ma}일선 위`)}
    ${kv("유입 초기", `4개 기준 중 ${Math.round(t.pass_ratio * 4)}개 이상 통과`)}
    ${kv("유입 확인", `통과 상태가 ${t.confirm_days}거래일 이상 연속`)}
    ${kv("이탈", "오늘은 통과 못 했지만 최근 20거래일 안에 통과한 적 있음")}
    ${kv("이벤트성", `최근 3일 안에 하루 거래대금이 20일 평균의 ${t.event_spike_x}배 이상인데 거래대금 지속 기준은 통과 못 함`)}
    ${kv("관찰", "위 어디에도 해당하지 않음")}
    ${kv("유입 늘어나는 구간", "순매수(해외 테마·금은 설정·환매) 누계가 20일 평균 위 + 최근 5일 합계 플러스, 이 상태가 3일 이어진 날(3일째)부터 차트에 표시 · 개별 ETF는 구성종목 순매수에 ETF 안 비중을 곱해 더한 값 (국내 주식 비중 20% 미만 ETF는 계산 안 함)")}
    ${ig.length ? kv("지수형 묶음", `${ig.map(([g, cs]) => `${esc(g)} = ${cs.map((c) => esc((etfOf(c) || {}).name || c)).join(" · ")}`).join(" / ")} · 점수는 일반 테마 사이에 넣어 본 백분위 · 테마 순위와 ETF 판정에는 안 씀`) : ""}
    ${ov.length ? kv("테마 직접 지정", `${ov.length}개 ETF는 이름 키워드 대신 구성종목 성격으로 테마를 직접 정함<div class="st-ov">${ov.map(([x, th]) => `<span class="st-oc"><a href="#etf/${esc(x.code)}">${esc(x.name)}</a><i>→</i><b>${esc(th.join("·"))}</b></span>`).join("")}</div>`) : ""}
    ${t.holdings_fix ? kv("테마 구성종목 보정", `ETF 테마는 이름으로 먼저 정하고, 이름으로 붙은 테마의 대표 종목 비중 합이 ${t.holdings_fix.min_exposure}% 미만이면 그 테마에서 뺌 · 대표 종목 = 그 테마 ETF들 평균 비중 ${t.holdings_fix.member_min_weight}% 이상이면서 전체 ETF 평균의 ${t.holdings_fix.member_lift}배 이상`) : ""}
    <h3>뉴스 관심도 (참고)</h3>
    ${kv("계산", "테마 뉴스 기사 수(제목 중복 제거): 최근 3일 하루 평균 ÷ 그 전 최대 60일 하루 평균 · 오늘은 수집 중이라 제외")}
    ${kv("표시", "2배 이상 크게 늘어남 · 1.3배 이상 늘어남 · 0.7배 이하 줄어듦 · 비교 기간 5일 미만이면 기준 쌓는 중")}
    ${kv("주의", "자기 평소와만 비교 (테마끼리 비교 안 함) · 기사 내용은 해석하지 않음 · 자금유입 판정과 별개인 보도량 참고값")}
    <h3>시장 국면 (공격 · 중립 · 방어)</h3>
    ${kv("환율", `원/달러가 20일 동안 ${r.usdkrw_20d_change_pct}% 넘게 오르면 -1, ${r.usdkrw_20d_change_pct}% 넘게 내리면 +1, 그 사이면 0`)}
    ${kv("미국 금리", `미국 10년 금리가 20일 동안 ${r.us10y_20d_change_bp}bp 넘게 오르면 -1, ${r.us10y_20d_change_bp}bp 넘게 내리면 +1, 그 사이면 0`)}
    ${kv("VIX", `${r.vix_high} 이상이면 -1, ${r.vix_low} 이하면 +1, 그 사이면 0`)}
    ${kv("미국 증시 · 국내 증시", "S&P500 · KODEX 200이 각각 60일선 위면 +1, 아래면 -1")}
    ${kv("외국인 수급", "코스피·코스닥 외국인 20일 순매수가 플러스면 +1, 마이너스면 -1")}
    ${kv("판정", `6개 점수 합계가 ${r.attack_score} 이상이면 공격, ${r.defend_score} 이하면 방어, 그 사이면 중립`)}
    <h3>국내 공포·탐욕 지수 (자체 산출)</h3>
    ${kv("항목", "모멘텀(코스피÷125일선) · 시장 폭(ADR) · 외국인·기관 20일 순매수(추적 ETF 구성종목) · VKOSPI(높을수록 공포, 못 받으면 코스피 20일 실현 변동성) · 가격 강도(52주 종가 신고가 ÷ 신고가+신저가 종목, 10일 합계 · 거래정지 제외 · 분할·병합 보정) · 투자 심리도(10일 중 오른 날) · 원/달러 20일 변화(오를수록 공포)")}
    ${kv("점수", `항목별로 최근 ${fg.window || 750}거래일 값 중 백분위(0~100) → 평균 · 시장 폭(ADR)은 절대 기준(75→25 · 100→50 · 120→75)과 백분위를 ${fgw}:${100 - fgw}로 섞음 · 비교 값 ${fg.min_samples || 120}개 이상부터 계산`)}
    ${kv("구간", "25 이하 극단적 공포 · 45 이하 공포 · 55 이하 중립 · 75 이하 탐욕 · 그 위 극단적 탐욕")}`);
}
// 설정 섹션: <h3> 단위로 카드 + 2열 그리드, 맨 위에 바로가기
function stWrap(html) {
  const parts = html.split(/<h3>(.*?)<\/h3>/).slice(1);
  const secs = [];
  for (let i = 0; i < parts.length; i += 2) secs.push([parts[i], parts[i + 1]]);
  const ICON = ["📈", "📊", "💧", "📰", "🧭", "🌡️"];
  const HELP = ["indicators/summary", "trend", "menus/themes", "menus/news", "quick", "menus/fg"];
  const short = (t) => t.replace(/\s*\(.*?\)\s*/g, "");
  return `<nav class="st-nav">${secs.map(([t], i) => `<a href="javascript:void 0" data-st="${i}">${ICON[i] || "•"} ${esc(short(t))}</a>`).join("")}</nav>`
    + secs.map(([t, body], i) => `<section class="card st-sec" id="st-${i}"><div class="st-hd"><span class="st-ic">${ICON[i] || "•"}</span><div><h2>${short(t)}${HELP[i] ? " " + help(HELP[i]) : ""}</h2>${/\(/.test(t) ? `<span class="muted">${t.match(/\((.*?)\)/)[1]}</span>` : ""}</div></div><div class="st-grid">${body}</div></section>`).join("");
}


// ───────── 테마 상세 ─────────
function themeDetail(name) {
  const t = (D.themes || []).find((x) => x.theme === name);
  const etfs = themeEtfs(name)
    .sort((a, b) => (b.mktcap || 0) - (a.mktcap || 0) || (b.level || 0) - (a.level || 0));  // 시가총액 큰 순
  if (!t && !etfs.length) { $app.innerHTML = `<a href="#themes" class="muted">‹ 테마 자금흐름</a>${empty("해당 테마를 찾을 수 없습니다.")}`; return; }
  const w = D.settings.theme.weights;
  const crit = t ? [
    ["거래대금 지속", t.criteria.value_trend, `${num(t.value_ratio, 2)}배 · ${t.weeks_up}주째`],
    [t.flow_src === "cr" ? "설정·환매" : "외국인·기관", t.criteria.flow, t.criteria.flow === undefined ? "자료 없음" : eok(t.flow_amt)],
    ["4주 초과수익", t.criteria.excess_return, t.excess === null ? "–" : `${t.excess > 0 ? "+" : ""}${num(t.excess, 1)}%p`],
    [t.basis === "ETF" && (t.etf_codes || []).length === 1 ? "20일선" : "종목 확산", t.criteria.breadth, t.basis === "ETF" && (t.etf_codes || []).length === 1 ? (t.breadth >= 50 ? "위" : "아래") : `${num(t.breadth, 0)}%`],
  ] : [];
  const rows = etfs.map((e) => `<tr class="clickable" data-href="#etf/${esc(e.code)}">
    <td class="wrap"><b>${esc(e.name)}</b><div class="muted">${esc(e.code)} · ${e.grade}등급${e.tags ? " · " + esc(e.tags) : ""}</div></td>
    <td>${capFmt(e.mktcap)}</td>
    <td>${num(e.close, 0)}<div>${pct(e.chg_1d, 2)}</div></td>
    <td>${spark(e.spark, 120, 30)}</td>
    <td class="wrap">${verdictBadge(e.verdict)} ${sigBadges(e)}${lastSig(e)}</td>
    <td>${num(e.disparity)}</td><td>${num(e.rsi, 0)}${e.rsi_zone ? ` <span class="badge ${e.rsi_zone === "과매수" ? "b-event" : "b-down"}">${esc(e.rsi_zone)}</span>` : ""}</td>
    <td class="faint">차트 ›</td></tr>`).join("");
  $app.innerHTML = `<a href="#themes" class="muted">‹ 테마 자금흐름</a>
  <div class="page-head"><div><h1>${esc(name)}</h1><div class="muted" style="margin-top:4px">${t ? `${statusBadge(t.status)} 점수 ${t.score} · ${t.streak_days}일 연속 · ${esc(t.basis)} 기준${t.n_stocks ? " " + t.n_stocks + "종목" : ""}` : ""}</div></div></div>
  ${flowSteps(name, "flow")}
  ${themeAiCard(name)}
  ${t ? `<div class="grid small">${crit.map(([k, ok, v]) => tile(`${k} ${ox(ok)}`, v, `비중 ${w[{ "거래대금 지속": "value_trend", "외국인·기관": "flow", "설정·환매": "flow", "4주 초과수익": "excess_return", "종목 확산": "breadth", "20일선": "breadth" }[k]]}%`)).join("")}</div>
  <section class="card"><div class="card-head"><h2>${t.flow_src === "cr" ? "설정·환매 자금 흐름과 테마 주가" : t.flow_cum || !t.vp_hist ? "순매수 자금 흐름과 테마 주가" : "거래대금과 테마 주가"} ${help("flow/chart")} ${t.flow_cum_ma ? (() => { const st = themeFlowState(t); return st.now ? `<span class="badge b-up">유입 늘어나는 중 · ${st.days}일째</span>` : `<span class="badge">유입 둔화 · ${st.days}일째</span>`; })() : ""}</h2>${t.flow_cum || t.vp_hist ? periodBar("t", tfUnit, tfRange) : ""}</div>
    ${t.flow_cum ? `<div class="legend"><span><i style="background:${TF.inBand.replace(".08", ".25")};width:12px;height:10px"></i>유입 늘어나는 구간 (누계 &gt; <span class="tf-ma">${D.settings.theme.flow_ma_days || 20}일</span> 평균 · 5일 순매수 &gt; 0, 3일째부터)</span><span><b style="color:${CH.upT}">▲</b> 유입 전환</span><span><i style="background:${TF.flow}"></i>${t.flow_src === "cr" ? "설정·환매 누계" : "순매수 누계"}</span>${t.flow_cum_ma ? `<span><i style="background:repeating-linear-gradient(90deg,${TF.ma} 0 5px,transparent 5px 8px)"></i>누계 <span class="tf-ma">${D.settings.theme.flow_ma_days || 20}일</span> 이동평균</span>` : ""}${t.price_pct ? `<span><i style="background:${CH.up};width:7px;height:12px"></i><i style="background:${CH.down};width:7px;height:12px"></i>테마 주가 봉</span>` : ""}</div>
    <div id="tflow"></div><span class="muted" id="tflow-sum"></span>${t.flow_src === "cr" ? `<span class="muted" style="display:block;margin-top:8px">주식이 아닌 자산(금 등)을 담은 테마라 구성종목 순매수 대신 <b>ETF 설정·환매</b>로 자금흐름을 봅니다. 상장좌수가 늘면(설정) 새 돈이 들어온 것, 줄면(환매) 빠져나간 것이며, 금액 = 좌수 증감 × 그날 NAV입니다. 유입 판단도 이 값의 ${D.settings.theme.flow_days}일 · 5일 누적이 모두 플러스인지로 봅니다.</span>` : ""}` : t.vp_hist ? `<div class="legend"><span><i style="background:${CH.up};width:7px;height:12px"></i><i style="background:${CH.down};width:7px;height:12px"></i>주가 봉</span><span><i style="background:${TV.bar};width:12px;height:10px"></i>거래대금</span><span><i style="background:${TV.a20}"></i>20<span class="tv-u">일</span> 평균</span><span><i style="background:repeating-linear-gradient(90deg,${TV.a60} 0 5px,transparent 5px 8px)"></i>60<span class="tv-u">일</span> 평균</span></div>
    <div id="tvalue"></div><span class="muted" id="tvalue-sum"></span><span class="muted" style="display:block;margin-top:8px">주식이 아닌 자산을 담은 테마라 외국인·기관 순매수 자료가 없습니다. 대신 <b>거래대금 지속 · 4주 초과수익 · ${t.n_criteria === 3 && t.etf_codes.length === 1 ? "ETF가 20일선 위인지" : "종목 확산"}</b> ${t.n_criteria}가지를 모두 통과해야 '유입'으로 봅니다. 위 차트는 그중 거래대금(20일 평균 ÷ 60일 평균 ${D.settings.theme.value_ratio_min}배 이상 + 주간 거래대금이 ${D.settings.theme.value_weeks_min}주 연속 평소 이상)과 주가 흐름을 보여줍니다.</span>` : empty("이 테마는 순매수 자료가 없습니다.")}
    ${(t.top_stocks || []).length ? `<span class="muted">주요 구성종목: ${t.top_stocks.map((x) => esc(x.name)).join(", ")}</span>` : ""}</section>` : ""}
  ${goldAux(name, etfs)}
  <section class="card" id="tetfs"><div class="card-head"><h2>③ 이 테마 ETF의 기술적 신호 · ${etfs.length}개 ${help("flow/etf")}</h2><span class="muted">행을 누르면 가격 차트</span></div>
    <div class="tbl"><table><thead><tr><th>ETF</th><th>시가총액</th><th>종가 · 1일</th><th>60일</th><th>신호판정</th><th>이격도${D.settings.signal.disparity_ma}</th><th>RSI</th><th></th></tr></thead>
    <tbody>${rows || `<tr><td colspan="8">${empty("추적 대상 ETF가 없습니다.")}</td></tr>`}</tbody></table></div></section>
  ${themeNews(name)}`;
  themeBase = t; themeData = t;
  $app.querySelectorAll("[data-tu],[data-tr]").forEach((b) => b.addEventListener("click", () => {
    if (b.dataset.tu) { tfUnit = b.dataset.tu; $app.querySelectorAll("[data-tu]").forEach((x) => x.classList.toggle("on", x === b)); }
    else { tfRange = +b.dataset.tr; $app.querySelectorAll("[data-tr]").forEach((x) => x.classList.toggle("on", x === b)); }
    drawThemeNow();
  }));
  drawThemeNow();
  if (t && (t.flow_cum || t.vp_hist) && themeHist === null) {
    themeHist = false;   // 받는 중
    fetch(`data/theme_flow.json?v=${encodeURIComponent(D.kr_updated || "")}`).then((r) => (r.ok ? r.json() : {})).catch(() => ({}))
      .then((h) => { themeHist = h || {}; if (document.getElementById("tflow") || document.getElementById("tvalue")) drawThemeNow(); });
  }
}
// 테마 순매수 흐름: 일/주/월 · 기간 선택. 누계는 고른 기간 시작 전 봉 = 0, 테마 주가는 그 봉 종가 = 0%
// 주·월은 하루 순매수를 그 주(월) 합계로, 주가는 시가=첫날·고가=최고·저가=최저·종가=마지막날로 묶는다. 평균은 20봉(20일·20주·20개월)
let tfUnit = "D", tfRange = 12, themeBase = null, themeData = null, themeHist = null;
function themeAgg(h, unit) {
  if (unit === "D") return h;
  const out = { d: [], f: [], p: h.p ? [] : null };
  let cur = null, j = -1;
  h.d.forEach((ds, i) => {
    const k = periodKey(ds, unit), q = h.p ? h.p[i] : null;
    if (k !== cur) { cur = k; j++; out.d.push(ds); out.f.push(h.f[i] || 0); if (q) out.p.push([...q]); return; }
    out.d[j] = ds; out.f[j] += h.f[i] || 0;
    if (q) { const r = out.p[j]; r[1] = Math.max(r[1], q[1]); r[2] = Math.min(r[2], q[2]); r[3] = q[3]; }
  });
  return out;
}
function themeWindow(t, h0, months, unit) {
  const h = themeAgg(h0, unit);
  const n = h.d.length, ma = (D.settings.theme.flow_ma_days || 20);
  const C = []; let acc = 0; h.f.forEach((v) => C.push((acc += v || 0)));
  const M = C.map((_, i) => (i < ma - 1 ? null : C.slice(i - ma + 1, i + 1).reduce((a, b) => a + b, 0) / ma));
  const s = rangeStart(h.d, months), b = s > 0 ? s - 1 : 0, base = s > 0 ? C[s - 1] : 0;
  const idx = []; for (let i = b; i < n; i++) idx.push(i);
  const r0 = (v) => Math.round(v);
  const out = { ...t, flow_ma_days: ma, ma_word: { D: "일", W: "주", M: "개월" }[unit], flow_dates: idx.map((i) => h.d[i]),
    flow_cum: idx.map((i) => (s > 0 && i === b ? 0 : r0(C[i] - base))),
    flow_cum_ma: idx.map((i) => (M[i] === null ? null : r0(M[i] - base))) };
  if (h.p && h.p.length === n) {
    const c0 = h.p[b][3];
    out.price_ohlc = idx.map((i) => h.p[i].map((x) => Math.round((x / c0 - 1) * 10000) / 100));
    out.price_pct = out.price_ohlc.map((r) => r[3]);
  } else out.price_ohlc = out.price_pct = null;
  out.span = { from: h.d[0], short: months && h.d[0] > (() => { const x = new Date(h.d[n - 1] + "T00:00:00Z"); x.setUTCMonth(x.getUTCMonth() - months); return x.toISOString().slice(0, 10); })() };
  return out;
}
function drawThemeNow() {
  const tv = document.getElementById("tvalue"), t = themeBase;
  if (tv && t && t.vp_hist) {      // 순매수 없는 테마(금 등): 거래대금 · 주가 봉
    const full = themeHist && themeHist[t.theme] && themeHist[t.theme].kind === "value" ? themeHist[t.theme] : null;
    const w = themeValueWin(full || t.vp_hist, tfRange, tfUnit);
    document.querySelectorAll(".tv-u").forEach((x) => { x.textContent = w.word; });
    const fw = themeValueWin(full || t.vp_hist, 0, tfUnit), NV = fw.d.length, v0 = Math.max(0, NV - w.d.length);
    zoomable(tv, NV, v0, NV - 1, (a, b) => { const q = sliceAll(fw, NV, a, b), c0 = 1 + q.p[0][3] / 100; q.p = q.p.map((r) => r.map((x) => Math.round(((1 + x / 100) / c0 - 1) * 10000) / 100)); drawThemeValue(tv, q); }, () => drawThemeValue(tv, w));
    const sm = document.getElementById("tvalue-sum");
    if (sm && w.d.length) sm.innerHTML = `${w.d[0]} ~ ${w.d[w.d.length - 1]} · 테마 주가 ${pct(w.p[w.p.length - 1][3], 2)}${full ? "" : " · 최근 자료만 (전체 이력 불러오는 중)"}`;
    return;
  }
  const tf = document.getElementById("tflow");
  if (!tf || !t) return;
  const h = themeHist && themeHist[t.theme];
  themeData = h && h.d.length > 1 ? themeWindow(t, h, tfRange, tfUnit) : t;
  document.querySelectorAll(".tf-ma").forEach((x) => { x.textContent = `${themeData.flow_ma_days || 20}${themeData.ma_word || "일"}`; });
  { const full = h && h.d.length > 1 ? themeWindow(t, h, 0, tfUnit) : themeData, L = (full.flow_cum || []).length, f0 = Math.max(0, L - (themeData.flow_cum || []).length);
    zoomable(tf, L, f0, L - 1, (a, b) => { const q = sliceAll(full, L, a, b), b0 = q.flow_cum[0] || 0;
      q.flow_cum = q.flow_cum.map((v) => (v === null ? null : v - b0)); q.flow_cum_ma = (q.flow_cum_ma || []).map((v) => (v === null ? null : v - b0));
      if (q.price_ohlc) { const c0 = 1 + q.price_ohlc[0][3] / 100; q.price_ohlc = q.price_ohlc.map((r) => r.map((x) => Math.round(((1 + x / 100) / c0 - 1) * 10000) / 100)); q.price_pct = q.price_ohlc.map((r) => r[3]); }
      drawThemeFlow(tf, q); }, () => drawThemeFlow(tf, themeData)); }
  const sum = document.getElementById("tflow-sum"), d = themeData;
  if (sum && d.flow_cum) sum.innerHTML = `${d.flow_dates ? `${d.flow_dates[0]} ~ ${d.flow_dates[d.flow_dates.length - 1]} · ` : ""}누계 ${eok(d.flow_cum[d.flow_cum.length - 1] * 1e8)}${d.price_pct ? ` · 테마 주가 ${pct(d.price_pct[d.price_pct.length - 1], 2)}` : ""}${d.span && d.span.short ? ` · 순매수 자료는 ${d.span.from}부터 있어 그 이후만 보입니다 (매일 과거분을 더 채우는 중)` : !h ? " · 최근 60일" : ""}`;
}

// 테마 상세 하단: 이 테마 뉴스 + 주요 인사 발언·시장 뉴스 중 이 테마 키워드가 제목에 든 것 (해석 없이 제목·출처·링크)
function themeNews(name, lim = 15, noAtt = false) {
  const n = D.news || {};
  const link = (x) => `<a href="${safeUrl(x.link)}" target="_blank" rel="noopener noreferrer">${newsTitle(x)}</a> <span class="muted">${esc(x.source)}</span>`;
  const tm = {}; ((taiOf(name) || {}).titles || []).forEach((y) => { if (y.t) tm[y.title] = y.t; });
  const mark = (x) => (tm[x.title] === 1 ? '<span class="tone up" title="AI 논조: 긍정">▲</span> ' : tm[x.title] === -1 ? '<span class="tone down" title="AI 논조: 부정">▼</span> ' : "");
  const tn = (n.themes || []).filter((x) => x.theme === name).slice(0, lim).map((x) =>
    `<div class="kv"><span class="wrap">${mark(x)}${link(x)}</span><span class="muted" style="white-space:nowrap">${esc(x.time.slice(5))}${x.after && x.after.d1 !== undefined ? `<br>거래대금 1일 ${pct(x.after.d1)}` : ""}</span></div>`).join("");
  const rel = [...(n.people || []).map((x) => ({ ...x, tagLbl: x.person, cls: "" })), ...(n.market || []).map((x) => ({ ...x, tagLbl: x.label || "시장", cls: "" }))]
    .filter((x) => x.themes && x.themes[name]).sort((a, b) => (b.time > a.time ? 1 : -1)).slice(0, lim).map((x) =>
      `<div class="kv"><span class="wrap"><span class="badge ${x.cls}">${esc(x.tagLbl)}</span> ${link(x)} <span class="faint">· '${esc(x.themes[name])}'</span></span><span class="muted" style="white-space:nowrap">${esc(x.time.slice(5))}</span></div>`).join("");
  const kws = ((n.theme_kw || {})[name] || []).slice(0, 12).map(esc).join(", ");
  const a = attOf(name);
  const att = a && !noAtt ? `<div class="kv"><span>뉴스 관심도 ${attBadge(name)} <span class="muted">${a.ratio === null ? `비교 기준 쌓는 중 (${a.base_n}/${a.min_base}일)` : `최근 하루 ${num(a.recent, 1)}건 · 평소 ${num(a.base, 1)}건`} · 보도량 참고값</span></span>${(a.v || []).length >= 2 ? `<span>${attBars(a)}</span>` : ""}</div>` : "";
  if (!tn && !rel) return `<section class="card"><h2>테마 관련 뉴스</h2>${empty("최근 14일 이 테마와 연결된 뉴스·발언이 없습니다.")}</section>`;
  return `<div class="row">${tn ? `<section class="card"><h2>테마 관련 뉴스</h2>${att}<span class="muted">최근 14일 · 최신순. 해석 없이 보도 제목과 출처만 보여줍니다.</span>${tn}</section>` : ""}
  ${rel ? `<section class="card"><h2>주요 인사 발언 · 시장 뉴스</h2><span class="muted">제목에 이 테마 키워드가 든 것만 추렸습니다${kws ? ` (키워드: ${kws})` : ""}.</span>${rel}</section>` : ""}</div>`;
}

// ───────── ETF 상세 (가격 차트) ─────────
let chartUnit = "D", chartRange = 12, chartData = null;
function etfDetail(code) {
  const e = (D.etfs || []).find((x) => x.code === code);
  const from = prevHash.startsWith("#theme/") ? [prevHash, decodeURIComponent(prevHash.slice(7)).replace(/\/etfs$/, "")]
    : ({ "#home": ["#home", "오늘의 ETF"], "#themes": ["#themes", "테마 자금흐름"], "#news": ["#news", "뉴스 · 발언"], "#global": ["#global", "글로벌 · 지표"] }[prevHash] || ["#signals", "기술적 신호"]);
  const back = `<a href="${esc(from[0])}" class="muted">‹ ${esc(from[1])}</a>`;
  const stat = (k, v) => `<div class="stat"><span class="muted">${k}</span><b>${v}</b></div>`;
  const fromTh = prevHash.startsWith("#theme/") ? decodeURIComponent(prevHash.slice(7)).replace(/\/etfs$/, "") : (e && e.themes && e.themes.length ? e.themes[0] : "");
  $app.innerHTML = `<div>${back}</div>${fromTh ? flowSteps(fromTh, "chart", e ? e.name : code) : ""}
  <div class="page-head"><div><span class="muted">${esc(code)}${e ? ` · ${e.grade}등급 · ${esc(e.region)}` : ""}</span><h1>${esc(e ? e.name : code)}${e && e.mktcap ? `<span class="hcap">시가총액 <b>${capFmt(e.mktcap)}</b></span>` : ""}${e ? favBtn(e.code) : ""}</h1>
    <div style="margin-top:6px">${e ? `${verdictBadge(e.verdict)} ${sigBadges(e)} ${(e.themes || []).map((th) => `<span class="badge">${esc(th)}</span>`).join(" ")}${e.theme_override ? ` <span class="badge tfix" title="이름 키워드로는 '${esc(e.theme_override.join(", "))}'로 잡히지만, 구성종목 성격에 맞게 테마를 직접 지정했습니다">${e.region === "해외" ? "테마 직접 지정" : "구성종목 기준 지정"} (이름 기준: ${esc(e.theme_override.join(" · ") || "–")})</span>` : ""}${(e.theme_fix && e.theme_fix.removed.length) ? ` <span class="badge tfix" title="이름에는 있지만 구성종목 중 그 테마 대표 종목 비중이 ${(D.settings.theme.holdings_fix || {}).min_exposure || 10}% 미만이라 이 테마 판정에서 제외">${e.theme_fix.removed.map((t) => `${esc(t)} 제외(구성종목 ${num(e.theme_fix.exp[t] || 0, 0)}%)`).join(" · ")}</span>` : ""}${lastSig(e)}` : ""}</div></div>
    ${e ? `<div style="text-align:right"><div class="big">${num(e.close, 0)}</div><div>${pct(e.chg_1d, 2)} <span class="muted">${esc(e.asof || "")}</span></div></div>` : ""}</div>
  ${e ? `<div class="stats s5 s6">${stat(`이격도${D.settings.signal.disparity_ma}`, num(e.disparity))}${stat("거래대금 증가", e.aux && e.aux.value ? "예" : "아니오")}${stat("저항 이격도", num(e.disp_level) + (e.disp_level_auto ? ` <span class="muted">고점 ${e.disp_level_n}번</span>` : ' <span class="muted">기본값</span>'))}${stat("테마 판정", esc(e.theme_status || "–"))}${stat("RSI", num(e.rsi, 1))}${stat("250일 고점 대비", e.high_gap === null || e.high_gap === undefined ? "–" : num(e.high_gap, 1) + "%")}${stat("MACD 0선", e.macd_above_zero ? "위" : "아래")}${stat("국면 (250일 고점 기준)", `${phaseBadge(e.phase)} <span class="muted">20일 괴리 ${gapChgTxt(e.gap_chg)}</span>`)}${stat("횡보 기간", e.base_days === null || e.base_days === undefined ? "–" : `${e.base_days}거래일 <span class="muted">(±${D.settings.signal.base_band_pct}% 안)</span>`)}${stat(`${D.settings.signal.trend_ma}일선 연속 상승`, (e.trend_days ?? "–") + "일")}${SHOW_TR ? stat("추세 판정", trendCell(e) + (e.trend2 && e.trend2.bd ? `<div class="muted" style="font-size:12px;margin-top:4px">${esc(trBrk(e.trend2))}</div>` : "")) : ""}${stat("이평배열", esc(e.ma_order || "–"))}</div>${holdTile(e)}` : ""}
  <section class="card">
    <div class="card-head"><h2>가격 차트 ${help("trend")} <span id="cflowbadge"></span></h2>${periodBar("c", chartUnit, chartRange)}</div>
    <div class="legend" id="clegend-alt" style="display:none"></div>
    <div class="legend" id="clegend">${(D.settings.signal.chart_ma || [20, 60, 120]).map((m, k) => `<span><i style="background:${CH.ma[k]}"></i>${m}일선</span>`).join("")}<span><i style="background:repeating-linear-gradient(90deg,${CH.high} 0 2px,transparent 2px 4px)"></i>250일 고점</span><span class="lg-tl"><i style="background:${CH.ink};height:2px"></i>장기 하락 추세선</span><span class="lg-ts"><i style="background:#228BE6;height:2px"></i>단기 하락 추세선</span><span class="lg-tp"><i style="background:repeating-linear-gradient(90deg,#ADB5BD 0 4px,transparent 4px 7px);height:2px"></i>지난 추세선</span><button class="lg-more" type="button" onclick="this.parentNode.classList.add('open')">범례 더 보기 ▾</button><span class="lg-x"><i style="background:rgba(240,68,82,.18);width:12px;height:10px"></i>250일 신고가 돌파 구간</span><span class="lg-x"><i style="background:#E5E8EB;width:12px;height:10px"></i>돌파 실패 구간</span><span class="lg-x"><b style="color:${CH.upT}">↑</b> 강세 전환</span><span class="lg-x"><b style="color:${CH.downT}">↓</b> 테마 이탈</span><span class="lg-x"><b style="color:${CH.upT}">▲</b> 유입 전환 <b style="color:${CH.downT}">▼</b> 유입 둔화</span><span class="lg-x"><i style="background:${CH.down}"></i>과매수 하락 다이버전스(RSI·이격도 칸)</span><span class="lg-x"><i style="background:${CH.up}"></i>과매도 상승 다이버전스(RSI·이격도 칸)</span></div>
    <div id="chart"><div class="empty">차트를 불러오는 중…</div></div>
    <details class="more"><summary>범례 · 신호 설명 보기</summary><span class="muted">↑ 강세 전환: ① MACD 눌림 후 돌파 · ② 이격도 확산 · ⑤ 신고가 직전 · ⑥ 첫 250일 신고가 · 테마 자금흐름 기준 통과 시작 &nbsp;|&nbsp; ↓ 테마 이탈: 테마 자금흐름 기준 통과 종료 &nbsp;|&nbsp; ③ 과열 경계는 화살표 대신 아래 다이버전스 추세선으로 표시 &nbsp;|&nbsp; 다이버전스 추세선: 과매수(RSI ${D.settings.signal.rsi_overbought} 이상 · 이격도 저항값 이상) 주가 고점 뒤 ${D.settings.signal.div_lookback}거래일 안에 주가는 같거나 높은데 RSI·이격도 고점은 낮으면 청색, 과매도(RSI ${D.settings.signal.rsi_oversold} 이하 · 이격도 ${D.settings.signal.div_disp_low} 이하) 저점 뒤 주가는 같거나 낮은데 지표 저점은 높으면 적색 (실선 지표, 점선 종가) · MACD는 0선 위 고점에서 하락(청색), 0선 아래 저점에서 상승(적색) 다이버전스를 같은 방식으로 표시 &nbsp;|&nbsp; 자금 유입 늘어나는 구간: 이 ETF 구성종목의 외국인+기관 순매수(ETF 안 비중으로 가중) 누계가 20일 평균 위에 있고 최근 5일 순매수가 플러스인 날이 3일 이어지면 3일째부터 표시하는 구간. 시작한 날 ▲ 유입 전환, 끝난 날 ▼ 유입 둔화로 순매수 칸에 표시 (250일 신고가 구간과 헷갈리지 않게 배경색은 칠하지 않음) &nbsp;|&nbsp; 차트 위에 손가락이나 마우스를 올리면 그날의 값과 신호 이름이 보입니다.</span></details>
  </section>`;
  $app.querySelectorAll("[data-cu],[data-cr]").forEach((b) => b.addEventListener("click", () => {
    if (b.dataset.cu) { chartUnit = b.dataset.cu; $app.querySelectorAll("[data-cu]").forEach((x) => x.classList.toggle("on", x === b)); }
    else { chartRange = +b.dataset.cr; $app.querySelectorAll("[data-cr]").forEach((x) => x.classList.toggle("on", x === b)); }
    drawEtfNow();
  }));
  chartData = null;
  fetch(`data/etf/${encodeURIComponent(code)}.json?v=${encodeURIComponent(D.kr_updated || "")}`)
    .then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); })
    .then((c) => { if (!location.hash.endsWith(code)) return; chartData = withObv(c); drawEtfNow(); })
    .catch(() => { const el = document.getElementById("chart"); if (el) el.innerHTML = empty("차트 자료가 아직 없습니다. 다음 국내 갱신 뒤에 표시됩니다."); });
}
// 구성종목 타일: 비중 상위 종목명(당일 등락률)
function holdTile(e) {
  const h = e.holdings;
  if (!h || !h.items || !h.items.length) return "";
  // 해외 ETF는 당일 등락률 대신 ETF 안 비중(%)
  const items = h.items.map((x) => `<span class="hitem" title="${x.w == null ? "" : "ETF 안 비중 " + num(x.w, 1) + "%"}">${esc(x.name)}${h.ovs ? (x.chg != null ? `<span class="hchg">(${pct(x.chg, 2)})</span>` : x.w != null ? `<span class="hchg">(${num(x.w, 1)}%)</span>` : "") : `<span class="hchg">(${pct(x.chg, 2)})</span>`}</span>`).join("");
  const noW = h.ovs && !h.items.some((x) => x.w != null);
  const usD = h.us_date ? h.us_date.slice(5).replace("-", "/") : "";
  const hasKr = h.items.some((x) => x.kr);
  const head = noW ? `주요 구성종목 ${h.items.length}개 · 보유 주식 수 순 (해외 주식은 비중 자료 비공개)${usD ? ` · 괄호는 전일 미국장(${usD}) 등락률${hasKr ? ", 국내 주식은 당일" : ""}` : hasKr ? " · 괄호는 당일 등락률" : ""}`
    : `구성종목 · 비중 순${h.n > h.items.length ? ` 상위 ${h.items.length} / 전체 ${h.n}종목` : ` ${h.n}종목`} · ${h.ovs ? "괄호는 ETF 안 비중" : "당일 등락률"}`;
  return `<div class="stat hold"><span class="muted">${head}</span><div class="hlist">${items}</div></div>`;
}
// 구성종목 순매수가 없는 ETF(금·해외 등): 가격·거래대금으로 만든 자금흐름 추정(OBV 방식) — 오른 날 +거래대금, 내린 날 −거래대금
function withObv(c) {
  if ((c.flow || []).some((v) => v !== null && v !== undefined) || !(c.close || []).length) return c;
  const cl = c.close, v = c.value || [];
  c.flow = cl.map((x, i) => (i === 0 || x === null || cl[i - 1] === null || v[i] === null || v[i] === undefined ? null : x > cl[i - 1] ? v[i] : x < cl[i - 1] ? -v[i] : 0));
  c.flow_obv = true;
  return c;
}
// 차트 전체보기(12.23 사용자): 목록의 ETF 차트만 팝업으로 한 종목씩 — 이전/다음(← →), 닫기(Esc)
let popCodes = [], popIdx = 0, popTitle = "전체";
function popChart(codes, i) {
  popCodes = codes; popIdx = i;
  let ov = document.getElementById("pc-ov");
  if (!ov) {
    ov = document.createElement("div"); ov.id = "pc-ov"; ov.className = "pc-ov";
    document.body.appendChild(ov);
    ov.addEventListener("click", (ev) => { if (ev.target === ov || ev.target.closest("[data-pc=x]")) popClose(); else if (ev.target.closest("[data-pc=p]")) popGo(-1); else if (ev.target.closest("[data-pc=n]")) popGo(1); else { const u = ev.target.closest("[data-pcu]"); if (u) { chartUnit = u.dataset.pcu; popShow(); } } });
    document.addEventListener("keydown", popKey);
    document.body.style.overflow = "hidden";
  }
  popShow();
}
function popKey(ev) { if (ev.key === "Escape") popClose(); else if (ev.key === "ArrowLeft") popGo(-1); else if (ev.key === "ArrowRight") popGo(1); }
function popClose() { const ov = document.getElementById("pc-ov"); if (ov) ov.remove(); document.removeEventListener("keydown", popKey); document.body.style.overflow = ""; chartData = null; }
function popGo(d) { if (!popCodes.length) return; popIdx = (popIdx + d + popCodes.length) % popCodes.length; popShow(); }
function popShow() {
  const ov = document.getElementById("pc-ov"); if (!ov) return;
  const code = popCodes[popIdx], e = (D.etfs || []).find((x) => x.code === code);
  ov.innerHTML = `<div class="pc-box" role="dialog" aria-label="차트 전체보기">
    <div class="pc-head"><div class="pc-tt"><b>${esc(e ? e.name : code)}</b> <span class="muted">${esc(code)}</span> ${e ? trendCell(e) : ""}${e ? ` <span class="muted">${num(e.close, 0)} ${pct(e.chg_1d, 2)}</span>` : ""}</div>
      <div class="pc-nav"><span class="filters">${["D", "W", "M"].map((u) => `<button class="${u === chartUnit ? "on" : ""}" data-pcu="${u}">${{ D: "일", W: "주", M: "월" }[u]}</button>`).join("")}</span>
      <button data-pc="p" aria-label="이전 종목">‹ 이전</button><span class="pc-cnt" title="고른 조건: ${esc(popTitle)}"><span class="pc-f">${esc(popTitle)}</span> ${popIdx + 1} / ${popCodes.length}</span><button data-pc="n" aria-label="다음 종목">다음 ›</button>
      <a href="#etf/${esc(code)}" data-pc="x" class="pc-link">상세 보기</a><button data-pc="x" class="pc-x" aria-label="닫기">✕</button></div></div>
    <div class="legend pc-leg"><span class="lg-tl"><i style="background:${CH.ink};height:2px"></i>장기 하락 추세선</span><span class="lg-ts"><i style="background:#228BE6;height:2px"></i>단기 하락 추세선</span><span class="lg-tp"><i style="background:repeating-linear-gradient(90deg,#ADB5BD 0 4px,transparent 4px 7px);height:2px"></i>지난 추세선</span><span class="muted">← → 키로 넘기기 · Esc 닫기</span></div>
    <div id="chart" class="chart pc-chart"></div></div>`;
  chartData = null;
  fetch(`data/etf/${encodeURIComponent(code)}.json?v=${encodeURIComponent(D.kr_updated || "")}`)
    .then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); })
    .then((c) => { if (popCodes[popIdx] !== code || !document.getElementById("pc-ov")) return; chartData = withObv(c); drawEtfNow(); })
    .catch(() => { const el = document.getElementById("chart"); if (el) el.innerHTML = empty("차트 자료가 아직 없습니다."); });
}
// 개별 ETF 차트: 일봉은 신호·보조지표 포함 전체 차트, 주봉·월봉은 캔들 · 20/60/120봉 이동평균 · 거래대금만
function drawEtfNow() {
  const el = document.getElementById("chart"), c = chartData;
  if (!el || !c) return;
  const daily = chartUnit === "D";
  const lg = document.getElementById("clegend"), alt = document.getElementById("clegend-alt");
  if (lg) lg.style.display = daily ? "" : "none";
  if (alt) alt.style.display = daily ? "none" : "";
  const T = c.trend_long, hasS = !!(T && (T.shorts || []).length), hasP = !!(T && ((T.prev || []).length || (T.shorts || []).some((t, i, a) => i < a.length - 1 && (a[i + 1].lv || 1) === (t.lv || 1))));
  document.querySelectorAll(".lg-tl").forEach((x) => (x.style.display = T ? "" : "none"));   // 그 종목에 있는 선만 범례에
  document.querySelectorAll(".lg-ts").forEach((x) => (x.style.display = hasS ? "" : "none"));
  document.querySelectorAll(".lg-tp").forEach((x) => (x.style.display = hasP ? "" : "none"));
  if (daily) { const N = c.dates.length, n0 = N - rangeStart(c.dates, chartRange);   // 드래그 확대/축소: 오른쪽 = 확대, 왼쪽 = 전체 기간
    return zoomable(el, N, N - n0, N - 1, (a, b) => drawEtfChart(el, cutEtf(c, b), b - a + 1), () => drawEtfChart(el, c, n0)); }
  const mas = (c.chart_ma || [20, 60, 120]).map((m, k) => [m, CH.ma[k]]);
  const a = { ...aggregate({ title: c.name, d: c.dates, v: c.close, o: c.open, h: c.high, l: c.low, vol: c.value }, chartUnit),
    unit: "원", dec: 0, mas, unitKey: chartUnit, volLabel: "거래대금 (억원)", tlines: c.trend_w || null, tlong: c.trend_long || null, logY: true };
  if (alt) alt.innerHTML = `${mas.map(([m, col]) => `<span><i style="background:${col}"></i>${m}${UNIT_MA[chartUnit]}</span>`).join("")}${c.trend_long ? `<span class="lg-tl"><i style="background:${CH.ink};height:2px"></i>장기 하락 추세선</span><span class="lg-ts"><i style="background:#228BE6;height:2px"></i>단기 하락 추세선</span><span class="lg-tp"><i style="background:repeating-linear-gradient(90deg,#ADB5BD 0 4px,transparent 4px 7px);height:2px"></i>지난 추세선</span>` : ""}<span class="muted">· 추세 판정과 강세 전환·과열 경계 신호, 보조지표는 일봉에서 보입니다</span>`;
  const NA = a.d.length, s0 = rangeStart(a.d, chartRange);
  zoomable(el, NA, s0, NA - 1, (x, y) => drawZoom(el, cutZ(a, y), y - x + 1), () => drawZoom(el, a, NA - s0));
}
window.addEventListener("resize", () => {
  const el = document.getElementById("chart");
  if (el && chartData) drawEtfNow();
  const zc = document.getElementById("zchart");
  if (zc) drawZoomNow();
  if (document.getElementById("hschart")) drawHighs();
  if (document.getElementById("tflow") || document.getElementById("tvalue")) drawThemeNow();
});
document.addEventListener("click", (ev) => {
  const zt = ev.target.closest("[data-zoom]");
  if (zt) return openZoom(zt.dataset.zoom);
  const r = ev.target.closest("[data-href]");
  if (r && !ev.target.closest("a,button")) location.hash = r.dataset.href;
});

const pages = { market: marketPage, home, themes: themesPage, signals: signalsPage, global: globalPage, news: newsPage, universe: universePage, guide: () => guidePage("") };
document.addEventListener("keydown", (ev) => {
  if (ev.key === "Escape") closeZoom();
  else if (ev.key === "Enter" && ev.target.dataset && ev.target.dataset.zoom) openZoom(ev.target.dataset.zoom);
});

let curHash = "", prevHash = "";

// ① ETF 검색: 이름·코드·테마로 찾아 개별 차트로 이동
let qSel = 0;
function qMatches(q) {
  q = q.trim().toLowerCase().replace(/\s+/g, "");
  if (!q) return [];
  const sc = (e) => { const n = e.name.toLowerCase().replace(/\s+/g, ""); return e.code.toLowerCase() === q ? 0 : n.startsWith(q) ? 1 : n.includes(q) ? 2 : e.code.toLowerCase().includes(q) ? 3 : (e.themes || []).some((t) => t.replace(/\s+/g, "").toLowerCase().includes(q)) ? 4 : 9; };
  return (D.etfs || []).map((e) => [sc(e), e]).filter(([s]) => s < 9).sort((a, b) => a[0] - b[0] || (b[1].mktcap || 0) - (a[1].mktcap || 0)).slice(0, 8).map(([, e]) => e);
}
function qRender() {
  const inp = document.getElementById("q"), box = document.getElementById("qres");
  if (!inp || !box) return;
  const q = inp.value.trim(), hits = qMatches(q);
  if (!q) { box.hidden = true; return; }
  qSel = Math.min(qSel, Math.max(0, hits.length - 1));
  const hl = (s) => { const i = s.toLowerCase().indexOf(q.toLowerCase()); return i < 0 ? esc(s) : esc(s.slice(0, i)) + "<mark>" + esc(s.slice(i, i + q.length)) + "</mark>" + esc(s.slice(i + q.length)); };
  box.innerHTML = hits.length ? hits.map((e, i) => `<a class="it${i === qSel ? " on" : ""}" href="#etf/${esc(e.code)}" data-i="${i}"><span class="nm"><b>${favOn(e.code) ? "★ " : ""}${hl(e.name)}</b> <span class="muted">${hl(e.code)} · ${hl((e.themes || []).join(", "))}</span></span><span class="rt">${pct(e.chg_1d, 2)} <span class="muted">· ${esc(e.verdict || "")}</span></span></a>`).join("") + `<div class="hint">↑↓ 선택 · Enter 이동 · Esc 닫기</div>`
    : `<div class="hint">'${esc(q)}'에 맞는 ETF가 없습니다. 이름 일부, 6자리 코드, 테마 이름으로 찾아보세요.</div>`;
  box.hidden = false;
}
function qInit() {
  const inp = document.getElementById("q"), box = document.getElementById("qres");
  if (!inp) return;
  inp.addEventListener("input", () => { qSel = 0; qRender(); });
  inp.addEventListener("focus", qRender);
  inp.addEventListener("keydown", (ev) => {
    const hits = qMatches(inp.value);
    if (ev.key === "ArrowDown") { qSel = Math.min(qSel + 1, hits.length - 1); qRender(); ev.preventDefault(); }
    else if (ev.key === "ArrowUp") { qSel = Math.max(qSel - 1, 0); qRender(); ev.preventDefault(); }
    else if (ev.key === "Enter" && hits[qSel]) { location.hash = "#etf/" + hits[qSel].code; qClose(true); }
    else if (ev.key === "Escape") qClose();
  });
  box.addEventListener("mousedown", (ev) => { const a = ev.target.closest("a.it"); if (a) { ev.preventDefault(); location.hash = a.getAttribute("href"); qClose(true); } });
  document.addEventListener("click", (ev) => { if (!ev.target.closest(".srch")) qClose(); });
}
function qClose(clear) { const inp = document.getElementById("q"), box = document.getElementById("qres"); if (box) box.hidden = true; if (inp && clear) { inp.value = ""; inp.blur(); } }

// ② 관심 ETF: 로그인 없이 이 브라우저(localStorage)에 코드 목록 저장
function favList() { try { return JSON.parse(localStorage.getItem("favEtfs") || "[]"); } catch (e) { return []; } }
function favOn(code) { return favList().includes(code); }
function favToggle(code) {
  const f = favList(), i = f.indexOf(code);
  if (i >= 0) f.splice(i, 1); else f.push(code);
  try { localStorage.setItem("favEtfs", JSON.stringify(f)); } catch (e) { /* 저장 불가 브라우저 */ }
  return i < 0;
}
function favBtn(code) { const on = favOn(code); return `<button type="button" class="star${on ? " on" : ""}" data-fav="${esc(code)}" aria-pressed="${on}">${on ? "★ 관심 ETF" : "☆ 관심 ETF 추가"}</button>`; }
function favCard() {
  const es = favList().map((c) => (D.etfs || []).find((e) => e.code === c)).filter(Boolean);
  if (!es.length) return "";
  const rows = es.map((e) => `<tr class="clickable" data-href="#etf/${esc(e.code)}"><td><b><span class="fstar">★</span> ${esc(e.name)}</b><div class="muted">${esc(e.code)}${e.mktcap ? " · 시가총액 " + capFmt(e.mktcap) : ""}</div></td><td>${num(e.close, 0)} ${pct(e.chg_1d, 2)}</td><td>${spark(e.spark, 90, 26)}</td><td>${verdictBadge(e.verdict)}</td><td>${statusBadge(e.theme_status)}</td><td>${phaseBadge(e.phase)}</td><td>${e.high_gap === null || e.high_gap === undefined ? "–" : num(e.high_gap, 1) + "%"}</td><td>${num(e.rsi, 0)}</td>${SHOW_TR ? `<td>${trendCell(e)}</td>` : ""}<td>${e.ma_order === "정배열" ? '<span class="badge b-ok">정배열</span>' : `<span class="badge">${esc(e.ma_order || "–")}</span>`}</td></tr>`).join("");
  return `<section class="card"><div class="card-head"><h2>★ 관심 ETF <span class="muted" style="font-size:14px;font-weight:500">${es.length}개 · 이 브라우저에 저장</span></h2><span class="muted" style="font-size:13px">개별 차트에서 ☆ 버튼으로 추가·해제</span></div>
    <div class="tbl"><table class="fav-tbl"><thead><tr><th>ETF</th><th>종가 · 1일</th><th>60일</th><th>신호판정</th><th>테마 판정</th><th>국면</th><th>250일 고점 대비</th><th>RSI</th>${SHOW_TR ? "<th>추세 판정</th>" : ""}<th>이평배열</th></tr></thead><tbody>${rows}</tbody></table></div></section>`;
}
document.addEventListener("click", (ev) => {
  const b = ev.target.closest("[data-fav]");
  if (!b) return;
  ev.stopPropagation();
  const on = favToggle(b.dataset.fav);
  b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); b.textContent = on ? "★ 관심 ETF" : "☆ 관심 ETF 추가";
}, true);

// ⑤ 테마 대표 ETF = 그 테마 ETF 중 시가총액 1위
// 테마에 속한 ETF (지수형 묶음은 설정의 ETF 코드로)
function themeEtfs(name) {
  const t = (D.themes || []).find((x) => x.theme === name);
  if (t && t.broad) return (t.etf_codes || []).map((c) => (D.etfs || []).find((e) => e.code === c)).filter(Boolean);
  return (D.etfs || []).filter((e) => (e.themes || []).includes(name));
}
function repEtf(t) { return (t.etf_codes || []).map((c) => (D.etfs || []).find((e) => e.code === c)).filter(Boolean).sort((a, b) => (b.mktcap || 0) - (a.mktcap || 0))[0]; }
const thChg = (p, k) => (p && p.length > k ? ((1 + p[p.length - 1] / 100) / (1 + p[p.length - 1 - k] / 100) - 1) * 100 : null);
// ③ 기간별 테마 순위: 하루·1주·1개월 상위 7개 테마 (테마 ETF 평균 가격)
function themeRank() {
  const th = (D.themes || []).filter((t) => t.region === "국내" && t.price_pct && !BROAD.includes(t.theme));
  const col = (k) => th.map((t) => ({ t, v: thChg(t.price_pct, k) })).filter((x) => x.v !== null).sort((a, b) => b.v - a.v).slice(0, 7);
  const C = [col(1), col(5), col(20)];
  if (!C[0].length) return "";
  const cell = (x) => { if (!x) return "<td></td>"; const r = repEtf(x.t); return `<td class="rkc clickable" data-href="#theme/${encodeURIComponent(x.t.theme)}"><b>${esc(x.t.theme)}</b> ${pct(x.v)}${r ? `<div class="muted">${esc(r.name)}</div>` : ""}</td>`; };
  const rows = [0, 1, 2, 3, 4, 5, 6].map((i) => `<tr><td class="rkn">${i + 1}</td>${C.map((c) => cell(c[i])).join("")}</tr>`).join("");
  return `<div class="tbl"><table class="rk-tbl"><thead><tr><th class="rkn">순위</th><th>하루</th><th>1주 (5일)</th><th>1개월 (20일)</th></tr></thead><tbody>${rows}</tbody></table></div>`;
}
// ④ 오늘의 주도·약세 구성종목: ETF 구성종목(비중 상위 10) 중 2개 이상 ETF에 든 국내 종목의 당일 등락률
// 해외 종목(us)은 전일 미국장 등락률이라 '국내 장마감' 비교에서 뺀다 (티커가 비어 한 종목으로 합쳐지던 문제 · 12.18)
function leaders() {
  const st = {};
  (D.etfs || []).forEach((e) => ((e.holdings || {}).items || []).forEach((h) => {
    if (h.chg === null || h.chg === undefined || h.us) return;
    const k = h.t || h.name, s = st[k] || (st[k] = { name: h.name, chg: h.chg, th: {}, n: 0 });
    s.n++; (e.themes || []).forEach((x) => { if (!BROAD.includes(x) && x !== "기타") s.th[x] = (s.th[x] || 0) + 1; });
  }));
  const arr = Object.values(st).filter((s) => s.n >= 2);
  if (!arr.length) return "";
  const top = (s) => Object.entries(s.th).sort((a, b) => b[1] - a[1] || themeIsOv(a[0]) - themeIsOv(b[0]))[0];   // 같은 수면 국내 테마 먼저
  const li = (a) => `<div class="lw">${a.map((s, i) => { const t = top(s); return `<span class="n">${i + 1}</span><span class="nm"><b>${esc(s.name)}</b><span class="muted">${t ? esc(t[0]) + " · " : ""}ETF ${s.n}개</span></span>${pct(s.chg, 2)}`; }).join("")}</div>`;
  const up = [...arr].sort((a, b) => b.chg - a.chg).slice(0, 10), dn = [...arr].sort((a, b) => a.chg - b.chg).slice(0, 10);
  return `<div class="ld2"><div><h3 class="mk-sub up">많이 오른 구성종목</h3>${li(up)}</div><div><h3 class="mk-sub down">많이 내린 구성종목</h3>${li(dn)}</div></div>`;
}
function route() {
  if (location.hash !== curHash) { prevHash = curHash; curHash = location.hash; }
  closeZoom(); qClose();
  for (const z in ZOOM) delete ZOOM[z];
  const k = decodeURIComponent((location.hash || "#market").slice(1));
  const [page, arg] = [k.split("/")[0], k.slice(k.indexOf("/") + 1)];
  const tab = { theme: "themes", etf: "signals" }[page] || page;
  document.querySelectorAll(".tabs a").forEach((a) => a.classList.toggle("on", a.getAttribute("href") === "#" + tab));
  if (page === "theme") {
    const toEtfs = arg.endsWith("/etfs");
    themeDetail(toEtfs ? arg.slice(0, -5) : arg);
    if (toEtfs) { scrollToId("tetfs"); return; }
  }
  else if (page === "market" && k.includes("/")) { marketPage(); scrollToId(arg); return; }
  else if (page === "signals" && k.includes("/")) { signalsPage(); scrollToId("sig-list"); return; }   // 신고가 흐름 국면 → 신호 판정 표 위치로
  else if (page === "news" && k.includes("/")) newsThemePage(arg);
  else if (page === "etf") etfDetail(arg);
  else if (page === "guide" && k.includes("/")) guidePage(arg);
  else (pages[k] || home)();
  toTop();
}
// 화면을 바꾸면 맨 위부터: 브라우저가 예전 스크롤 위치를 늦게 되살리거나(차트가 늦게 그려질 때) 끌어내리는 것을
// 잠깐(0.8초) 동안 막는다. 그사이 사용자가 직접 스크롤하면 바로 풀어 준다.
if ("scrollRestoration" in history) history.scrollRestoration = "manual";
let topUntil = 0;
// 위쪽 고정 메뉴(.top)에 가리지 않게 그 높이만큼 띄워서 이동. 차트가 늦게 그려져 자리가 밀리면 한 번 더 맞춘다
function scrollToId(id) {
  const go = () => { const el = document.getElementById(id); if (!el) return; const h = (document.querySelector(".top") || {}).offsetHeight || 0; window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY - h - 12); };
  setTimeout(go, 0); setTimeout(go, 350);
}
function toTop() { window.scrollTo(0, 0); topUntil = performance.now() + 800; }
window.addEventListener("scroll", () => { if (performance.now() < topUntil && window.scrollY > 0) window.scrollTo(0, 0); }, { passive: true });
["wheel", "touchstart", "keydown", "mousedown"].forEach((t) => window.addEventListener(t, () => { topUntil = 0; }, { passive: true }));

fetch("data/latest.json", { cache: "no-store" })
  .then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); })
  .then((d) => { D = d; header(); qInit(); route(); window.addEventListener("hashchange", route); })
  .catch(() => { $app.innerHTML = empty("아직 데이터가 없습니다. 첫 자동 갱신이 끝나면 표시됩니다."); document.getElementById("meta").textContent = "데이터 없음"; });

// 열어 둔 화면도 5분마다 새 자료를 확인한다 (뉴스 화면은 바로 다시 그림)
const dataSig = (d) => [d.kr_updated, d.global_updated, ((d.status || {}).news || {}).time].join("|");
function refreshData() {
  if (document.hidden || !D) return;
  fetch("data/latest.json", { cache: "no-store" })
    .then((r) => (r.ok ? r.json() : null))
    .then((d) => {
      if (!d || dataSig(d) === dataSig(D)) return;
      D = d; header();
      if (/^#(news|market)/.test(location.hash || "")) { const y = window.scrollY; route(); window.scrollTo(0, y); }
    })
    .catch(() => {});
}
setInterval(refreshData, 5 * 60 * 1000);
document.addEventListener("visibilitychange", refreshData);
