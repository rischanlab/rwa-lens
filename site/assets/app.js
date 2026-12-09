// rwa-lens: the page. Reads data/bundle.json, written by `rwa-lens build`.
// No dependencies. Every number drawn here was computed by rwa-liquidity's
// classification and passed through unchanged; this file only lays it out.

import { initVerify, renderCheck } from "./verify.js";

const SVGNS = "http://www.w3.org/2000/svg";

const CAT = {
  creation: { label: "Creation", rule: "Transfer event from the zero address (mint convention)", evidence: "chain_convention" },
  destruction: { label: "Destruction", rule: "Transfer event to the zero or a configured dead address (burn convention)", evidence: "chain_convention" },
  issuer_linked: { label: "Issuer-linked", rule: "to or from an address in the issuer list", evidence: "documented_address" },
  residual: { label: "Residual", rule: "no rule applies (default)", evidence: "default_exclusion" },
  unresolved: { label: "Unresolved", rule: "between two boundary addresses", evidence: "rule_conflict" },
};

// What a category, node or edge rests on. Kept separate from the category hue:
// the page shows evidence as text and a glyph, never as a colour.
const EVIDENCE_TEXT = {
  chain_convention: "chain convention (zero-address Transfer)",
  documented_address: "address in the issuer list",
  official_issuer: "issuer's current published list",
  official_issuer_deprecated: "issuer's page, listed as deprecated",
  official_issuer_archived: "archived copy of the issuer's list only",
  explorer_label: "block-explorer label (third party)",
  scenario_defined: "assigned by the synthetic scenario",
  not_known: "listed, no justification recorded",
  mixed: "mixed issuer evidence (per-address split not observed)",
  default_exclusion: "default: no rule applies",
  rule_conflict: "rules conflict",
  no_role_evidence: "no role evidence (default)",
  aggregate: "aggregate of default-role addresses",
};

// Glyphs for the strength of an address role, strongest first.
const EVIDENCE_GLYPH = {
  official_issuer: "●",
  official_issuer_deprecated: "◆",
  official_issuer_archived: "◐",
  explorer_label: "○",
  scenario_defined: "△",
  not_known: "?",
  mixed: "◑",
  chain_convention: "■",
};

const STATUS_TEXT = {
  no_transfers: "no transfers in the month",
  not_measured: "not measured",
  undefined_zero_residual: "F undefined: residual is zero",
  unreconciled: "holder figures withheld: ledger does not reconcile with totalSupply()",
  below_floor: "conditional figures flagged: coverage C below 50%",
  provisional_unreconciled: "turnover provisional: replayed ledger does not reconcile",
};

const VERIFY_TEXT = {
  verified_current_page: "confirmed on the issuer's live page",
  verified_current_page_legacy_section: "confirmed in the legacy (deprecated) section of the issuer's live page",
  issuer_page_unreachable_explorer_consistent: "issuer page not reachable when checked; explorer tag consistent",
  archive_not_inspected: "archived page cited but not opened",
  verified_archived_page: "confirmed in Internet Archive copies of the issuer's page; not on the live page",
  verified_archived_page_live_blocked: "confirmed in Internet Archive copies; live page refused automated access",
  verified_explorer_tag: "explorer tag confirmed",
  no_source_recorded: "no source recorded",
  registry_comment_only: "registry comment only, not rechecked",
};

// Left to right inside a stacked bar: what survives every rule sits at zero,
// and each rule peels its category off the far end, in the paper's order.
const STACK = ["residual", "unresolved", "issuer_linked", "destruction", "creation"];

const ROLE_TEXT = {
  source: "Creation source",
  holder: "Other address (default role)",
  intermediary: "Excluded intermediary",
  issuer: "Issuer address",
  sink: "Destruction sink",
};

const state = {
  bundle: null,
  asset: null,
  month: null,
  hidden: new Set(),
  step: 0,
  selected: null,
};

// ---------------------------------------------------------------- helpers

function svg(tag, attrs = {}, parent = null) {
  const node = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs)) if (v !== null && v !== undefined) node.setAttribute(k, v);
  if (parent) parent.appendChild(node);
  return node;
}

function html(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined) continue;
    if (k === "text") node.textContent = v;
    else if (k === "html") node.innerHTML = v;
    else node.setAttribute(k, v);
  }
  for (const child of [].concat(children)) if (child) node.append(child);
  return node;
}

function text(parent, x, y, value, attrs = {}) {
  const node = svg("text", { x, y, ...attrs }, parent);
  node.textContent = value;
  return node;
}

const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

function pct(v, { sign = false } = {}) {
  if (v === null || v === undefined || Number.isNaN(v)) return "n/a";
  const p = v * 100;
  const a = Math.abs(p);
  let s;
  if (a === 0) s = "0%";
  else if (a < 0.01) s = "<0.01%";
  else if (a < 1) s = p.toFixed(2) + "%";
  else if (a < 100) s = p.toFixed(1) + "%";
  else s = Math.round(p).toLocaleString("en-US") + "%";
  return sign && p > 0 ? "+" + s : s;
}

function amt(v) {
  if (v === null || v === undefined) return "n/a";
  const a = Math.abs(v);
  if (a >= 1e9) return (v / 1e9).toFixed(a >= 1e10 ? 1 : 2) + "B";
  if (a >= 1e6) return (v / 1e6).toFixed(a >= 1e7 ? 1 : 2) + "M";
  if (a >= 1e4) return (v / 1e3).toFixed(0) + "K";
  if (a >= 1e3) return (v / 1e3).toFixed(1) + "K";
  if (a >= 1) return v.toFixed(0);
  return v.toPrecision(2);
}

const num = (v, d = 0) => (v === null || v === undefined ? "n/a" : v.toLocaleString("en-US", { maximumFractionDigits: d, minimumFractionDigits: d }));
const factor = (v) => (v === null || v === undefined ? "n/a" : v >= 100 ? Math.round(v) + "×" : v.toFixed(v >= 10 ? 1 : 2) + "×");
const short = (a) => (a ? `${a.slice(0, 6)}…${a.slice(-4)}` : "");
const color = (c) => `var(--c-${c})`;

function dashFor(category, viaIntermediary) {
  if (category === "unresolved") return "1.5 4";
  if (category === "residual" && viaIntermediary) return "7 4";
  return null;
}

function swatch(category, { via = false, width = 26 } = {}) {
  const s = svg("svg", { width, height: 12, viewBox: `0 0 ${width} 12`, "aria-hidden": "true" });
  svg("line", {
    x1: 2, y1: 6, x2: width - 2, y2: 6,
    stroke: color(category), "stroke-width": 4, "stroke-linecap": "round",
    "stroke-dasharray": dashFor(category, via),
  }, s);
  return s;
}

