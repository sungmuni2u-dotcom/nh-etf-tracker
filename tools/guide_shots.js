// 가이드용 화면 캡처: 실제 사이트 화면을 찍고 번호(①②③) 표시를 얹어 site/guide/*.png 로 저장한다.
// 사용: (site 폴더를 웹서버로 띄운 뒤) node tools/guide_shots.js http://localhost:8766
const { chromium } = require("playwright");
const path = require("path");
const BASE = process.argv[2] || "http://localhost:8766";
const OUT = path.join(__dirname, "..", "site", "guide");

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 1180, height: 1000 }, deviceScaleFactor: 1.5 });
  const errs = [];
  p.on("pageerror", (e) => errs.push(e.message));
  const go = async (hash, wait = 1600) => { await p.goto(`${BASE}/#${hash}`); await p.addStyleTag({ content: "header{position:static!important}" }); await p.waitForTimeout(wait); };
  const clear = () => p.evaluate(() => document.querySelectorAll(".gmark").forEach((x) => x.remove()));
  // 요소(css 또는 텍스트)를 찾아 그 위치에 번호 표시
  const mark = async (loc, n, fx = 1, fy = 0, dx = -10, dy = -6) => {
    const bb = await loc.first().boundingBox();
    if (!bb) { console.log("못 찾음", n); return; }
    await p.evaluate(([x, y, n]) => {
      const d = document.createElement("div");
      d.className = "gmark"; d.textContent = n;
      Object.assign(d.style, { position: "absolute", left: x + "px", top: y + "px", width: "24px", height: "24px", borderRadius: "50%",
        background: "#F04452", color: "#fff", font: "800 14px/24px sans-serif", textAlign: "center", zIndex: 9999,
        boxShadow: "0 0 0 2px #fff, 0 2px 6px rgba(0,0,0,.3)", pointerEvents: "none" });
      document.body.appendChild(d);
    }, [bb.x + bb.width * fx + dx + (await p.evaluate(() => scrollX)), bb.y + bb.height * fy + dy + (await p.evaluate(() => scrollY)), n]);
  };
  // HTML 글자(범례·버튼) 앞에 번호를 끼워 넣기: 글자를 가리지 않는다
  const markIn = async (loc, n) => {
    const h = await loc.first().elementHandle();
    if (!h) { console.log("못 찾음", n); return; }
    await h.evaluate((el, n) => {
      const d = document.createElement("span");
      d.className = "gmark"; d.textContent = n;
      Object.assign(d.style, { display: "inline-block", width: "20px", height: "20px", borderRadius: "50%", background: "#F04452", color: "#fff",
        font: "800 12px/20px sans-serif", textAlign: "center", marginRight: "4px", verticalAlign: "middle", flex: "none" });
      el.parentNode.insertBefore(d, el);
    }, n);
  };
  const shot = async (loc, name) => {
    await loc.first().scrollIntoViewIfNeeded();
    await p.waitForTimeout(200);
    await loc.first().screenshot({ path: path.join(OUT, name + ".png") });
    console.log("저장", name);
  };
  // 차트 svg 안 제목 글자 사이를 잘라 찍기 (from 글자 ~ to 글자 바로 위)
  const clipChart = async (svgSel, from, to, name, pad = 18) => {
    const svg = p.locator(svgSel).first();
    const fy = from ? await svg.locator("text", { hasText: from }).first().evaluate((el) => el.getBoundingClientRect().top + scrollY) : await svg.evaluate((el) => el.getBoundingClientRect().top + scrollY);
    await p.evaluate((y) => window.scrollTo(0, y - 180), fy);
    await p.waitForTimeout(200);
    const sb = await svg.boundingBox();
    const y0 = from ? (await svg.locator("text", { hasText: from }).first().boundingBox()).y - pad : sb.y;
    const y1 = to ? (await svg.locator("text", { hasText: to }).first().boundingBox()).y - 8 : sb.y + sb.height;
    await p.screenshot({ path: path.join(OUT, name + ".png"), clip: { x: sb.x - 4, y: y0, width: sb.width + 8, height: y1 - y0 } });
    console.log("저장", name);
  };
  const cardOf = (sel) => p.locator(`section.card:has(${sel})`);
  const hideRows = (sel, keep) => p.evaluate(([sel, keep]) => document.querySelectorAll(sel).forEach((tr, i) => { if (i >= keep) tr.style.display = "none"; }), [sel, keep]);

  // 오늘의 ETF 3칸
  await go("home");
  const cards = p.locator("main .grid").first().locator(":scope > section.card");
  await shot(p.locator("main .grid").first(), "home_top"); await clear();
  // 시장 지표 카드
  const mk = p.locator("section.grid.small").first();
  await mark(mk.locator(".tile", { hasText: "외국인 20일" }), 1, 1, 0, -30, 8);
  await mark(mk.locator(".tile", { hasText: "시장 거래대금" }), 2, 1, 0, -30, 8);
  await mark(mk.locator(".tile", { hasText: "ADR" }), 3, 1, 0, -30, 8);
  await shot(mk, "home_market"); await clear();

  // 글로벌
  await go("global");
  const idx = p.locator("main section").nth(0);
  await mark(idx.locator(".tile").first(), 1, 0.5, 0, -12, -12);
  await mark(idx.locator(".tile", { hasText: "VIX" }), 2, 0.5, 0, -12, -12);
  await mark(idx.locator(".tile .zi").first(), 3, 0, 0.5, -30, -12);
  await shot(idx, "global"); await clear();
  const mac = p.locator("main section").nth(1);
  await mark(mac.locator(".tile").nth(0), 1, 0.5, 0, -12, -12);
  await mark(mac.locator(".tile").nth(1), 2, 0.5, 0, -12, -12);
  await mark(mac.locator(".tile").nth(2), 3, 0.5, 0, -12, -12);
  await shot(mac, "macro"); await clear();
  await shot(cardOf("h2:has-text('미국 테마 강도')"), "us");
  // 확대 차트
  await p.locator(".tile.zoomable").first().click(); await p.waitForTimeout(1500);
  const zsvg = await p.locator("#zchart svg").boundingBox();
  await p.mouse.move(zsvg.x + zsvg.width * 0.62, zsvg.y + zsvg.height * 0.45); await p.waitForTimeout(250);
  await markIn(p.locator('[data-zu="D"]'), 1);
  await markIn(p.locator('[data-zr="1"]'), 2);
  await mark(p.locator("#zchart .tip"), 3, 1, 0, -6, -8);
  await markIn(p.locator("#zlegend span").first(), 4);
  await shot(p.locator(".zoom-card"), "zoom"); await clear();
  await p.keyboard.press("Escape");

  // 뉴스
  await go("news");
  { const nb = await p.locator("main section.card").first().evaluate((el) => { const r = el.getBoundingClientRect(); return { x: r.x + scrollX, y: r.y + scrollY, w: r.width, h: r.height }; });
    await p.screenshot({ path: path.join(OUT, "news.png"), fullPage: true, clip: { x: nb.x, y: nb.y, width: nb.w, height: Math.min(nb.h, 760) } }); console.log("저장 news"); }

  // 테마 자금흐름 표
  await go("themes");
  const tt = p.locator("main section.card").first();
  await hideRows("main section.card:first-of-type tbody tr", 6);
  const th = (t) => tt.locator("th", { hasText: t });
  [["점수", 1], ["거래대금 지속", 2], ["외국인·기관", 3], ["4주 초과수익", 4], ["확산", 5], ["판정", 6], ["순매수 누계", 7]]
    .reduce((a, [t, n]) => a.then(() => mark(th(t), n, 0, 0, -6, -14)), Promise.resolve());
  await p.waitForTimeout(300);
  await shot(tt, "themes"); await clear();

  // 기술적 신호 + 과거 검증
  await go("signals");
  const st = p.locator("main section.card").first();
  await hideRows("main section.card:first-of-type tbody tr", 5);
  await markIn(st.locator(".filters button").first(), 1);
  await mark(st.locator("th", { hasText: "판정" }), 2, 0, 0, -6, -14);
  await mark(st.locator("th", { hasText: "이격도" }), 3, 0, 0, -6, -14);
  await mark(st.locator("th", { hasText: "250일" }), 4, 0, 0, -6, -14);
  await mark(st.locator("th", { hasText: "RSI" }), 5, 0, 0, -6, -14);
  await shot(st, "signals"); await clear();
  const bt = cardOf("h2:has-text('신호별 과거 검증')");
  await mark(bt.locator("tbody tr").first().locator("td b").first(), 1, 1, 0.5, 6, -12);
  await mark(bt.locator("th", { hasText: "횟수" }), 2, 0, 0, -6, -14);
  await mark(bt.locator("th", { hasText: "20일 뒤" }), 3, 0, 0, -6, -14);
  await mark(bt.locator("tbody tr").nth(1).locator("td").nth(4), 4, 1, 0.75, -34, -12);
  await shot(bt, "backtest"); await clear();

  // 테마 상세: 순매수 흐름
  await go("theme/" + encodeURIComponent("2차전지·전기차"), 2200);
  const tf = cardOf("#tflow");
  await tf.locator('[data-tr="3"]').click(); await p.waitForTimeout(400);
  await markIn(tf.locator(".card-head h2 .badge"), 1);
  await markIn(tf.locator(".filters.pbar button").first(), 2);
  await mark(tf.locator("#tflow svg text", { hasText: "테마 주가" }), 3, 1, 0.5, 6, -12);
  await mark(tf.locator("#tflow svg text", { hasText: "순매수 누계" }), 4, 1, 0.5, 6, -12);
  await markIn(tf.locator(".legend > span", { hasText: "이동평균" }), 5);
  await markIn(tf.locator(".legend > span", { hasText: "유입 늘어나는 구간" }), 6);
  await mark(tf.locator("#tflow svg text", { hasText: "유입 전환" }).last(), 7, 1, 0.5, 4, -12);
  await shot(tf, "theme_flow"); await clear();
  await tf.locator('[data-tr="1"]').click(); await p.waitForTimeout(400);
  await shot(tf, "case_2nd");

  // 개별 ETF
  await go("etf/305540", 2200);
  const lg = p.locator("#clegend");
  await markIn(lg.locator(":scope > span", { hasText: "20일선" }), 1);
  await markIn(lg.locator(":scope > span", { hasText: "250일 고점" }), 2);
  await markIn(lg.locator(":scope > span", { hasText: "신고가 돌파" }), 3);
  await markIn(lg.locator(":scope > span", { hasText: "돌파 실패" }), 4);
  await markIn(lg.locator(":scope > span", { hasText: "강세 전환" }).first(), 5);
  const head = await p.locator("section.card:has(#chart) .card-head").boundingBox();
  const svg = p.locator("#chart svg");
  const vy = (await svg.locator("text", { hasText: "거래대금 (억원)" }).first().boundingBox()).y;
  await p.screenshot({ path: path.join(OUT, "etf_price.png"), clip: { x: head.x - 16, y: head.y - 8, width: head.width + 32, height: vy - head.y } });
  console.log("저장 etf_price"); await clear();
  await clipChart("#chart svg", "구성종목 순매수", "250일 고점 대비", "etf_flow");
  await clipChart("#chart svg", "250일 고점 대비", "이격도", "etf_gap");
  await go("etf/102970", 2200);
  await clipChart("#chart svg", null, "거래대금 (억원)", "case_trap", 0);
  await go("etf/091160", 2200);
  await clipChart("#chart svg", "이격도", "RSI", "etf_disp");
  await clipChart("#chart svg", "RSI", null, "etf_rsi");

  console.log("errors", errs);
  await b.close();
})();
