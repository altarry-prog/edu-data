"use strict";
(() => {
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const url = u => /^https?:\/\//.test(u || "") ? esc(u) : "";
const fmt = n => n === "" || n == null ? "" : Number(n).toLocaleString("ko-KR");
const sum = o => Object.values(o).reduce((a, b) => a + b, 0);
const LEVELS = ["초등학교", "중학교", "고등학교"], OWNERS = ["공립", "사립", "국립"];
const HOME = ["경기도", "부천시"], ALL = "";
const cache = {};
function get(path) {
  return cache[path] ??= fetch("data/" + path).then(r => { if (!r.ok) throw new Error(r.status); return r.json(); })
    .catch(e => { delete cache[path]; throw e; });
}
const month = d => { const [y, m] = d.split("-"); return `${y}년 ${+m}월`; };

/* 화면 바꾸기: #area/경기도/부천시, #find, #status */
let seen = "";
function route() {
  const [v, ...rest] = location.hash.slice(1).split("/").map(x => { try { return decodeURIComponent(x); } catch { return ""; } });
  if (v === "main") return;
  const view = ["area", "find", "status"].includes(v) ? v : "area";
  for (const s of ["area", "find", "status"]) $("v-" + s).hidden = s !== view;
  if (view !== seen) { if (seen) scrollTo(0, 0); seen = view; }
  document.querySelectorAll("nav a").forEach(a => a.dataset.v === view ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"));
  ({area: () => area(rest), find, status})[view]();
}

/* 우리 지역 */
let R;
async function area([sido, sgg]) {
  try { R = await get("regions.json"); }
  catch { $("sentence").textContent = "자료를 읽지 못했습니다. 새로 고침을 눌러 주세요."; return; }
  $("made").textContent = `지역 자료를 만든 날 ${R["만든 날"]}`;
  if (!R["합"][sido] || (sgg && !R["시군구"].some(x => x["시도"] === sido && x["시군구"] === sgg))) [sido, sgg] = HOME;
  sgg = sgg || ALL;
  if (!$("sido").options.length) $("sido").innerHTML = Object.keys(R["합"]).filter(s => s !== "전국").map(s => `<option>${esc(s)}</option>`).join("");
  $("sido").value = sido;
  const inside = R["시군구"].filter(x => x["시도"] === sido);
  $("sgg").innerHTML = `<option value="">전체</option>` + (inside.length > 1 ? inside.map(x => `<option>${esc(x["시군구"])}</option>`).join("") : "");
  $("sgg").value = inside.length > 1 ? sgg : ALL;
  const one = sgg ? inside.find(x => x["시군구"] === sgg) : R["합"][sido];
  draw(one, sido, sgg && inside.length > 1 ? sgg : "");
}
const go = (a, b) => { location.hash = `area/${encodeURIComponent(a)}${b ? "/" + encodeURIComponent(b) : ""}`; };
$("sido").addEventListener("change", e => go(e.target.value, ""));
$("sgg").addEventListener("change", e => go($("sido").value, e.target.value));

const nSchool = (r, l) => sum(r["학교"][l]);
const allSchool = r => LEVELS.reduce((a, l) => a + nSchool(r, l), 0);
const lastPop = r => r["인구"][R["인구 시점"].at(-1)];

function draw(r, sido, sgg) {
  const name = sgg || sido, days = R["기준일"];
  document.title = `${name} 교육 데이터`;
  $("areaBody").hidden = false;
  $("sentence").innerHTML = LEVELS.map(l => `${l} <b>${fmt(nSchool(r, l))}곳</b>`).join(", ") + "이 있습니다.";
  $("boardNote").textContent = `${days["학교"]} 기준 운영 중인 학교${r["분교"] ? `, 분교 ${fmt(r["분교"])}곳 포함` : ""}. 지역을 누르면 바꿀 수 있습니다.`;
  kids(r, name); compare(r, sido, sgg, name); bars(r); library(r, name); lifelong(r); closed(r, sido, sgg); list(sido, sgg); sources();
}

function kids(r, name) {
  const days = R["인구 시점"].filter(d => r["인구"][d]), a = r["인구"][days[0]], b = r["인구"][days.at(-1)];
  const series = [["0~9세", 1, "--s1"], ["10~19세", 2, "--s2"]];
  if (days.length < 2) {
    $("kidsLead").textContent = `${month(days[0])} 주민등록 인구로 0~9세 ${fmt(b[1])}명, 10~19세 ${fmt(b[2])}명입니다. 행정구역이 새로 생겨 앞선 해의 숫자가 없습니다.`;
    $("kids").innerHTML = ""; return;
  }
  const word = i => { const p = (b[i] - a[i]) / a[i] * 100; return Math.abs(p) < .05 ? "거의 그대로입니다" : `${Math.abs(p).toFixed(1)}% ${p < 0 ? "줄었습니다" : "늘었습니다"}`; };
  $("kidsLead").textContent = `${name}의 0~9세는 ${month(days[0])}에서 ${month(days.at(-1))} 사이 ${word(1)}. 10~19세는 ${word(2)}.`;
  $("kids").innerHTML = `<p class="key">${series.map(([n, , c]) => `<span><i style="background:var(${c})"></i>${n}</span>`).join("")}</p><div class="plot"></div>
    <details><summary>숫자 표로 보기</summary><table><thead><tr><th scope="col">시점</th><th scope="col" class="n">0~9세</th><th scope="col" class="n">10~19세</th><th scope="col" class="n">전체 인구</th></tr></thead><tbody>${
    days.map(d => `<tr><th scope="row">${month(d)}</th><td class="n">${fmt(r["인구"][d][1])}</td><td class="n">${fmt(r["인구"][d][2])}</td><td class="n">${fmt(r["인구"][d][0])}</td></tr>`).join("")}</tbody></table></details>`;
  const box = $("kids").querySelector(".plot"), W = Math.max(300, box.clientWidth), H = 240, L = 8, Rr = 8, T = 26, B = 28;
  const t = d => { const [y, m] = d.split("-").map(Number); return y * 12 + m; }, t0 = t(days[0]), t1 = t(days.at(-1));
  const top = Math.max(...days.flatMap(d => r["인구"][d].slice(1))) * 1.08;
  const x = d => L + 26 + (t(d) - t0) / (t1 - t0) * (W - L - Rr - 52), y = v => T + (1 - v / top) * (H - T - B);
  const mid = d => { const [p, q] = r["인구"][d].slice(1); return p > q; };
  let g = `<line x1="${L}" x2="${W - Rr}" y1="${y(0)}" y2="${y(0)}" stroke="var(--line)"/>`;
  g += `<line id="cross" y1="${T}" y2="${y(0)}" stroke="var(--tick)" visibility="hidden"/>`;
  days.forEach((d, i) => { if (W > 520 || i !== days.length - 2) g += `<text x="${x(d)}" y="${H - 8}" text-anchor="middle">${d.replace("-", ".")}</text>`; });
  for (const [, i, c] of series) {
    g += `<polyline fill="none" stroke="var(${c})" stroke-width="2" stroke-linejoin="round" points="${days.map(d => `${x(d)},${y(r["인구"][d][i])}`).join(" ")}"/>`;
    for (const d of days) {
      const v = r["인구"][d][i], up = (i === 1) === mid(d);
      g += `<circle cx="${x(d)}" cy="${y(v)}" r="4.5" fill="var(${c})" stroke="var(--sheet)" stroke-width="2"/>`;
      if (d === days[0] || d === days.at(-1)) g += `<text class="v" x="${x(d)}" y="${y(v) + (up ? -11 : 21)}" text-anchor="middle">${fmt(v)}</text>`;
    }
  }
  box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" height="${H}" role="img" aria-label="${esc(name)} 0~9세와 10~19세 인구 변화. 숫자는 아래 표에 있습니다.">${g}</svg><div class="tip" hidden></div>`;
  const tip = box.querySelector(".tip"), cross = box.querySelector("#cross");
  box.onpointermove = e => {
    const px = (e.clientX - box.getBoundingClientRect().left) / box.clientWidth * W, d = days.reduce((p, q) => Math.abs(x(q) - px) < Math.abs(x(p) - px) ? q : p);
    tip.innerHTML = `${month(d)}<br>0~9세 ${fmt(r["인구"][d][1])}명<br>10~19세 ${fmt(r["인구"][d][2])}명`;
    tip.hidden = false; tip.style.left = Math.min(Math.max(x(d), 74), W - 74) / W * 100 + "%"; tip.style.top = y(0) - 78 + "px";
    cross.setAttribute("x1", x(d)); cross.setAttribute("x2", x(d)); cross.setAttribute("visibility", "visible");
  };
  box.onpointerleave = () => { tip.hidden = true; cross.setAttribute("visibility", "hidden"); };
}

const METRICS = [
  ["전체 인구 가운데 0~19세", "%", r => { const p = lastPop(r); return (p[1] + p[2]) / p[0] * 100; }],
  ["0~19세 1,000명당 초중고", "곳", r => { const p = lastPop(r); return allSchool(r) / (p[1] + p[2]) * 1000; }],
  ["공립학교 가운데 사서교사 자격 교원이 있는 학교", "%", r => r["사서"]["공립"] ? r["사서"]["자격"] / r["사서"]["공립"] * 100 : NaN],
  ["인구 10만 명당 평생교육시설", "곳", r => sum(r["평생시설"]) / lastPop(r)[0] * 1e5]];
function compare(r, sido, sgg, name) {
  $("compare").innerHTML = METRICS.map(([label, unit, f]) => {
    const vals = R["시군구"].map(f).filter(Number.isFinite), me = f(r), si = f(R["합"][sido]), all = f(R["합"]["전국"]);
    const sorted = [...vals].sort((a, b) => a - b), cap = Math.max(sorted[Math.floor(sorted.length * .97)], me, si, all) * 1.03;
    const x = v => 6 + Math.min(v, cap) / cap * 588, s = v => v.toFixed(1) + unit, over = vals.filter(v => v > cap).length;
    return `<div class="cmp"><div><h3>${label}</h3><p class="big">${Number.isFinite(me) ? s(me) : "자료 없음"}</p></div>
      <div><svg viewBox="0 0 600 44" height="44" preserveAspectRatio="none" role="img" aria-label="${esc(name)} ${s(me)}, ${esc(sido)} ${s(si)}, 전국 ${s(all)}">
      ${vals.filter(v => v <= cap).map(v => `<line x1="${x(v)}" x2="${x(v)}" y1="16" y2="36" stroke="var(--tick)" stroke-width="1" vector-effect="non-scaling-stroke" opacity=".65"/>`).join("")}
      <line x1="${x(all)}" x2="${x(all)}" y1="10" y2="42" stroke="var(--ink)" stroke-width="2" stroke-dasharray="4 3" vector-effect="non-scaling-stroke"/>
      ${Number.isFinite(me) ? `<line x1="${x(me)}" x2="${x(me)}" y1="4" y2="42" stroke="var(--s2)" stroke-width="5" vector-effect="non-scaling-stroke"/>` : ""}</svg>
      <p class="quiet">${sgg ? `${esc(sido)} ${s(si)}, ` : ""}전국 ${s(all)}${over ? `. 아주 높은 ${over}곳은 그림 밖` : ""}</p></div></div>`;
  }).join("") + `<p class="key"><span><i style="background:var(--s2)"></i>${esc(name)}</span><span>점선은 전국</span></p>
    <p class="quiet">평생교육시설은 원격 시설과 언론기관 부설이 많아, 본사가 있는 곳에 몰려 보일 수 있습니다.</p>`;
}

function stack(parts, max) {
  return `<div class="bar" aria-hidden="true">${parts.filter(p => p[1]).map(([n, v, c]) => `<i style="width:${v / max * 100}%;background:var(${c})" title="${esc(n)} ${fmt(v)}곳"></i>`).join("")}</div>`;
}
function bars(r) {
  const c = {"공립": "--s1", "사립": "--s2", "국립": "--s3"}, max = Math.max(1, ...LEVELS.map(l => nSchool(r, l)));
  const used = OWNERS.filter(o => LEVELS.some(l => r["학교"][l][o]));
  $("schools").innerHTML = `<p class="key">${used.map(o => `<span><i style="background:var(${c[o]})"></i>${o}</span>`).join("")}</p>` +
    LEVELS.map(l => `<div class="barrow"><p><span>${l} ${fmt(nSchool(r, l))}곳</span><span class="quiet" style="margin:0">${used.filter(o => r["학교"][l][o]).map(o => `${o} ${fmt(r["학교"][l][o])}`).join(", ")}</span></p>${
      stack(OWNERS.map(o => [o, r["학교"][l][o], c[o]]), max)}</div>`).join("") + `<p class="quiet">특수학교와 각종학교는 원자료에 없습니다.</p>`;
}
function library(r) {
  const l = r["사서"], pct = v => l["공립"] ? (v / l["공립"] * 100).toFixed(1) + "%" : "";
  $("library").innerHTML = `<p style="margin:0">공립 초중고 ${fmt(l["공립"])}곳 가운데</p>
    ${[["사서교사 자격이 있는 교원이 있는 학교", l["자격"]], ["사서교사 직위의 교원이 있는 학교", l["직위"]]].map(([n, v]) =>
      `<div class="barrow"><p><span>${n}</span><b>${fmt(v)}곳 (${pct(v)})</b></p><div class="bar" style="background:var(--line);border-radius:0 4px 4px 0" aria-hidden="true"><i style="width:${v / (l["공립"] || 1) * 100}%;background:var(--s1)"></i></div></div>`).join("")}
    <p class="quiet">${esc(R["기준일"]["사서"])} 공시. 자격은 기간제 교원, 강사, 순회 교사까지 센 수이고, 직위는 기간제를 뺀 수입니다. 사서 자격증이 있는 직원은 들어 있지 않습니다.</p>`;
}
function lifelong(r) {
  const unsure = r["시설 상태 모름"] || 0, e = Object.entries(r["평생시설"]).sort((a, b) => b[1] - a[1]), max = Math.max(1, ...e.map(x => x[1])), d = R["기준일"]["평생시설"];
  $("lifelong").innerHTML = `<p style="margin:0">신고된 평생교육시설 <b>${fmt(sum(r["평생시설"]))}곳</b></p>` +
    e.map(([n, v]) => `<div class="barrow"><p><span>${esc(n)}</span><span>${fmt(v)}곳</span></p>${stack([[n, v, "--s1"]], max)}</div>`).join("") +
    `<p>${esc(R["기준일"]["강좌"])}년에 시작한 평생학습 강좌 <b>${fmt(r["강좌"])}개</b></p>
    <p class="quiet">시설은 폐원과 휴원으로 적힌 곳을 뺐습니다.${unsure ? ` 위 숫자 가운데 ${fmt(unsure)}곳은 원자료에 운영 상태가 비어 있어, 문을 닫은 곳이 섞였을 수 있습니다.` : ""} 기관마다 기준일이 ${esc(d[0])}부터 ${esc(d[1])}까지 다릅니다. 강좌는 표준데이터로 올린 기관 것만 세므로 실제보다 적을 수 있어 지역끼리 견주지 않았습니다.</p>`;
}
async function closed(r, sido, sgg) {
  const e = Object.entries(r["폐교"]), box = $("closed"), d = R["기준일"]["폐교"];
  box.innerHTML = e.length ? `<p style="margin:0">원자료에 올라온 폐교 <b>${fmt(sum(r["폐교"]))}곳</b></p><table><tbody>${e.sort((a, b) => b[1] - a[1]).map(([n, v]) => `<tr><th scope="row">${esc(n)}</th><td class="n">${fmt(v)}곳</td></tr>`).join("")}</tbody></table><div class="more"></div>
    <p class="quiet">팔린 폐교가 들어 있는지는 원자료에 적혀 있지 않습니다. 기준일은 교육청마다 ${esc(d[0])}부터 ${esc(d[1])}까지입니다.</p>` : `<p>원자료에 올라온 폐교가 없습니다.</p>`;
  if (!e.length) return;
  const key = location.hash, x = await get(`schools/${encodeURIComponent(sido)}.json`).catch(() => null);
  if (!x || key !== location.hash) return;
  const rows = x["폐교"].filter(y => !sgg || y[0] === sgg);
  box.querySelector(".more").innerHTML = `<details><summary>폐교 이름 보기</summary><div class="scroll" tabindex="0" role="region" aria-label="폐교 표"><table><thead><tr><th scope="col">폐교</th><th scope="col">폐교한 해</th><th scope="col">지금</th></tr></thead><tbody>${
    rows.map(y => `<tr><td>${sgg ? "" : esc(y[0]) + " "}${esc(y[1])}</td><td>${esc(y[3])}</td><td>${esc(y[4])}</td></tr>`).join("")}</tbody></table></div></details>`;
}

let S = [], inAll = false;
async function list(sido, sgg) {
  const key = location.hash;
  try {
    const x = await get(`schools/${encodeURIComponent(sido)}.json`);
    if (key !== location.hash) return;
    S = x["학교"].filter(y => !sgg || y[0] === sgg); inAll = !sgg; $("sq").value = ""; $("sl").value = ""; schoolRows();
  } catch { $("sCount").textContent = "학교 목록을 읽지 못했습니다. 새로 고침을 눌러 주세요."; $("sList").innerHTML = ""; }
}
function schoolRows() {
  const q = $("sq").value.trim(), l = $("sl").value, m = S.filter(x => (!l || x[2] === l) && x[1].includes(q)), cut = 300;
  $("sCount").textContent = m.length ? `${fmt(m.length)}곳${m.length > cut ? ` 가운데 ${cut}곳을 보입니다. 이름이나 학교급으로 좁혀 보세요.` : ""}` : "맞는 학교가 없습니다. 이름을 줄여서 찾아 보세요.";
  $("sList").innerHTML = m.length ? `<table class="wide"><thead><tr><th scope="col">학교</th><th scope="col">학교급</th><th scope="col">설립</th><th scope="col">교육지원청</th></tr></thead><tbody>${
    m.slice(0, cut).map(x => `<tr><td>${esc(x[1])}${inAll ? ` <span class="quiet">${esc(x[0])}</span>` : ""}</td><td>${esc(x[2])}</td><td>${esc(x[3])}</td><td>${esc(x[4])}</td></tr>`).join("")}</tbody></table>` : "";
}
$("sq").addEventListener("input", schoolRows); $("sl").addEventListener("input", schoolRows);

function sources() {
  $("sources").innerHTML = `<table><thead><tr><th scope="col">쓴 곳</th><th scope="col">원자료</th><th scope="col">받은 날</th></tr></thead><tbody>${
    R["원천"].map(s => `<tr><th scope="row">${esc(s["쓴 곳"])}</th><td><a href="${url(s["원천"])}">${esc(s["자료"])}</a> <a href="${url(s["정리본"])}">정리본</a><br><span class="quiet">${esc(s["이용조건"])}</span></td><td style="white-space:nowrap">${esc(s["수집일"])}</td></tr>`).join("")}</tbody></table>
    <p class="quiet">원자료를 시군구로 묶어 다시 센 숫자입니다. 광주와 전남은 지금 행정구역 이름인 전남광주통합특별시로 모았습니다. 주소로 지역을 정하지 못한 ${
    fmt(sum(R["지역을 정하지 못한 줄"]))}건은 시군구 숫자에서 빠지고, 시도나 전국 합에만 들어갑니다.</p>`;
}

/* 자료 찾기 */
let I = null, shown = 50;
async function find() {
  document.title = "교육 자료 찾기";
  if (I) return;
  try {
    const d = await get("index.json");
    I = d["줄"].map(r => Object.fromEntries(d["칸"].map((c, i) => [c, r[i]])));
    const count = k => { const m = new Map(); for (const r of I) m.set(r[k], (m.get(r[k]) || 0) + 1); return [...m].sort((a, b) => b[1] - a[1]); };
    for (const [id, k] of [["fAxis", "갈래"], ["fState", "상태"]]) $(id).insertAdjacentHTML("beforeend", count(k).map(([v, n]) => `<option value="${esc(v)}">${esc(v)} (${fmt(n)})</option>`).join(""));
    const got = I.filter(r => ["받음", "일부 받음"].includes(r["상태"])).length;
    $("findLead").textContent = `지금까지 찾아 둔 교육 자료는 ${fmt(I.length)}건입니다.${got < I.length ? ` 이 가운데 ${fmt(got)}건을 받아 두었습니다.` : " 모두 받아 두었습니다."} ${d["만든 날"]}에 정리했습니다.`;
    rows();
  } catch { $("findLead").textContent = "색인을 읽지 못했습니다. 새로 고침을 눌러 주세요."; }
}
function rows() {
  if (!I) return;
  const q = $("q").value.trim().toLowerCase().split(/\s+/).filter(Boolean), a = $("fAxis").value, s = $("fState").value;
  const m = I.filter(r => (!a || r["갈래"] === a) && (!s || r["상태"] === s) && q.every(w => `${r["자료"]} ${r["기관"]}`.toLowerCase().includes(w)));
  $("fCount").textContent = m.length ? `${fmt(m.length)}건` : "맞는 자료가 없습니다. 낱말을 줄이거나 갈래를 전체로 바꿔 보세요.";
  $("items").hidden = !m.length;
  $("items").innerHTML = m.slice(0, shown).map(r => `<li><div class="row"><b>${esc(r["자료"].replace(/_/g, " "))}</b><span class="state${r["상태"] === "받음" ? " ok" : ""}">${esc(r["상태"])}</span></div>
    <p class="meta"><span>${esc(r["갈래"])}</span>${r["건수"] !== "" ? `<span>${fmt(r["건수"])}줄</span>` : ""}${r["기준일"] ? `<span>기준 ${esc(r["기준일"])}</span>` : ""}${r["이용조건"] ? `<span>${esc(r["이용조건"])}</span>` : ""}</p>
    <p class="meta">${url(r["폴더"]) ? `<a href="${url(r["폴더"])}">받은 자료 열기</a>` : ""}${url(r["원천"]) ? `<a href="${url(r["원천"])}">원래 있던 곳</a>` : ""}</p></li>`).join("");
  $("more").hidden = m.length <= shown;
}
for (const id of ["q", "fAxis", "fState"]) $(id).addEventListener("input", () => { shown = 50; rows(); });
$("more").addEventListener("click", () => { shown += 50; rows(); });

/* 수집 현황 */
let stDone = false;
const RUN = {"portal-files": "공공데이터포털 파일", "world": "해외 교육 통계", "site": "이 사이트 자료 만들기", "probe": "원천이 열리는지 확인", "pr-tests": "프로그램 시험"};
const END = {success: "성공", failure: "실패", cancelled: "멈춤", timed_out: "시간 초과", skipped: "건너뜀"};
async function status() {
  document.title = "교육 자료 수집 현황";
  if (stDone) return;
  let d;
  try { d = await get("status.json"); } catch { $("stLead").textContent = "현황을 읽지 못했습니다. 새로 고침을 눌러 주세요."; return; }
  stDone = true;
  const st = Object.keys(d["상태별"]), total = sum(d["상태별"]);
  $("stLead").textContent = `지금까지 찾아 둔 교육 자료 ${fmt(total)}건 가운데 ${fmt(d["상태별"]["받음"] || 0)}건을 다 받았습니다. 아직 찾는 중이라 전체 수는 늘어납니다. ${d["만든 날"]}에 센 숫자입니다.`;
  const p = d["포털"], w = Object.values(d["해외"]);
  $("stBody").innerHTML = `
  <article><h2>갈래마다 받은 자료</h2><div class="scroll" style="max-height:none" tabindex="0" role="region" aria-label="갈래별 표"><table><thead><tr><th scope="col">갈래</th>${st.map(s => `<th scope="col" class="n">${esc(s)}</th>`).join("")}</tr></thead><tbody>${
    Object.entries(d["갈래별"]).map(([k, v]) => `<tr><th scope="row">${esc(k)}</th>${st.map(s => `<td class="n">${fmt(v[s] || 0)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>
    <p class="quiet">문화정책 자료를 모을 때 이미 받은 교육 자료도 함께 셉니다. 같은 공공데이터포털 자료를 두 곳에서 받았으면 한 건으로 셉니다.</p></article>
  <article><h2>교육 자료를 받아 올 곳</h2><table><thead><tr><th scope="col">원천</th><th scope="col">상태</th></tr></thead><tbody>${
    d["원천"].map(s => `<tr><td><a href="${url(s["주소"])}">${esc(s["이름"])}</a></td><td>${s["받음"] ? "받고 있음" : "준비 중"}</td></tr>`).join("")}</tbody></table>
    ${p["후보"] ? `<p>공공데이터포털은 ${fmt(p["후보"])}건 가운데 ${fmt(p["본 자료"])}건을 살펴봤습니다.</p>` : ""}
    ${w.length ? `<h3>해외 원천</h3><table><thead><tr><th scope="col">원천</th><th scope="col">상태</th><th scope="col" class="n">받은 표</th><th scope="col" class="n">목록</th></tr></thead><tbody>${w.map(x => `<tr><td>${esc(x["자료"])}</td><td>${esc(x["상태"])}</td><td class="n">${fmt(x["표"])}</td><td class="n">${fmt(x["목록"])}</td></tr>`).join("")}</tbody></table>` : ""}</article>
  <article><h2>마지막 수집 실행</h2><div id="runs"><p class="quiet">읽는 중입니다.</p></div></article>`;
  try {
    const r = await fetch("https://api.github.com/repos/altarry-prog/edu-data/actions/runs?per_page=100");
    if (!r.ok) throw 0;
    const last = new Map();
    for (const x of (await r.json()).workflow_runs) if (!last.has(x.name)) last.set(x.name, x);
    const when = t => new Date(t).toLocaleString("ko-KR", {timeZone: "Asia/Seoul", month: "long", day: "numeric", hour: "numeric", minute: "2-digit"});
    $("runs").innerHTML = last.size ? `<table><thead><tr><th scope="col">하는 일</th><th scope="col">결과</th><th scope="col">시작한 때</th></tr></thead><tbody>${[...last.values()].map(x =>
      `<tr><td><a href="${url(x.html_url)}">${esc(RUN[x.name] || x.name)}</a></td><td>${x.status === "completed" ? esc(END[x.conclusion] || x.conclusion) : "도는 중"}</td><td>${esc(when(x.run_started_at || x.created_at))}</td></tr>`).join("")}</tbody></table>` : `<p>아직 실행한 적이 없습니다.</p>`;
  } catch { $("runs").innerHTML = `<p>GitHub 에서 실행 기록을 읽지 못했습니다. <a href="https://github.com/altarry-prog/edu-data/actions">실행 기록을 직접 열어 보세요.</a></p>`; }
}

addEventListener("hashchange", route);
let width = innerWidth;
addEventListener("resize", () => { if (innerWidth !== width) { width = innerWidth; if (R && !$("v-area").hidden) route(); } });
route();
})();