function hatch(defs, id) {
  const p = svg("pattern", { id, width: 6, height: 6, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)" }, defs);
  svg("rect", { width: 6, height: 6, fill: "var(--surface-2)" }, p);
  svg("line", { x1: 0, y1: 0, x2: 0, y2: 6, stroke: "var(--muted)", "stroke-width": 1.4 }, p);
}

// ---------------------------------------------------------------- tooltip

const tip = document.getElementById("tip");

function showTip(event, content) {
  tip.innerHTML = content;
  tip.classList.add("on");
  moveTip(event);
}

function moveTip(event) {
  const pad = 14;
  const r = tip.getBoundingClientRect();
  let x = event.clientX + pad;
  let y = event.clientY + pad;
  if (x + r.width > window.innerWidth - 8) x = event.clientX - r.width - pad;
  if (y + r.height > window.innerHeight - 8) y = event.clientY - r.height - pad;
  tip.style.left = Math.max(8, x) + "px";
  tip.style.top = Math.max(8, y) + "px";
}

const hideTip = () => tip.classList.remove("on");

function hover(node, content) {
  node.addEventListener("pointerenter", (e) => showTip(e, typeof content === "function" ? content() : content));
  node.addEventListener("pointermove", moveTip);
  node.addEventListener("pointerleave", hideTip);
}

const tipRow = (k, v, sw = null) =>
  `<div class="row"><span>${sw ? `<span class="sw" style="background:${color(sw)}"></span>` : ""}${esc(k)}</span><span>${esc(v)}</span></div>`;

// ---------------------------------------------------------------- data access

const assets = () => state.bundle.assets;
const monthOf = (asset, month) => asset.months.find((m) => m.month === month) || asset.months[asset.months.length - 1];
const current = () => monthOf(state.asset, state.month);

function panelMonths() {
  const set = new Set();
  for (const a of assets()) if (a.level === "panel") for (const m of a.months) set.add(m.month);
  return [...set].sort();
}

// ---------------------------------------------------------------- controls

function buildControls() {
  const select = document.getElementById("asset");
  const groups = new Map();
  for (const a of assets()) {
    const key = a.synthetic ? `Event level, synthetic (${a.dataset})` : `Real assets (${a.dataset})`;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(a);
  }
  for (const [label, items] of groups) {
    const g = html("optgroup", { label });
    for (const a of items) g.append(html("option", { value: a.symbol, text: a.name ? `${a.symbol}: ${a.name}` : a.symbol }));
    select.append(g);
  }
  select.addEventListener("change", () => selectAsset(select.value));
  document.getElementById("month").addEventListener("change", (e) => {
    state.month = e.target.value;
    state.selected = null;
    render();
  });
  document.getElementById("theme").addEventListener("click", () => {
    const root = document.documentElement;
    const dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
    root.dataset.theme = dark ? "light" : "dark";
    try { localStorage.setItem("rwa-lens-theme", root.dataset.theme); } catch { /* storage unavailable */ }
  });
  try {
    const saved = localStorage.getItem("rwa-lens-theme");
    if (saved) document.documentElement.dataset.theme = saved;
  } catch { /* storage unavailable */ }
  for (const button of document.querySelectorAll(".table-toggle")) {
    button.addEventListener("click", () => {
      const on = button.getAttribute("aria-pressed") !== "true";
      button.setAttribute("aria-pressed", String(on));
      const id = button.dataset.for;
      document.getElementById(`${id}-table`).hidden = !on;
      const chart = document.getElementById(`${id}-chart`);
      (chart.closest(".scroll-x") || chart).hidden = on;
      const legend = id === "lanes" ? document.getElementById("legend") : null;
      if (legend) legend.hidden = on;
    });
  }
}

function selectAsset(symbol, month = null) {
  state.asset = assets().find((a) => a.symbol === symbol) || assets()[0];
  const months = state.asset.months.map((m) => m.month);
  if (month && months.includes(month)) state.month = month;
  else if (!months.includes(state.month)) state.month = months[months.length - 1];
  state.selected = null;
  state.step = 0;
  render();
}

function syncControls() {
  document.getElementById("asset").value = state.asset.symbol;
  const select = document.getElementById("month");
  select.replaceChildren(...state.asset.months.map((m) => html("option", { value: m.month, text: m.month })));
  select.value = state.month;
  select.disabled = state.asset.months.length < 2;
  const hash = `#asset=${encodeURIComponent(state.asset.symbol)}&month=${state.month}${document.body.classList.contains("paper") ? "&paper=1" : ""}`;
  if (location.hash !== hash) try { history.replaceState(null, "", hash); } catch { /* not allowed in some frames */ }
}

// "2025-12" -> "Dec 2025"
function monthName(ym) {
  const [y, mo] = ym.split("-");
  return `${"Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ")[+mo - 1]} ${y}`;
}

// ---------------------------------------------------------------- overview

function statusNotes(m) {
  const s = m.status || {};
  return [s.activity, s.factor, s.holders, s.turnover].filter((k) => STATUS_TEXT[k]).filter((k, i, all) => all.indexOf(k) === i && !(k === "not_measured" && i > 0)).map((k) => STATUS_TEXT[k]);
}

function statusGlyphs(m) {
  const s = m.status || {};
  const g = [];
  if (s.activity === "no_transfers") g.push("∅");
  if (s.activity === "not_measured") g.push("–");
  if (s.holders === "unreconciled") g.push("≠");
  if (s.factor === "undefined_zero_residual") g.push("÷");
  if (s.holders === "below_floor") g.push("◌");
  return g.join(" ");
}

function renderOverview() {
  const months = panelMonths();
  const month = months.includes(state.month) ? state.month : months[months.length - 1];
  document.getElementById("overview-title").textContent = `Recorded versus residual turnover, ${month}`;
  const rows = assets()
    .map((a) => ({ a, m: a.months.find((x) => x.month === month) }))
    .filter((r) => r.m);
  const real = rows.filter((r) => !r.a.synthetic);
  const synth = rows.filter((r) => r.a.synthetic);
  const order = (list) =>
    list.sort((p, q) => {
      const fp = p.m.f ?? (p.m.t_all > 0 ? 1 : -1);
      const fq = q.m.f ?? (q.m.t_all > 0 ? 1 : -1);
      return fq - fp || (q.m.t_all ?? -1) - (p.m.t_all ?? -1);
    });
  const list = [...order(real), ...(synth.length ? [null] : []), ...order(synth)];

  const W = 900, rowH = 26, top = 30, left = 150, right = 200;
  const H = top + list.length * rowH + 10;
  const values = rows.flatMap((r) => [r.m.t_all, r.m.t_res]).filter((v) => v > 0);
  const floor = 1e-4;
  const hi = Math.pow(10, Math.ceil(Math.log10(Math.max(...values, 1))));
  const x = (v) => left + ((Math.log10(Math.max(v, floor)) - Math.log10(floor)) / (Math.log10(hi) - Math.log10(floor))) * (W - left - right);

  const root = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img", "aria-label": `Recorded and residual turnover by asset for ${month}` });
  root.style.minWidth = "640px";
  const axis = svg("g", { class: "axis" }, root);
  for (let e = Math.log10(floor); e <= Math.log10(hi); e++) {
    const v = Math.pow(10, e);
    svg("line", { x1: x(v), x2: x(v), y1: top - 6, y2: H - 6, class: "gridline" }, axis);
    text(axis, x(v), top - 12, pct(v).replace("<", ""), { "text-anchor": "middle" });
  }
  text(axis, W - right + 30, top - 12, "F", { "text-anchor": "start" });
  text(axis, W - right + 80, top - 12, "all → residual", { "text-anchor": "start" });

  list.forEach((r, i) => {
    const y = top + i * rowH + rowH / 2;
    if (r === null) {
      svg("line", { x1: 0, x2: W, y1: y, y2: y, stroke: "var(--grid)", "stroke-dasharray": "3 3" }, root);
      text(root, 0, y - 4, "SYNTHETIC, EVENT LEVEL", { class: "lane-sub" });
      return;
    }
    const g = svg("g", { class: "node", tabindex: 0, role: "button", "aria-label": `Open ${r.a.symbol}` }, root);
    const isCurrent = r.a.symbol === state.asset.symbol;
    svg("rect", { x: 0, y: y - rowH / 2 + 1, width: W, height: rowH - 2, rx: 5, fill: isCurrent ? "var(--surface-2)" : "transparent" }, g);
    text(g, 8, y + 4, r.a.symbol, { class: "node-label", "font-weight": isCurrent ? 700 : 500 });
    if (r.a.synthetic) text(g, 8 + r.a.symbol.length * 7.6 + 6, y + 4, "synthetic", { class: "node-sub" });
    const m = r.m;
    const marks = statusGlyphs(m);
    if (marks) text(g, left - 10, y + 4, marks, { class: "node-sub", "text-anchor": "end", "font-weight": 700 });
    if (m.volumes === null || m.volumes === undefined) {
      text(g, left, y + 4, `not measured: ${m.missing || "no transfer data"}`, { class: "node-sub" });
    } else if (!(m.t_all > 0)) {
      text(g, left, y + 4, "no transfers this month", { class: "node-sub" });
    } else {
      const xa = x(m.t_all), xr = x(m.t_res);
      svg("line", { x1: Math.min(xa, xr), x2: Math.max(xa, xr), y1: y, y2: y, stroke: "var(--axis)", "stroke-width": 3, "stroke-linecap": "round" }, g);
      svg("circle", { cx: xa, cy: y, r: 5.5, fill: "var(--surface)", stroke: "var(--c-total)", "stroke-width": 2 }, g);
      if (m.t_res > 0) svg("circle", { cx: xr, cy: y, r: 5.5, fill: color("residual"), stroke: "var(--surface)", "stroke-width": 2 }, g);
      else text(g, xa + 10, y + 4, "residual 0", { class: "node-sub" });
      text(g, W - right + 30, y + 4, m.f ? factor(m.f) : "undef.", { class: "value-label", "font-weight": 600 });
      text(g, W - right + 80, y + 4, `${pct(m.t_all)} → ${pct(m.t_res)}`, { class: "node-sub" });
    }
    g.addEventListener("click", () => selectAsset(r.a.symbol, month));
    g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); selectAsset(r.a.symbol, month); } });
    hover(g, () => {
      const o = m.ownership;
      return `<b>${esc(r.a.symbol)}</b> · ${esc(month)}${r.a.synthetic ? " · synthetic" : ""}` +
        tipRow("Recorded turnover", pct(m.t_all)) +
        tipRow("Residual turnover", pct(m.t_res), "residual") +
        tipRow("F", factor(m.f)) +
        tipRow("Excluded share X", pct(m.x)) +
        tipRow("Coverage C", o ? pct(o.coverage) : "withheld") +
        (statusNotes(m).length ? tipRow("Status", statusNotes(m).join("; ")) : "");
    });
  });

  document.getElementById("overview-chart").replaceChildren(root);
  document.getElementById("overview-foot").textContent =
    "Log scale; values below 0.01% are drawn at the left edge. Open circle: all Transfer events (recorded). Filled: residual. Status: ∅ no transfers in the month; – not measured; ≠ ledger does not reconcile, holder figures withheld; ÷ F undefined (zero residual); ◌ coverage below the 50% floor. Synthetic rows are separated below the line.";

  const table = html("table", { class: "data" }, [
    html("thead", {}, html("tr", {}, ["Asset", "Transfer events", "Recorded T", "Residual T", "F", "X", "Coverage C", "Status"].map((h) => html("th", { text: h })))),
    html("tbody", {}, list.filter(Boolean).map((r) =>
      html("tr", {}, [r.a.symbol + (r.a.synthetic ? " (synthetic)" : ""), r.m.n_all === null || r.m.n_all === undefined ? "–" : num(r.m.n_all), pct(r.m.t_all), pct(r.m.t_res), factor(r.m.f), pct(r.m.x), r.m.ownership ? pct(r.m.ownership.coverage) : "withheld", statusNotes(r.m).join("; ") || "ok"]
        .map((v) => html("td", { text: v }))))),
  ]);
  document.getElementById("overview-table").replaceChildren(table);
}

// ---------------------------------------------------------------- asset header

function renderHead() {
  const a = state.asset, m = current();
  document.getElementById("asset-symbol").textContent = a.symbol;
  document.getElementById("asset-name").textContent = [a.name, m.month].filter(Boolean).join(" · ");
  const tags = document.getElementById("asset-tags");
  tags.replaceChildren(
    html("span", { class: `tag ${a.synthetic ? "synthetic" : "real"}`, text: a.synthetic ? "synthetic" : "real, on-chain" }),
    " ",
    html("span", { class: "tag", text: a.level === "event" ? "event level" : m.event ? "panel + event level" : "panel, aggregate" }),
    ...(a.evidence && a.evidence.provenance === "scenario" ? [" ", html("span", { class: "tag synthetic", text: "roles scenario-defined" })] : []),
  );

  const notes = [];
  if (a.synthetic) notes.push(`Constructed data in rwa-liquidity's schema (${a.dataset}). ${a.description || ""}`.trim());
  if (m.event) notes.push(`Event-level month (${m.event.dataset}): ${num(m.event.n_all)} Transfer events and the closing balance of every address. Category counts, volumes and ownership figures recomputed from these events ${eventMatches(m) ? "equal" : "differ from"} the panel's.`);
  else if (a.level === "panel") notes.push("The paper panel has volumes by category but no addresses, so the lanes aggregate every holder into one node. Pool and issuer-to-burn flows can only be separated with event-level data.");
  if (m.reconciled === false) notes.push("The transfer ledger does not reconcile with the contract's totalSupply(), so ownership figures are withheld, as in the paper.");
  if (m.missing) notes.push(`Not measured this month: ${m.missing}.`);
  if (m.status && m.status.factor === "undefined_zero_residual") notes.push("Residual volume is zero, so F is undefined for this month.");
  if (m.status && m.status.holders === "below_floor") notes.push("Coverage C is below the 50% reporting floor: conditional concentration figures are flagged, not reported.");
  for (const w of a.warnings || []) notes.push(w);
  const icon = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" aria-hidden="true"><circle cx="12" cy="12" r="10"/><path d="M12 8v5M12 16.5v.5"/></svg>';
  document.getElementById("asset-notices").replaceChildren(...notes.map((n) => html("div", { class: "notice", html: `${icon}<span>${esc(n)}</span>` })));

  const o = m.ownership;
  const kpis = [
    ["Recorded turnover", pct(m.t_all), "Transfer-event volume ÷ closing supply"],
    ["Residual turnover", pct(m.t_res), "after every rule"],
    ["Classification factor F", factor(m.f), "recorded ÷ residual"],
    ["Excluded share X", pct(m.x), "of recorded volume"],
    ["Address-balance coverage C", o ? pct(o.coverage) : "withheld", o ? `${num(o.retained_holders)} retained addresses${o.assessable ? "" : ", below 50% floor"}` : m.reconciled === false ? "ledger does not reconcile" : "no balance data"],
    ["Closing supply", amt(m.supply), `${num(m.holders)} addresses with a balance · ${num(m.n_all)} Transfer events`],
  ];
  document.getElementById("kpis").replaceChildren(
    ...kpis.map(([k, v, s]) => html("div", { class: "kpi" }, [html("div", { class: "k", text: k }), html("div", { class: "v", text: v }), html("div", { class: "s", text: s })])),
  );
}

// ---------------------------------------------------------------- lifecycle lanes

function issuerSourceType(a) {
  const kinds = new Set(a.evidence.issuers.map((i) => i.source_type));
  if (!kinds.size) return null;
  return kinds.size === 1 ? [...kinds][0] : "mixed";
}

function aggregateGraph(a, m) {
  // Panel rows carry category volumes only. Draw one node per role, keeping the
  // documented issuer and pool addresses visible with their labels.
  const v = m.volumes || {};
  const n = m.counts || {};
  const o = m.ownership;
  const zero = "0x0000000000000000000000000000000000000000";
  const nodes = [
    { id: "source:zero", role: "source", address: zero, label: "zero address", basis: "chain_convention", source: "zero-address convention: EIP-20 says a mint SHOULD emit a Transfer from 0x0", volume: (v.creation || 0) + (v.unresolved || 0) },
    { id: "holders", role: "holder", address: null, label: `${num(m.holders)} other addresses`, basis: "aggregate", source: "every address no rule claims (default role)", share: o ? o.coverage : null, balance: o ? o.coverage * m.supply : null, volume: 0 },
  ];
  for (const p of (o && o.parts ? o.parts.filter((x) => x.kind === "intermediary") : a.evidence.intermediaries.map((x) => ({ ...x, share: null })))) {
    const ev = a.evidence.intermediaries.find((x) => x.address === p.address) || {};
    nodes.push({ id: p.address, role: "intermediary", address: p.address, label: p.label, basis: ev.source_type || "not_known", source: ev.source || "", source_url: ev.source_url || null, checked: ev.checked || null, share: p.share, balance: p.share !== null ? p.share * m.supply : null, volume: null, splitUnknown: o && o.pool_split_unknown });
  }
  const issuerBasis = issuerSourceType(a);
  if (a.evidence.issuers.length || v.issuer_linked > 0) {
    nodes.push({ id: "issuers", role: "issuer", address: null, label: `${a.evidence.issuers.length} listed issuer address${a.evidence.issuers.length === 1 ? "" : "es"}`, basis: issuerBasis || "not_known", source: a.evidence.origin || "rwa-liquidity known_addresses.toml", checked: (a.evidence.issuers[0] || {}).checked || null, share: null, balance: null, volume: v.issuer_linked || 0, members: a.evidence.issuers });
  }
  nodes.push({ id: "sink:zero", role: "sink", address: zero, label: "zero / dead address", basis: "chain_convention", source: "burn convention: a Transfer to the zero or a configured dead address", volume: (v.destruction || 0) + (v.unresolved || 0) });
  const edge = (source, target, category) =>
    v[category] > 0 ? { source, target, category, evidence: category === "issuer_linked" ? issuerBasis || "not_known" : CAT[category].evidence, via_intermediary: false, amount: v[category], count: n[category] } : null;
  const edges = [
    edge("source:zero", "holders", "creation"),
    edge("holders", "holders", "residual"),
    edge("holders", "issuers", "issuer_linked"),
    edge("holders", "sink:zero", "destruction"),
    edge("source:zero", "sink:zero", "unresolved"),
  ].filter(Boolean);
  return { nodes, edges, merged: 0, aggregate: true };
}

function renderLegend(a, m, graph) {
  const legend = document.getElementById("legend");
  const items = [];
  for (const c of STACK.slice().reverse()) {
    const count = graph.edges.filter((e) => e.category === c).length;
    if (!count && !(m.volumes && m.volumes[c] > 0)) continue;
    const b = html("button", { type: "button", "aria-pressed": String(!state.hidden.has(c)), title: `${CAT[c].label}: ${CAT[c].rule}` }, [
      swatch(c), html("span", { text: CAT[c].label }), html("span", { class: "ev", text: EVIDENCE_TEXT[CAT[c].evidence] }),
    ]);
    b.addEventListener("click", () => {
      state.hidden.has(c) ? state.hidden.delete(c) : state.hidden.add(c);
      renderLanes();
    });
    items.push(b);
  }
  const note = (children) => html("span", { class: "legend-note" }, children);
  if (graph.edges.some((e) => e.via_intermediary)) items.push(note([swatch("residual", { via: true }), html("span", { text: "Residual through a pool" })]));
  const kinds = [...new Set(graph.nodes.filter((n) => EVIDENCE_GLYPH[n.basis] && (n.role === "issuer" || n.role === "intermediary")).map((n) => n.basis))];
  for (const k of kinds) items.push(note([html("span", { class: "glyph", "aria-hidden": "true", text: EVIDENCE_GLYPH[k] }), html("span", { text: `role: ${EVIDENCE_TEXT[k]}` })]));
  if (graph.aggregate) {
    items.push(note([html("span", { text: "Monthly aggregates: bars are category totals; sending and receiving addresses are not in this data, so no edges are drawn" })]));
  } else {
    items.push(note([html("span", { text: "Edge width = max(1.6 px, k × volume in the month), a flow; node height ∝ closing balance, a stock" })]));
    items.push(note([html("span", { text: "Role-ordered event graph: not a conserved Sankey, not a trace of token units" })]));
  }
  legend.replaceChildren(...items);
}

// Monthly panel rows carry category totals and nothing about endpoints, so the
// aggregate view is a category summary, not a graph: one bar per category, and
// the role classes listed below it as text. No mark joins two roles.
function renderAggregateSummary(a, m, graph) {
  const v = m.volumes || {};
  const n = m.counts || {};
  const supply = m.supply || 1;
  const order = state.bundle.meta.ladder_order;
  const removed = new Set(order.slice(0, state.step));
  const cats = [...order, "residual"].filter((c, i, all) => all.indexOf(c) === i);
  // Narrow viewBox so the text stays legible when the figure is one paper column wide.
  const W = 660, left = 250, right = 420, rowH = 46, top = 64;
  const SHORT = { creation: "from the zero address", destruction: "to zero or a dead address", issuer_linked: "touches a listed issuer", unresolved: "boundary to boundary", residual: "no rule applies (default)" };
  const issuers = a.evidence.issuers;
  const pools = graph.nodes.filter((x) => x.role === "intermediary");
  const holders = graph.nodes.find((x) => x.role === "holder");
  const byType = {};
  for (const i of issuers) byType[i.source_type] = (byType[i.source_type] || 0) + 1;
  const SHORT_EVIDENCE = { official_issuer: "on issuer's current page", official_issuer_deprecated: "listed there as deprecated", official_issuer_archived: "archived copy only", explorer_label: "explorer label", not_known: "no source" };
  const roleRows = [
    [`Listed issuer addresses: ${issuers.length}`, Object.entries(byType).map(([k, c]) => `${EVIDENCE_GLYPH[k] || ""} ${c} ${SHORT_EVIDENCE[k] || EVIDENCE_TEXT[k] || k}`).join(" · ") || "none listed"],
    ...pools.map((p) => [`${EVIDENCE_GLYPH[p.basis] || ""} Listed pool (excluded): ${p.label}`, `${SHORT_EVIDENCE[p.basis] || EVIDENCE_TEXT[p.basis] || p.basis}; holds ${p.share !== null && p.share !== undefined ? pct(p.share) + " of supply" : "unknown share"}${p.splitUnknown ? " (split assumed)" : ""}`]),
    [`Other addresses (default role): ${holders ? holders.label.replace(" other addresses", "") : "?"}`, holders && holders.share !== null && holders.share !== undefined ? `retained coverage ${pct(holders.share)} of closing supply` : "coverage not measured"],
  ];
  const H = top + cats.length * rowH + 28 + roleRows.length * 44 + 16;
  const root = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img", "aria-label": `Monthly category totals for ${a.symbol}; endpoints not observed` });
  root.style.minWidth = "700px";
  svg("rect", { x: 0, y: 0, width: W, height: 48, rx: 4, fill: "var(--surface-2)" }, root);
  text(root, W / 2, 20, "MONTHLY AGGREGATES ONLY · ENDPOINTS NOT OBSERVED", { class: "lane-label", "text-anchor": "middle" });
  text(root, W / 2, 39, "category totals; no address-to-address edges are drawn", { class: "lane-sub", "text-anchor": "middle" });
  const maxShare = Math.max(...cats.map((c) => (v[c] || 0) / supply), 1e-9);
  cats.forEach((c, i) => {
    const y = top + i * rowH;
    const g = svg("g", {}, root);
    text(g, 8, y + 16, CAT[c].label, { class: "node-label", "font-weight": 600 });
    text(g, 8, y + 34, SHORT[c], { class: "node-sub" });
    svg("line", { x1: left, x2: left, y1: y, y2: y + 30, stroke: "var(--ink-2)", "stroke-width": 1 }, g);
    const share = (v[c] || 0) / supply;
    const w = share > 0 ? Math.max(3, (share / maxShare) * (right - left)) : 0;
    if (w) svg("rect", { x: left, y: y + 6, width: w, height: 20, rx: 3, fill: color(c), "stroke-dasharray": dashFor(c, false), stroke: c === "unresolved" ? "var(--ink-2)" : "none" }, g);
    const label = share > 0 ? `${pct(share)} · ${num(n[c])} events` : "none";
    text(g, left + w + 8, y + 21, label, { class: "value-label" });
    if (removed.has(c) || state.hidden.has(c)) g.classList.add("faded");
    hover(g, () => `<b>${esc(CAT[c].label)}</b>` + tipRow("Rule", CAT[c].rule, c) + tipRow("Volume", amt(v[c] || 0)) + tipRow("Share of supply", pct(share)) + tipRow("Transfers", num(n[c] || 0)) + tipRow("Endpoints", "not observed in monthly data"));
  });
  let y = top + cats.length * rowH + 14;
  text(root, 8, y + 4, "ROLE CLASSES (NOT OBSERVED COUNTERPARTIES)", { class: "lane-label" });
  y += 16;
  for (const [head, sub] of roleRows) {
    text(root, 8, y + 16, head, { class: "node-label", "font-weight": 600 });
    text(root, 8, y + 34, sub, { class: "node-sub" });
    y += 44;
  }
  document.getElementById("lanes-chart").replaceChildren(root);
  const foot = [
    "Aggregate view: each bar is a monthly category total. The panel does not say which addresses sent or received these events, which issuer address was involved, or in which direction, so no edges are drawn and the role classes are listed as text.",
  ];
  if (m.label_timing === "known_only_later") foot.push("Issuer roles for this month are applied retrospectively, from a registry checked in August to October 2026.");
  if (!m.volumes) foot.push("No transfer data for this month.");
  document.getElementById("lanes-foot").textContent = foot.join(" ");
  document.getElementById("lanes-table").replaceChildren(html("table", { class: "data" }, [
    html("thead", {}, html("tr", {}, ["Category", "Rule", "Volume", "Share of supply", "Transfers", "Endpoints"].map((h) => html("th", { text: h })))),
    html("tbody", {}, cats.map((c) => html("tr", {}, [CAT[c].label, CAT[c].rule, amt(v[c] || 0), pct((v[c] || 0) / supply), num(n[c] || 0), "not observed"].map((x) => html("td", { text: x }))))),
  ]));
}

// A panel asset can carry real event-level data for some months; use its graph there.
function graphOf(a, m) {
  return (a.graphs && a.graphs[m.month]) || a.graph || aggregateGraph(a, m);
}

function eventMatches(m) {
  const close = (x, y) => Math.abs((x || 0) - (y || 0)) <= 1e-9 * Math.max(1, Math.abs(x || 0), Math.abs(y || 0));
  const cats = state.bundle.meta.categories;
  return cats.every((c) => m.event.counts[c] === m.counts[c] && close(m.event.volumes[c], m.volumes[c])) &&
    (!m.ownership || ["h_all", "h_ret", "k_all", "k_ret", "coverage"].every((k) => close(m.event.ownership[k], m.ownership[k])));
}

function renderLanes() {
  const a = state.asset, m = current();
  const graph = graphOf(a, m);
  renderLegend(a, m, graph);
  if (graph.aggregate) return renderAggregateSummary(a, m, graph);

  const removed = new Set(state.bundle.meta.ladder_order.slice(0, state.step));
  const lanes = state.bundle.meta.lanes;
  const W = 1130, top = 70, bottom = 46;
  const laneX = { source: 70, holder: 340, intermediary: 590, issuer: 810, sink: 990 };
  const nodeW = 14;
  const supply = m.supply || 1;

  // Node heights: holders and pools on one share scale, so a pool's container
  // is directly comparable with the holders beside it.
  const byRole = Object.fromEntries(lanes.map((l) => [l, graph.nodes.filter((n) => n.role === l)]));
  const holderShare = byRole.holder.reduce((s, n) => s + (n.share || 0), 0);
  const poolShare = byRole.intermediary.reduce((s, n) => s + (n.share || 0), 0);
  const scale = Math.min(420, 420 / Math.max(holderShare, poolShare, 0.25));
  const gap = { holder: 4, intermediary: 70, issuer: 70, source: 30, sink: 30 };
  const minH = { holder: 14, intermediary: 26, issuer: 30, source: 52, sink: 52 };
  const fixedH = { source: 64, sink: 64, issuer: 34 };
  const layout = {};
  let laneHeights = {};
  for (const l of lanes) {
    let y = 0;
    for (const n of byRole[l]) {
      let h = fixedH[l] ?? Math.max(minH[l], (n.share || 0) * scale);
      if (graph.aggregate && l === "holder") h = Math.max(160, (n.share ?? 1) * scale);
      if (graph.aggregate && l === "issuer") h = 60;
      layout[n.id] = { x: laneX[l], y, h, n };
      y += h + gap[l];
    }
    laneHeights[l] = Math.max(0, y - gap[l]);
  }
  const bodyH = Math.max(...Object.values(laneHeights), 240);
  for (const l of lanes) {
    const offset = l === "holder" ? 0 : (bodyH - laneHeights[l]) / 2;
    for (const n of byRole[l]) layout[n.id].y += top + offset + (l === "intermediary" || l === "issuer" ? 12 : 0);
  }
  if (graph.aggregate && layout.holders) {
    // One holder node: put the issuer level with its upper port, the sink level
    // with its lower port, and the pool between them, so no flow crosses it.
    const hd = layout.holders;
    const at = (id, t) => { if (layout[id]) layout[id].y = hd.y + hd.h * t - layout[id].h / 2; };
    at("issuers", 0.15);
    at("sink:zero", 0.85);
    for (const n of byRole.intermediary) at(n.id, 0.5);
    if (byRole.intermediary.length > 1) {
      let y = hd.y + hd.h * 0.5 - (laneHeights.intermediary) / 2;
      for (const n of byRole.intermediary) { layout[n.id].y = y; y += layout[n.id].h + gap.intermediary; }
    }
  }
  const hasUnresolved = graph.edges.some((e) => e.category === "unresolved");
  const H = top + bodyH + bottom + (hasUnresolved ? 34 : 0) + 20;

  const root = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img", "aria-label": `Role lanes (role-ordered event graph, not a token trace) for ${a.symbol}` });
  root.style.minWidth = "700px";
  const defs = svg("defs", {}, root);
  hatch(defs, "hatch-lanes");

  for (const l of lanes) {
    const x = laneX[l] + nodeW / 2;
    text(root, x, 18, { source: "Source", holder: "Other addresses", intermediary: "Intermediary", issuer: "Issuer", sink: "Sink" }[l], { class: "lane-label", "text-anchor": "middle" });
    const sub = { source: "mint convention", holder: "default role", intermediary: "listed pools, excluded", issuer: "listed issuer addresses", sink: "burn convention" }[l];
    text(root, x, 33, sub, { class: "lane-sub", "text-anchor": "middle" });
    svg("line", { x1: x, x2: x, y1: 42, y2: H - 10, class: "lane-rule", "stroke-dasharray": "2 4" }, root);
  }

  // Edge widths: linear in volume, so equal widths mean equal volume.
  const maxAmount = Math.max(...graph.edges.map((e) => e.amount), 1);
  const width = (v) => Math.max(1.6, (v / maxAmount) * (graph.aggregate ? 34 : 18));
  const laneIndex = Object.fromEntries(lanes.map((l, i) => [l, i]));

  // Ports: spread each node's outgoing and incoming edges along its height, in
  // the vertical order of the other end, so the fan does not cross itself.
  const ports = {};
  const key = (e) => `${e.source}|${e.target}|${e.category}`;
  const centre = (id) => layout[id].y + layout[id].h / 2;
  for (const id of Object.keys(layout)) {
    const out = graph.edges.filter((e) => e.source === id && layout[e.target]).sort((p, q) => centre(p.target) - centre(q.target));
    const inn = graph.edges.filter((e) => e.target === id && layout[e.source]).sort((p, q) => centre(p.source) - centre(q.source));
    const place = (list, side) => {
      const { y, h } = layout[id];
      list.forEach((e, i) => {
        const t = list.length === 1 ? 0.5 : 0.15 + (0.7 * i) / (list.length - 1);
        ports[`${key(e)}|${side}`] = y + h * t;
      });
    };
    place(out, "out");
    place(inn, "in");
  }

  const edgeLayer = svg("g", {}, root);
  const arrowLayer = svg("g", {}, root);
  const nodeLayer = svg("g", {}, root);
  const edgeNodes = [];
  const floorY = top + bodyH + 30;

  if (graph.aggregate) {
    // Panel rows have category totals but no endpoints. Draw each total as a bar
    // at the lane whose rule defines it, never as an edge between addresses.
    text(root, W / 2, top - 6, "MONTHLY AGGREGATES ONLY · endpoints not observed · no address-to-address edges", { class: "lane-sub", "text-anchor": "middle", "font-weight": 700 });
    const anchor = { creation: "source:zero", destruction: "sink:zero", issuer_linked: "issuers", residual: "holders", unresolved: "sink:zero" };
    const barMax = 150;
    let unresolvedY = null;
    for (const e of graph.edges) {
      const at = layout[anchor[e.category]];
      if (!at) continue;
      const w = Math.max(3, (e.amount / maxAmount) * barMax);
      const left = e.category === "destruction" || e.category === "issuer_linked" || e.category === "unresolved";
      let x0 = left ? at.x - 10 - w : at.x + nodeW + 10;
      let y0 = at.y + at.h / 2 - 9;
      if (e.category === "unresolved") { y0 = at.y + at.h + 18; unresolvedY = y0; }
      const g = svg("g", {}, edgeLayer);
      svg("rect", { x: x0, y: y0, width: w, height: 18, rx: 3, fill: color(e.category), "stroke-dasharray": dashFor(e.category, false), stroke: e.category === "unresolved" ? "var(--ink-2)" : "none" }, g);
      const label = `${CAT[e.category].label} ${pct(e.amount / supply)} of supply`;
      text(g, left ? x0 - 6 : x0 + w + 6, y0 + 13, label, { class: "node-sub", "text-anchor": left ? "end" : "start", "paint-order": "stroke", stroke: "var(--surface)", "stroke-width": 4 });
      if (removed.has(e.category) || state.hidden.has(e.category)) g.classList.add("faded");
      hover(g, () => `<b>${esc(CAT[e.category].label)}</b>` + tipRow("Rule", CAT[e.category].rule, e.category) + tipRow("Volume", amt(e.amount)) + tipRow("Share of supply", pct(e.amount / supply)) + tipRow("Transfers", num(e.count)) + tipRow("Endpoints", "not observed in monthly data"));
    }
    void unresolvedY;
  }
  for (const e of graph.aggregate ? [] : graph.edges) {
    if (!layout[e.source] || !layout[e.target]) continue;
    const s = layout[e.source], t = layout[e.target];
    const w = width(e.amount);
    const y1 = ports[`${key(e)}|out`], y2 = ports[`${key(e)}|in`];
    const ls = laneIndex[s.n.role], lt = laneIndex[t.n.role];
    let d;
    if (e.category === "unresolved" && s.n.role === "source" && t.n.role === "sink") {
      const x1 = s.x + nodeW / 2, x2 = t.x + nodeW / 2;
      d = `M${x1},${s.y + s.h} C${x1},${floorY} ${x1 + 60},${floorY} ${(x1 + x2) / 2},${floorY} S${x2},${floorY} ${x2},${t.y + t.h}`;
    } else if (e.source === e.target) {
      const x = s.x + nodeW, ya = s.y + s.h * 0.3, yb = s.y + s.h * 0.7, bulge = 70;
      d = `M${x},${ya} C${x + bulge},${ya - 20} ${x + bulge},${yb + 20} ${x},${yb}`;
    } else if (ls === lt) {
      const x = s.x + nodeW;
      const bulge = 26 + Math.min(110, Math.abs(y2 - y1) * 0.35);
      d = `M${x},${y1} C${x + bulge},${y1} ${x + bulge},${y2} ${x},${y2}`;
    } else if (ls < lt) {
      const x1 = s.x + nodeW, x2 = t.x, mx = (x1 + x2) / 2;
      d = `M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}`;
    } else {
      // Backward flow, such as a withdrawal from a pool: leave from the left and
      // bow upward, so it never lies on top of the deposit it reverses.
      const x1 = s.x, x2 = t.x + nodeW, mx = (x1 + x2) / 2, lift = 26;
      d = `M${x1},${y1} C${mx},${y1 - lift} ${mx},${y2 - lift} ${x2},${y2}`;
    }
    const g = svg("g", {}, edgeLayer);
    svg("path", { d, class: "edge-halo", "stroke-width": w + 3 }, g);
    const path = svg("path", {
      d, class: "edge", stroke: color(e.category), "stroke-width": w,
      "stroke-opacity": graph.aggregate ? 0.75 : 0.82,
      "stroke-dasharray": dashFor(e.category, e.via_intermediary),
      "stroke-linecap": e.category === "unresolved" ? "round" : "butt",
    }, g);
    const hit = svg("path", { d, fill: "none", stroke: "transparent", "stroke-width": Math.max(w, 12) }, g);
    const faded = removed.has(e.category) || state.hidden.has(e.category);
    if (faded) g.classList.add("faded");
    edgeNodes.push({ e, g, path });
    const sLabel = s.n.label, tLabel = t.n.label;
    hover(hit, () =>
      `<b>${esc(sLabel)} → ${esc(tLabel)}</b>` +
      tipRow(CAT[e.category].label, CAT[e.category].rule, e.category) +
      tipRow("Evidence", EVIDENCE_TEXT[e.evidence] || e.evidence) +
      (e.via_intermediary ? tipRow("Note", "touches an excluded pool") : "") +
      tipRow("Volume", amt(e.amount)) +
      tipRow("Share of supply", pct(e.amount / supply)) +
      tipRow("Transfers", num(e.count)) +
      (w <= 1.6 + 1e-9 ? tipRow("Width", "drawn at the 1.6 px minimum; not to scale") : "") +
      (faded && removed.has(e.category) ? tipRow("Ladder", "removed at the selected step") : ""));
  }

  // Direction chevrons at each edge's midpoint, drawn once the paths have length.
  requestAnimationFrame(() => {
    for (const { e, g, path } of edgeNodes) {
      const L = path.getTotalLength();
      if (!L) continue;
      const p = path.getPointAtLength(L * 0.5), q = path.getPointAtLength(Math.min(L, L * 0.5 + 1));
      const angle = (Math.atan2(q.y - p.y, q.x - p.x) * 180) / Math.PI;
      const sz = Math.max(4, Math.min(8, width(e.amount) * 0.6 + 3));
      const arrow = svg("path", {
        d: `M${-sz},${-sz} L${sz * 0.6},0 L${-sz},${sz}`,
        transform: `translate(${p.x},${p.y}) rotate(${angle})`,
        fill: "none", stroke: "var(--surface)", "stroke-width": 1.8, "stroke-linejoin": "round", "stroke-linecap": "round",
        "pointer-events": "none",
      }, arrowLayer);
      if (g.classList.contains("faded")) arrow.classList.add("faded");
    }
  });

  // Nodes.
  const labelled = new Set([...byRole.holder.slice(0, 10), ...byRole.holder.filter((n) => n.drawn_for === "volume")].map((n) => n.id));
  for (const [id, { x, y, h, n }] of Object.entries(layout)) {
    const g = svg("g", { class: "node", tabindex: 0, role: "button", "aria-label": `${ROLE_TEXT[n.role]}: ${n.label}` }, nodeLayer);
    if (state.selected === id) g.classList.add("selected");
    let fill = "var(--ink-2)";
    if (n.role === "holder") fill = n.id === "other-holders" || graph.aggregate ? "var(--c-residual-soft)" : color("residual");
    if (n.role === "issuer") fill = color("issuer_linked");
    if (n.role === "source") fill = color("creation");
    if (n.role === "sink") fill = color("destruction");
    if (n.role === "intermediary") fill = "url(#hatch-lanes)";
    const mark = svg("rect", {
      x, y, width: nodeW, height: h, rx: n.role === "source" || n.role === "sink" ? 7 : 3,
      fill, class: "node-mark",
      stroke: n.role === "intermediary" ? "var(--muted)" : "var(--surface)",
      "stroke-width": n.role === "intermediary" ? 1.2 : 1.5,
    }, g);
    if (n.role === "intermediary") mark.setAttribute("stroke-dasharray", "3 2");
    svg("rect", { x: x - 6, y: y - 3, width: nodeW + 12, height: h + 6, fill: "transparent" }, g);

    const halo = { "paint-order": "stroke", stroke: "var(--surface)", "stroke-width": 4, "stroke-linejoin": "round" };
    if (n.role === "holder") {
      if (labelled.has(id) && h >= 7 || graph.aggregate || n.id === "other-holders") {
        const sub = n.drawn_for === "volume" && !(n.balance > 0) ? "closes at 0" : n.share !== null && n.share !== undefined ? pct(n.share) : "";
        const name = n.basis === "no_role_evidence" ? short(n.address) : n.label;
        text(g, x - 6, y + h / 2 + 4, `${name}${sub ? "  " + sub : ""}`, { class: "node-label", "text-anchor": "end", ...halo });
      }
    } else if (n.role === "source" || n.role === "sink") {
      const sinkSide = n.role === "sink";
      // Sink labels sit to the right of their node, clear of the issuer labels.
      if (sinkSide) text(g, x + nodeW + 8, y + h / 2 + 5, n.label, { class: "node-label", "text-anchor": "start", ...halo });
      else text(g, x + nodeW / 2, y - 8, n.label, { class: "node-label", "text-anchor": "middle", ...halo });
    } else {
      const glyph = EVIDENCE_GLYPH[n.basis] ? EVIDENCE_GLYPH[n.basis] + " " : "";
      const label = n.label.length > 40 ? n.label.slice(0, 39) + "…" : n.label;
      // Long names wrap onto two lines so neighbouring lanes' labels do not collide.
      const cut = label.length > 18 ? label.lastIndexOf(" ", Math.ceil(label.length / 2) + 3) : -1;
      const lines = cut > 0 ? [label.slice(0, cut), label.slice(cut + 1)] : [label];
      lines.forEach((ln, k) => text(g, x + nodeW / 2, y - 21 - (lines.length - 1 - k) * 19, (k === 0 ? glyph : "") + ln, { class: "node-label", "text-anchor": "middle", "font-weight": 600, ...halo }));
      const sub = n.role === "intermediary"
        ? `${n.share !== null && n.share !== undefined ? pct(n.share) + " of supply" : "share unknown"}${n.splitUnknown ? " (split assumed)" : ""}`
        : n.members ? "select for the list" : `${amt(n.volume / 2)} handled`;
      text(g, x + nodeW / 2, y - 4, sub, { class: "node-sub", "text-anchor": "middle", ...halo });
      if (n.role === "intermediary") text(g, x + nodeW / 2, y + h + 14, "beneficiaries not resolved", { class: "node-sub", "text-anchor": "middle", ...halo });
    }

    const select = () => {
      state.selected = state.selected === id ? null : id;
      renderLanes();
      renderEvidence();
    };
    g.addEventListener("click", select);
    g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); select(); } });
    hover(g, () => {
      let s = `<b>${esc(n.label)}</b><br><span style="color:var(--ink-2)">${esc(ROLE_TEXT[n.role])} · ${esc(EVIDENCE_TEXT[n.basis] || n.basis)}</span>`;
      if (n.address) s += tipRow("Address", short(n.address));
      if (n.share !== null && n.share !== undefined) s += tipRow("Share of supply", pct(n.share));
      if (n.balance !== null && n.balance !== undefined) s += tipRow("Closing balance", amt(n.balance));
      if (n.checked) s += tipRow("Registry checked", n.checked);
      if (n.source) s += `<div style="color:var(--muted);margin-top:4px">${esc(n.source)}</div>`;
      return s;
    });
  }

  // Selecting a node keeps its own edges and fades the rest.
  if (state.selected) {
    for (const { e, g } of edgeNodes) if (e.source !== state.selected && e.target !== state.selected) g.classList.add("dim");
  }

  document.getElementById("lanes-chart").replaceChildren(root);

  const foot = [];
  if (m.residual_split) {
    const r = m.residual_split;
    if (r.via_intermediary > 0) foot.push(`Residual ${amt(m.volumes.residual)}: ${amt(r.between_holders)} between default-role addresses and ${amt(r.via_intermediary)} to or from an excluded pool (dashed). A pool deposit is a residual transfer under the rules, but it is not evidence of a transfer between investors.`);
  }
  if (graph.merged) foot.push(`${graph.merged} smaller addresses are merged into one node.`);
  if (graph.aggregate && m.volumes) foot.push("Aggregate view: each bar is a monthly category total placed at the lane whose rule defines it. The panel does not say which addresses sent or received these events, so the listed issuer and pool names identify role classes, not observed counterparties.");
  if (graph.aggregate && m.label_timing === "known_only_later") foot.push("Issuer roles for this month are applied retrospectively, from a registry checked in August to October 2026.");
  foot.push("Lanes group addresses by role; they do not trace token units from left to right.");
  if (!m.volumes) foot.push("No transfer data for this month.");
  document.getElementById("lanes-foot").textContent = foot.join(" ");

  const rows = graph.edges.map((e) => {
    const s = layout[e.source]?.n, t = layout[e.target]?.n;
    return [s ? s.label : e.source, t ? t.label : e.target, CAT[e.category].label, EVIDENCE_TEXT[e.evidence] || e.evidence, amt(e.amount), num(e.count)];
  });
  document.getElementById("lanes-table").replaceChildren(html("table", { class: "data" }, [
    html("thead", {}, html("tr", {}, ["From", "To", "Category", "Evidence", "Volume", "Transfers"].map((h) => html("th", { text: h })))),
    html("tbody", {}, rows.map((r) => html("tr", {}, r.map((v) => html("td", { text: v }))))),
  ]));
}

// ---------------------------------------------------------------- evidence panel

function addressItem(i) {
  const head = html("div", {}, [html("span", { class: "glyph", "aria-hidden": "true", text: (EVIDENCE_GLYPH[i.source_type] || "") + " " }), i.label]);
  const kids = [head, html("div", { class: "addr", style: "color:var(--muted)", text: short(i.address) }),
    html("div", { style: "color:var(--ink-2);font-size:12px", text: `${EVIDENCE_TEXT[i.source_type] || i.source_type}: ${i.source}` })];
  const facts = [VERIFY_TEXT[i.verification_status] || i.verification_status, i.accessed_at ? `checked ${i.accessed_at}` : null, i.valid_to ? `deprecated ${i.valid_to}` : null].filter(Boolean).join(" · ");
  if (facts) kids.push(html("div", { style: "color:var(--muted);font-size:12px", text: facts }));
  const links = [];
  if (i.source_url) links.push(html("a", { href: i.source_url, rel: "noopener", target: "_blank", style: "font-size:12px;margin-right:8px", text: "source" }));
  if (i.archived_url) links.push(html("a", { href: i.archived_url, rel: "noopener", target: "_blank", style: "font-size:12px", text: "archive" }));
  if (links.length) kids.push(html("div", {}, links));
  return html("li", {}, kids);
}

// Share of the month's recorded volume by evidence basis, in neutral ink: the
// strength of evidence is not a category, so it never borrows a category hue.
function evidenceVolume(m) {
  const order = ["chain_convention", "official_issuer", "official_issuer_deprecated", "official_issuer_archived", "explorer_label", "not_known", "mixed", "scenario_defined", "documented_address", "default_exclusion", "rule_conflict"];
  const total = Object.values(m.evidence_volume).reduce((s, v) => s + v, 0) || 1;
  const rows = order.filter((k) => m.evidence_volume[k] > 0).map((k) => {
    const share = m.evidence_volume[k] / total;
    return html("li", { class: "evbar" }, [
      html("span", { text: EVIDENCE_TEXT[k] || k }),
      html("span", { class: "evbar-track" }, html("span", { class: "evbar-fill", style: `width:${Math.max(1, share * 100).toFixed(1)}%` })),
      html("span", { class: "evbar-v", text: pct(share) }),
    ]);
  });
  return [html("h5", { text: "Recorded volume by evidence" }), html("ul", { class: "evbars" }, rows)];
}

function renderEvidence() {
  const a = state.asset, m = current();
  const panel = document.getElementById("evidence");
  const graph = graphOf(a, m);
  const node = state.selected ? graph.nodes.find((n) => n.id === state.selected) : null;
  const parts = [];

  if (node) {
    parts.push(html("h5", { text: ROLE_TEXT[node.role] }));
    parts.push(html("div", { style: "font-weight:600;font-size:15px;margin-bottom:6px", text: node.label }));
    const dl = html("dl");
    const add = (k, v, cls) => { dl.append(html("dt", { text: k }), html("dd", { text: v, class: cls })); };
    add("Evidence", EVIDENCE_TEXT[node.basis] || node.basis);
    if (node.source) add("Source", node.source);
    if (node.source_url) add("Source link", node.source_url, "addr");
    if (node.checked) add("Registry checked", `${node.checked}; the role is applied to every month shown (no validity dates)`);
    if (node.address) add("Address", node.address, "addr");
    if (node.share !== null && node.share !== undefined) add("Share of supply", pct(node.share));
    if (node.balance !== null && node.balance !== undefined) add("Closing balance", amt(node.balance));
    parts.push(dl);
    if (node.role === "intermediary") parts.push(html("p", { text: "Excluded from the retained address population. It holds tokens for depositors whom this transfer data does not resolve, so the coverage view draws it as a container whose beneficiaries are not resolved in this data." }));
    if (node.members) {
      parts.push(html("h5", { text: "Listed issuer addresses" }));
      parts.push(html("ul", {}, node.members.map(addressItem)));
    }
    const flows = {};
    for (const e of graph.edges) {
      if (e.source !== node.id && e.target !== node.id) continue;
      const dir = e.source === e.target ? "within" : e.source === node.id ? "out" : "in";
      const k = `${e.category}|${dir}`;
      flows[k] = (flows[k] || 0) + e.amount;
    }
    if (Object.keys(flows).length) {
      parts.push(html("h5", { text: "Flows this month" }));
      parts.push(html("ul", {}, Object.entries(flows).map(([k, v]) => {
        const [c, dir] = k.split("|");
        return html("li", { style: "display:flex;align-items:center;gap:8px" }, [swatch(c, { width: 18 }), html("span", { style: "flex:1", text: `${CAT[c].label} ${dir}` }), html("span", { style: "font-variant-numeric:tabular-nums", text: amt(v) })]);
      })));
    }
    const back = html("button", { type: "button", class: "ghost", style: "margin-top:10px", text: "Back to the asset's evidence" });
    back.addEventListener("click", () => { state.selected = null; renderLanes(); renderEvidence(); });
    parts.push(back);
  } else {
    parts.push(html("h5", { text: "Rules (classifier precedence: unresolved, creation, destruction, issuer-linked, then residual)" }));
    parts.push(html("ul", {}, ["creation", "destruction", "issuer_linked", "unresolved", "residual"].map((c) =>
      html("li", { style: "display:grid;grid-template-columns:22px 1fr;gap:2px 8px;align-items:center" }, [
        swatch(c, { width: 20 }),
        html("span", {}, [html("b", { text: CAT[c].label }), " ", html("span", { class: "basis", text: EVIDENCE_TEXT[CAT[c].evidence] })]),
        html("span"), html("span", { style: "color:var(--ink-2);font-size:12px", text: CAT[c].rule }),
      ]))));
    const ev = a.evidence;
    if (m.evidence_volume && m.v_all > 0) parts.push(...evidenceVolume(m));
    parts.push(html("h5", { text: `Issuer addresses (${ev.issuers.length})` }));
    parts.push(ev.issuers.length
      ? html("ul", {}, ev.issuers.map(addressItem))
      : html("p", { text: "None listed, so no transfer is issuer-linked." }));
    parts.push(html("h5", { text: `Excluded contracts (${ev.intermediaries.length})` }));
    parts.push(ev.intermediaries.length
      ? html("ul", {}, ev.intermediaries.map(addressItem))
      : html("p", { text: "None: every non-boundary address is retained." }));
    if (ev.conflicts && ev.conflicts.length) parts.push(html("p", { class: "basis", text: `Role conflict: ${ev.conflicts.map(short).join(", ")} is listed as both issuer and pool; it is treated as an issuer, as the classifier does.` }));
    const checked = [...ev.issuers, ...ev.intermediaries].map((i) => i.checked).find(Boolean);
    if (checked) parts.push(html("p", { style: "color:var(--ink-2);font-size:12px", text: `The registry was checked ${checked}. Its roles carry no validity dates, so every month shown uses them; earlier months may be labelled with knowledge from later.` }));
    if (ev.notes) {
      parts.push(html("h5", { text: "Notes" }));
      parts.push(html("p", { text: ev.notes }));
    }
    parts.push(html("p", { style: "color:var(--muted);font-size:12px;margin-top:10px", text: `From ${ev.origin || "rwa-liquidity known_addresses.toml"}.` }));
  }
  panel.replaceChildren(...parts);
}

// ---------------------------------------------------------------- ladder

function renderLadder() {
  const m = current();
  const target = document.getElementById("ladder-chart");
  const foot = document.getElementById("ladder-foot");
  if (!m.ladder || !m.ladder.length || !(m.t_all > 0)) {
    target.replaceChildren(html("p", { class: "lede", text: m.volumes ? "No transfers this month, so there is nothing to decompose." : "Not measured this month." }));
    foot.textContent = "";
    document.getElementById("ladder-table").replaceChildren();
    return;
  }
  const supply = m.supply;
  const share = Object.fromEntries(STACK.map((c) => [c, (m.volumes[c] || 0) / supply]));
  const rows = [{ step: "all", label: "All transfers", remaining: m.t_all }];
  for (const r of m.ladder.slice(1)) rows.push({ step: r.step, label: `− ${CAT[r.step].label}`, removed: r.removed, remaining: r.remaining });
  rows.push({ step: "residual", label: "Residual", remaining: m.t_res });

  const W = 520, left = 150, right = 70, rowH = 34, top = 22;
  const H = top + rows.length * rowH + 22;
  const x = (v) => left + (v / m.t_all) * (W - left - right);
  const root = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img", "aria-label": "Category-ablation ladder" });

  const axis = svg("g", { class: "axis" }, root);
  const ticks = niceTicks(m.t_all, 4);
  for (const t of ticks) {
    svg("line", { x1: x(t), x2: x(t), y1: top - 4, y2: H - 20, class: "gridline" }, axis);
    text(axis, x(t), H - 6, pct(t), { "text-anchor": "middle" });
  }
  text(axis, left, top - 8, "turnover, share of closing supply", { "text-anchor": "start" });

  rows.forEach((r, i) => {
    const y = top + i * rowH + 6, h = rowH - 12;
    const g = svg("g", { class: "node", tabindex: 0, role: "button", "aria-label": `${r.label}: ${pct(r.remaining)}` }, root);
    const isActive = i === (state.step === 4 ? rows.length - 1 : state.step);
    svg("rect", { x: 0, y: y - 5, width: W, height: rowH - 2, rx: 6, fill: isActive ? "var(--surface-2)" : "transparent" }, g);
    text(g, 8, y + h / 2 + 4, r.label, { class: "node-label", "font-weight": r.step === "all" || r.step === "residual" ? 600 : 400 });

    if (r.step === "all") {
      let x0 = 0;
      for (const c of STACK) {
        if (share[c] <= 0) continue;
        const w = Math.max(1, x(x0 + share[c]) - x(x0) - 2);
        const seg = svg("rect", { x: x(x0) + (x0 > 0 ? 1 : 0), y, width: w, height: h, fill: color(c), rx: 2 }, g);
        hover(seg, `<b>${CAT[c].label}</b>` + tipRow("Turnover", pct(share[c]), c) + tipRow("Volume", amt(m.volumes[c])));
        x0 += share[c];
      }
      text(g, x(m.t_all) + 6, y + h / 2 + 4, pct(m.t_all), { class: "value-label" });
    } else if (r.step === "residual") {
      if (m.t_res > 0) svg("rect", { x: x(0), y, width: Math.max(2, x(m.t_res) - x(0)), height: h, fill: color("residual"), rx: 2 }, g);
      text(g, x(m.t_res) + 6, y + h / 2 + 4, pct(m.t_res), { class: "value-label", "font-weight": 600 });
    } else {
      svg("rect", { x: x(0), y: y + h / 2 - 1, width: Math.max(0, x(r.remaining) - x(0)), height: 2, fill: "var(--axis)" }, g);
      if (r.removed > 0) {
        const w = Math.max(2, x(r.remaining + r.removed) - x(r.remaining));
        svg("rect", { x: x(r.remaining), y, width: w, height: h, fill: color(r.step), rx: 2, "fill-opacity": 0.9 }, g);
      }
      text(g, x(r.remaining + (r.removed || 0)) + 6, y + h / 2 + 4, r.removed > 0 ? (r.removed < 1e-4 ? "under 0.01%" : `−${pct(r.removed)}`) : "none", { class: "value-sub" });
    }
    const go = () => {
      const next = i === rows.length - 1 ? 4 : Math.min(i, 4);
      state.step = state.step === next ? 0 : next;
      renderLadder();
      renderLanes();
    };
    g.addEventListener("click", go);
    g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } });
  });
  target.replaceChildren(root, ...alternativesBlock(m));

  const removedSteps = state.bundle.meta.ladder_order.slice(0, state.step).map((c) => CAT[c].label.toLowerCase());
  foot.textContent = `F = ${factor(m.f)}: recorded turnover is ${m.f ? m.f.toFixed(1) : "n/a"} times residual turnover, and X = ${pct(m.x)} of recorded volume is claimed by a rule.` +
    (state.step ? ` The lanes now fade ${removedSteps.join(", ")}.` : "");

  document.getElementById("ladder-table").replaceChildren(html("table", { class: "data" }, [
    html("thead", {}, html("tr", {}, ["Step", "Removed", "Remaining turnover"].map((h) => html("th", { text: h })))),
    html("tbody", {}, rows.map((r) => html("tr", {}, [r.label, r.removed !== undefined ? pct(r.removed) : "", pct(r.remaining)].map((v) => html("td", { text: v }))))),
  ]));
}

// Event-level months carry two residual definitions that are not pipeline
// rules. They are listed beside the ladder so the reader sees how much the
// residual turnover depends on the choice, never as a replacement for it.
function alternativesBlock(m) {
  const alt = m.alternatives;
  if (!alt) return [];
  const rows = [
    ["Pipeline residual (the rules above)", alt.pipeline, ""],
    ["Also drop transfers touching a listed pool", alt.pool_flows_excluded, "not a pipeline rule"],
    ["Issuer list limited to the issuer's published list", alt.official_issuers_only, "not a pipeline rule"],
    ["No issuer roles at all (drops every retrospectively assigned issuer label)", alt.no_issuer_roles, "not a pipeline rule; bound computable from monthly totals"],
  ].filter((r) => r[1] !== null && r[1] !== undefined);
  return [html("div", { class: "alts" }, [
    html("h5", { text: "Residual turnover under other definitions" }),
    html("ul", {}, rows.map(([k, v, flag]) => html("li", {}, [html("span", { text: k }), html("span", { class: "evbar-v", text: pct(v) }), flag ? html("span", { class: "basis", text: flag }) : null]))),
  ])];
}

function niceTicks(max, count) {
  if (!(max > 0)) return [0];
  const raw = max / count;
  const mag = Math.pow(10, Math.floor(Math.log10(raw)));
  const step = [1, 2, 2.5, 5, 10].map((s) => s * mag).find((s) => s >= raw);
  const out = [];
  for (let v = 0; v <= max + 1e-12; v += step) out.push(+v.toPrecision(12));
  return out;
}

// ---------------------------------------------------------------- coverage

function renderCoverage() {
  const m = current();
  const o = m.ownership;
  const target = document.getElementById("coverage-chart");
  const foot = document.getElementById("coverage-foot");
  if (!o) {
    target.replaceChildren(html("p", { class: "lede", text: m.reconciled === false ? "Withheld: the transfer ledger does not reconcile with totalSupply(), so balances are not trusted." : "No address-balance distribution for this month." }));
    foot.textContent = "";
    document.getElementById("coverage-table").replaceChildren();
    return;
  }
  const W = 600, left = 8, right = 8;
  const H = 282;
  const root = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img", "aria-label": "Ownership coverage" });
  const defs = svg("defs", {}, root);
  hatch(defs, "hatch-cov");
  const x = (v) => left + v * (W - left - right);

  // Supply bar.
  const barY = 26, barH = 30;
  text(root, left, 16, "closing supply = 100%", { class: "lane-sub" });
  let x0 = 0;
  const parts = o.parts || [];
  const groups = { intermediary: 0, top: 0, rest: 0 };
  for (const p of parts) {
    const s = p.share || 0;
    groups[p.kind] += s;
    if (s <= 0) continue;
    const w = Math.max(1, x(x0 + s) - x(x0) - 2);
    const fill = p.kind === "intermediary" ? "url(#hatch-cov)" : p.kind === "top" ? color("residual") : "var(--c-residual-soft)";
    const rect = svg("rect", { x: x(x0) + 1, y: barY, width: w, height: barH, fill, rx: 3, stroke: p.kind === "intermediary" ? "var(--muted)" : "none", "stroke-dasharray": p.kind === "intermediary" ? "3 2" : null }, root);
    const label = p.kind === "intermediary" ? `${p.label} (excluded)` : p.kind === "top" ? (p.rank ? `Retained address #${p.rank}` : "Ten largest retained addresses") : `${p.holders ? num(p.holders) + " other" : "Other"} retained addresses`;
    hover(rect, `<b>${esc(label)}</b>` + tipRow("Share of supply", pct(s)) + (p.address ? tipRow("Address", short(p.address)) : "") + (p.kind === "intermediary" ? `<div style="color:var(--muted);margin-top:4px">Beneficiaries not resolved in this data${o.pool_split_unknown ? "; split between pools assumed equal" : ""}</div>` : ""));
    x0 += s;
  }
  // Labels under the bar.
  const marks = [
    ["Pools (excluded)", groups.intermediary, "url(#hatch-cov)"],
    ["Top 10 retained", groups.top, color("residual")],
    ["Other retained", groups.rest, "var(--c-residual-soft)"],
  ].filter((g) => g[1] > 0);
  let lx = left;
  for (const [label, value, fill] of marks) {
    svg("rect", { x: lx, y: barY + barH + 12, width: 10, height: 10, rx: 2, fill, stroke: fill.startsWith("url") ? "var(--muted)" : "none" }, root);
    text(root, lx + 15, barY + barH + 21, `${label} ${pct(value)}`, { class: "value-sub" });
    lx += 150; // replaced by measured widths in fixLegendSpacing
  }
  // Coverage bracket.
  const C = o.coverage;
  const by = barY + barH + 34;
  const cx0 = x(groups.intermediary), cx1 = x(groups.intermediary + C);
  svg("path", { d: `M${cx0 + 1},${by} v6 H${cx1 - 1} v-6`, fill: "none", stroke: "var(--ink-2)", "stroke-width": 1.2 }, root);
  text(root, (cx0 + cx1) / 2, by + 20, `coverage C = ${pct(C)} · C² = ${(C * C).toFixed(3)}`, { class: "value-label", "text-anchor": "middle", "font-weight": 600 });

  // Concentration strips: full supply, retained, conditional on retained.
  const strip = (y, title, values, max, fmt) => {
    text(root, left, y - 36, title, { class: "lane-sub" });
    const sx = (v) => left + 14 + (v / max) * (W - left - right - 32);
    svg("line", { x1: sx(0), x2: sx(max), y1: y, y2: y, stroke: "var(--axis)", "stroke-width": 1 }, root);
    for (const t of niceTicks(max, 4)) {
      svg("line", { x1: sx(t), x2: sx(t), y1: y - 3, y2: y + 3, stroke: "var(--axis)" }, root);
      text(root, sx(t), y + 15, fmt(t), { class: "lane-sub", "text-anchor": "middle" });
    }
    for (const [name, v, style] of values) {
      if (v === null || v === undefined) continue;
      const px = sx(v);
      svg("circle", { cx: px, cy: y, r: 6, ...style, "stroke-width": 2 }, root);
      const anchor = px > W - 80 ? "end" : px < 60 ? "start" : "middle";
      text(root, px, y - 10, `${name} ${fmt(v)}`, { class: "value-sub", "text-anchor": anchor, "paint-order": "stroke", stroke: "var(--surface)", "stroke-width": 3 });
    }
  };
  // Below the 50% floor the conditional figures are not withheld but drawn as
  // a dotted, flagged marker: the floor is a reporting convention, not a law.
  const low = !o.assessable && o.h_cond_low_coverage !== undefined && o.h_cond_low_coverage !== null;
  const hCond = o.assessable ? o.h_cond : low ? o.h_cond_low_coverage : null;
  const kCond = o.assessable ? o.k_cond : low ? o.k_cond_low_coverage : null;
  const condName = low ? "conditional, derived (low C)" : "conditional";
  const hmax = Math.max(o.h_all || 0, hCond || 0, o.h_ret || 0) * 1.15 || 1;
  const pool = { fill: "var(--surface)", stroke: "var(--c-total)" };
  const ret = { fill: color("residual"), stroke: "var(--surface)" };
  const cond = { fill: "var(--surface)", stroke: color("residual"), ...(low ? { "stroke-dasharray": "2 2" } : {}) };
  // Ascending order, so separateStripLabels lifts the later of two close labels.
  const spreadLabels = (vals) => vals.filter((v) => v[1] !== null && v[1] !== undefined).sort((p, q) => p[1] - q[1]);
  strip(178, "Address-level HHI (0 to 10,000; linear axis)", spreadLabels([["all-address", o.h_all, pool], ["retained", o.h_ret, ret], [condName, hCond, cond]]), hmax, (v) => num(v));
  strip(256, "Top-10 address share", spreadLabels([["all-address", o.k_all, pool], ["retained", o.k_ret, ret], [condName, kCond, cond]]), 1, (v) => pct(v));
  target.replaceChildren(root);
  fixLegendSpacing(root);
  separateStripLabels(root);

  foot.textContent = o.assessable
    ? `Identity: HHI_ret ${num(o.h_ret, 1)} = C² ${(C * C).toFixed(3)} × HHI_cond ${num(o.h_cond, 1)}; the ratio HHI_ret / HHI_cond is C², while the gap between the markers is HHI_cond × (1 − C²). These are address balances, not beneficial owners: one investor may use many addresses, and a pool holds for many. A falling all-address figure can come from a growing pool rather than from more dispersed addresses.`
    : `Coverage C is below the 50% reporting floor, where the pipeline reports no conditional figure. The dotted marker is derived here as HHI_ret / C² (not a pipeline value) and describes a minority of supply. The floor is a convention.`;

  document.getElementById("coverage-table").replaceChildren(html("table", { class: "data" }, [
    html("thead", {}, html("tr", {}, ["Quantity", "All-address", "Retained-address", "Conditional retained-address"].map((h) => html("th", { text: h })))),
    html("tbody", {}, [
      ["HHI", num(o.h_all, 1), num(o.h_ret, 1), hCond !== null ? num(hCond, 1) + (low ? " (derived HHI_ret/C², low C)" : "") : "withheld"],
      ["Top-10 share", pct(o.k_all), pct(o.k_ret), kCond !== null ? pct(kCond) + (low ? " (derived, low C)" : "") : "withheld"],
      ["Address-balance coverage C", "", pct(C), ""],
      ["Excluded pools", "", pct(groups.intermediary), ""],
    ].map((r) => html("tr", {}, r.map((v) => html("td", { text: v }))))),
  ]));
}

function fixLegendSpacing(root) {
  // Lay the swatch labels out after the text has a measured width.
  const items = [...root.querySelectorAll("text.value-sub")].filter((t) => t.previousSibling && t.previousSibling.tagName === "rect" && +t.previousSibling.getAttribute("width") === 10);
  let lx = 8;
  for (const t of items) {
    const sw = t.previousSibling;
    sw.setAttribute("x", lx);
    t.setAttribute("x", lx + 15);
    lx += 15 + t.getComputedTextLength() + 18;
  }
}

function separateStripLabels(root) {
  // Within each strip, nudge labels that would overlap onto a second line.
  const labels = [...root.querySelectorAll("text.value-sub")].filter((t) => /^(all-address|retained|conditional) /.test(t.textContent));
  const rows = new Map();
  for (const t of labels) {
    const y = t.getAttribute("y");
    if (!rows.has(y)) rows.set(y, []);
    rows.get(y).push(t);
  }
  for (const list of rows.values()) {
    const boxes = [];
    for (const t of list) {
      let bb = t.getBBox();
      let shift = 0;
      while (boxes.some((b) => bb.x < b.x + b.width + 6 && b.x < bb.x + bb.width + 6 && Math.abs(b.y - (bb.y - shift)) < 4)) {
        shift += 13;
      }
      if (shift) t.setAttribute("y", +t.getAttribute("y") - shift);
      bb = t.getBBox();
      boxes.push(bb);
    }
  }
}

// ---------------------------------------------------------------- months

function renderMonths() {
  const a = state.asset;
  const card = document.getElementById("months-card");
  card.hidden = a.months.length < 2;
  if (card.hidden) return;
  const months = a.months;
  const W = 940, left = 64, right = 96, panelH = 120, gapH = 44, top = 24;
  const H = top + 3 * panelH + 2 * gapH + 28;
  const step = (W - left - right) / months.length;
  const cx = (i) => left + step * (i + 0.5);
  const root = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img", "aria-label": `Month-by-month view of ${a.symbol}` });
  root.style.minWidth = "640px";

  const panel = (i, title) => {
    const y0 = top + i * (panelH + gapH);
    text(root, left, y0 - 8, title, { class: "lane-sub", "font-weight": 600 });
    return y0;
  };

  // 1. Composition.
  let y0 = panel(0, "Share of recorded volume by category");
  const sy = (v) => y0 + panelH - v * panelH;
  for (const t of [0, 0.5, 1]) {
    svg("line", { x1: left, x2: W - right, y1: sy(t), y2: sy(t), class: "gridline" }, root);
    text(root, left - 8, sy(t) + 4, pct(t), { class: "lane-sub", "text-anchor": "end" });
  }
  const bw = Math.min(46, step * 0.62);
  months.forEach((m, i) => {
    if (!m.volumes || !(m.v_all > 0)) {
      text(root, cx(i), y0 + panelH / 2, m.volumes ? "none" : "n/a", { class: "lane-sub", "text-anchor": "middle" });
      return;
    }
    let acc = 0;
    for (const c of STACK) {
      const s = (m.volumes[c] || 0) / m.v_all;
      if (s <= 0) continue;
      const yTop = sy(acc + s), yBot = sy(acc);
      svg("rect", { x: cx(i) - bw / 2, y: yTop, width: bw, height: Math.max(0.8, yBot - yTop - (acc + s < 0.999 ? 2 : 0)), fill: color(c), rx: 2 }, root);
      acc += s;
    }
  });
  // Direct labels on the last measured bar.
  const last = [...months].reverse().find((m) => m.volumes && m.v_all > 0);
  if (last) {
    let acc = 0;
    const li = months.indexOf(last);
    let prevY = Infinity;
    for (const c of STACK) {
      const s = (last.volumes[c] || 0) / last.v_all;
      if (s <= 0.03) { acc += s; continue; }
      let y = sy(acc + s / 2) + 4;
      if (prevY - y < 12) y = prevY - 12;
      prevY = y;
      text(root, cx(li) + bw / 2 + 8, y, CAT[c].label, { class: "value-sub" });
      acc += s;
    }
  }

  // 2. Turnover, log scale, recorded and residual on one axis (same unit).
  y0 = panel(1, "Turnover, share of closing supply (log scale)");
  const vals = months.flatMap((m) => [m.t_all, m.t_res]).filter((v) => v > 0);
  const lo = Math.pow(10, Math.floor(Math.log10(Math.min(...vals, 0.01))));
  const hi = Math.pow(10, Math.ceil(Math.log10(Math.max(...vals, 0.1))));
  const ty = (v) => y0 + panelH - ((Math.log10(v) - Math.log10(lo)) / (Math.log10(hi) - Math.log10(lo))) * panelH;
  for (let e = Math.log10(lo); e <= Math.log10(hi) + 1e-9; e++) {
    const v = Math.pow(10, e);
    svg("line", { x1: left, x2: W - right, y1: ty(v), y2: ty(v), class: "gridline" }, root);
    text(root, left - 8, ty(v) + 4, pct(v).replace("<", ""), { class: "lane-sub", "text-anchor": "end" });
  }
  const line = (key, stroke, fill) => {
    let d = "";
    let pen = false;
    months.forEach((m, i) => {
      const v = m[key];
      if (!(v > 0)) { pen = false; return; }
      d += `${pen ? "L" : "M"}${cx(i)},${ty(v)}`;
      pen = true;
    });
    svg("path", { d, fill: "none", stroke, "stroke-width": 2, "stroke-linejoin": "round" }, root);
    months.forEach((m, i) => { if (m[key] > 0) svg("circle", { cx: cx(i), cy: ty(m[key]), r: 4, fill, stroke, "stroke-width": 2 }, root); });
  };
  line("t_all", "var(--c-total)", "var(--surface)");
  line("t_res", color("residual"), color("residual"));
  const lastT = [...months].reverse().find((m) => m.t_all > 0);
  if (lastT) {
    const li = months.indexOf(lastT);
    let ya = ty(lastT.t_all) + 4, yr = lastT.t_res > 0 ? ty(lastT.t_res) + 4 : null;
    if (yr !== null && Math.abs(ya - yr) < 13) yr = ya + 13;
    text(root, cx(li) + 10, ya, "recorded", { class: "value-sub" });
    if (yr !== null) text(root, cx(li) + 10, yr, "residual", { class: "value-sub", fill: "var(--ink)" });
  }

  // 3. Coverage.
  y0 = panel(2, "Address-balance coverage C");
  const covY = (v) => y0 + panelH - v * panelH;
  for (const t of [0, 0.5, 1]) {
    svg("line", { x1: left, x2: W - right, y1: covY(t), y2: covY(t), class: "gridline", "stroke-dasharray": t === 0.5 ? "4 3" : null }, root);
    text(root, left - 8, covY(t) + 4, pct(t), { class: "lane-sub", "text-anchor": "end" });
  }
  text(root, W - right + 10, covY(0.5) + 4, "floor", { class: "lane-sub" });
  let d = "", pen = false;
  months.forEach((m, i) => {
    const c = m.ownership ? m.ownership.coverage : null;
    if (c === null || c === undefined) { pen = false; return; }
    d += `${pen ? "L" : "M"}${cx(i)},${covY(Math.min(c, 1))}`;
    pen = true;
  });
  svg("path", { d, fill: "none", stroke: color("residual"), "stroke-width": 2 }, root);
  months.forEach((m, i) => {
    const c = m.ownership ? m.ownership.coverage : null;
    if (c === null || c === undefined) text(root, cx(i), covY(0.5) - 6, "withheld", { class: "lane-sub", "text-anchor": "middle" });
    else svg("circle", { cx: cx(i), cy: covY(Math.min(c, 1)), r: 4, fill: color("residual"), stroke: "var(--surface)", "stroke-width": 2 }, root);
  });

  // Month axis, selected-month band, and per-month hover columns.
  months.forEach((m, i) => {
    text(root, cx(i), H - 8, monthName(m.month), { class: "lane-sub", "text-anchor": "middle", "font-weight": m.month === state.month ? 700 : 400, fill: m.month === state.month ? "var(--ink)" : null });
    if (m.month === state.month) {
      const band = svg("rect", { x: cx(i) - step / 2, y: top - 4, width: step, height: H - top - 18, fill: "var(--ink)", "fill-opacity": 0.05, rx: 6 }, root);
      root.insertBefore(band, root.firstChild);
    }
    const hit = svg("rect", { x: cx(i) - step / 2, y: top - 4, width: step, height: H - top, fill: "transparent", class: "node" }, root);
    hit.addEventListener("click", () => { state.month = m.month; state.selected = null; render(); });
    hover(hit, () => {
      let s = `<b>${esc(a.symbol)} · ${esc(m.month)}</b>`;
      if (m.volumes && m.v_all > 0) for (const c of STACK.slice().reverse()) if (m.volumes[c] > 0) s += tipRow(CAT[c].label, pct(m.volumes[c] / m.v_all), c);
      s += tipRow("Recorded turnover", pct(m.t_all));
      s += tipRow("Residual turnover", pct(m.t_res));
      s += tipRow("Coverage C", m.ownership ? pct(m.ownership.coverage) : "withheld");
      return s;
    });
  });

  document.getElementById("months-chart").replaceChildren(root);
  document.getElementById("months-table").replaceChildren(html("table", { class: "data" }, [
    html("thead", {}, html("tr", {}, ["Month", "Creation", "Destruction", "Issuer-linked", "Residual", "Unresolved", "Recorded T", "Residual T", "C"].map((h) => html("th", { text: h })))),
    html("tbody", {}, months.map((m) => html("tr", {}, [
      m.month,
      ...["creation", "destruction", "issuer_linked", "residual", "unresolved"].map((c) => (m.volumes ? amt(m.volumes[c]) : "n/a")),
      pct(m.t_all), pct(m.t_res), m.ownership ? pct(m.ownership.coverage) : "withheld",
    ].map((v) => html("td", { text: v }))))),
  ]));
}

// ---------------------------------------------------------------- page

function renderFooter() {
  const meta = state.bundle.meta;
  document.getElementById("provenance").textContent =
    `Bundle generated ${meta.generated_at} by rwa-lens ${meta.rwa_lens} from rwa-liquidity ${meta.rwa_liquidity}. ${meta.units}`;
}

function render() {
  syncControls();
  renderOverview();
  renderHead();
  renderLanes();
  renderEvidence();
  renderLadder();
  renderCoverage();
  renderMonths();
  renderCheck(state.asset.symbol, state.month);
}

async function main() {
  const response = await fetch("data/bundle.json");
  if (!response.ok) throw new Error(`data/bundle.json: ${response.status}`);
  state.bundle = await response.json();
  buildControls();
  renderFooter();
  const params = new URLSearchParams(location.hash.slice(1));
  if (params.get("paper")) document.body.classList.add("paper");
  const fallback = assets().find((a) => a.symbol === "OUSG") || assets()[0];
  selectAsset(params.get("asset") || fallback.symbol, params.get("month"));
  window.addEventListener("hashchange", () => {
    const p = new URLSearchParams(location.hash.slice(1));
    if (p.get("asset") !== state.asset.symbol || p.get("month") !== state.month) selectAsset(p.get("asset"), p.get("month"));
  });
  await initVerify(() => ({ symbol: state.asset.symbol, month: state.month }));
  document.body.dataset.ready = "true";
}

main().catch((error) => {
  document.querySelector("main").prepend(html("div", { class: "notice", text: `Could not load the data bundle: ${error.message}. Run "rwa-lens build" first.` }));
  console.error(error);
});
