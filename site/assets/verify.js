// rwa-lens: "Check it yourself" and "Evidence registry".
// Both sections read only static files under data/ and recompute in the
// reader's browser. Nothing here trusts the bundle: the event files are
// re-hashed, re-classified with the published rules and re-summed with exact
// integer arithmetic, then compared with the panel row and with the pipeline's
// own category column.

const ZERO = "0x0000000000000000000000000000000000000000";
const DEAD = "0x000000000000000000000000000000000000dead";
const CATS = ["creation", "destruction", "issuer_linked", "residual", "unresolved"];
const CAT_LABEL = { creation: "Creation", destruction: "Destruction", issuer_linked: "Issuer-linked", residual: "Residual", unresolved: "Unresolved" };
const EV_LABEL = {
  official_issuer: "issuer's current page",
  official_issuer_deprecated: "issuer's page, deprecated section",
  official_issuer_archived: "archived issuer page only",
  explorer_label: "block-explorer label",
  scenario_defined: "synthetic scenario",
  not_known: "no source recorded",
};
const EV_GLYPH = { official_issuer: "●", official_issuer_deprecated: "◆", official_issuer_archived: "◐", explorer_label: "○", scenario_defined: "△", not_known: "?" };

let checks = null;
let evidence = null;

function el(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "text") node.textContent = v;
    else node.setAttribute(k, v === true ? "" : v);
  }
  for (const c of [].concat(children)) if (c !== null && c !== undefined) node.append(c);
  return node;
}

const short = (a) => (a ? `${a.slice(0, 6)}…${a.slice(-4)}` : "");
const fmt = (x, d = 2) => Number(x).toLocaleString("en-US", { maximumFractionDigits: d, minimumFractionDigits: 0 });

// Exact decimal string from a BigInt raw amount.
function toDecimalString(raw, decimals) {
  const neg = raw < 0n;
  const s = (neg ? -raw : raw).toString().padStart(decimals + 1, "0");
  const whole = s.slice(0, s.length - decimals);
  const frac = decimals ? s.slice(s.length - decimals).replace(/0+$/, "") : "";
  return (neg ? "-" : "") + whole + (frac ? "." + frac : "");
}

function relDiff(a, b) {
  const x = Number(a), y = Number(b);
  if (x === y) return 0;
  return Math.abs(x - y) / Math.max(Math.abs(x), Math.abs(y), 1e-30);
}

function parseCSV(textData) {
  const lines = textData.replace(/\r/g, "").split("\n").filter((l) => l.length);
  const head = lines[0].split(",");
  return lines.slice(1).map((line) => {
    const cells = line.split(",");
    const row = {};
    head.forEach((h, i) => (row[h] = cells[i]));
    return row;
  });
}

async function sha256Hex(buffer) {
  if (!globalThis.crypto || !crypto.subtle) return null; // only in a secure context
  const digest = await crypto.subtle.digest("SHA-256", buffer);
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

// The pipeline's precedence, written out again here on purpose.
export function classify(from, to, issuers) {
  const f = from.toLowerCase(), t = to.toLowerCase();
  const fb = f === ZERO || f === DEAD, tb = t === ZERO || t === DEAD;
  if (fb && tb) return "unresolved";
  if (fb) return "creation";
  if (tb) return "destruction";
  if (issuers.has(f) || issuers.has(t)) return "issuer_linked";
  return "residual";
}

async function recompute(entry) {
  const response = await fetch(`data/${entry.file}`);
  if (!response.ok) throw new Error(`data/${entry.file}: ${response.status}`);
  const buffer = await response.arrayBuffer();
  const hash = await sha256Hex(buffer);
  const rows = parseCSV(new TextDecoder().decode(buffer));
  const issuers = new Set(entry.issuers.map((a) => a.toLowerCase()));
  const n = Object.fromEntries(CATS.map((c) => [c, 0]));
  const v = Object.fromEntries(CATS.map((c) => [c, 0n]));
  let agree = 0;
  for (const r of rows) {
    const c = classify(r.from_address, r.to_address, issuers);
    n[c] += 1;
    v[c] += BigInt(r.raw_amount);
    if (c === r.category) agree += 1;
  }
  const vall = CATS.reduce((s, c) => s + v[c], 0n);
  return { rows, hash, n, v, vall, agree };
}

function checkRow(label, ours, published, pass, note = "") {
  return el("tr", { class: pass ? "ok" : "bad" }, [
    el("td", { text: label }),
    el("td", { class: "num", text: ours }),
    el("td", { class: "num", text: published }),
    el("td", { class: "verdict", text: pass ? "✓ match" : "✗ differs" }),
    el("td", { class: "note", text: note }),
  ]);
}

async function runCheck(entry, out) {
  out.replaceChildren(el("p", { class: "foot", text: "Downloading the event file and recomputing…" }));
  const t0 = performance.now();
  let res;
  try {
    res = await recompute(entry);
  } catch (error) {
    out.replaceChildren(el("div", { class: "notice", text: `Could not recompute: ${error.message}` }));
    return;
  }
  const ms = Math.round(performance.now() - t0);
  const p = entry.panel;
  const table = el("table", { class: "data checks" });
  table.append(el("thead", {}, el("tr", {}, ["Check", "Your browser", "Published", "", "How"].map((h) => el("th", { text: h })))));
  const body = el("tbody");
  const fileHash = checks.files[entry.file]?.sha256;
  if (res.hash) body.append(checkRow("File SHA-256", res.hash.slice(0, 16) + "…", (fileHash || "").slice(0, 16) + "…", res.hash === fileHash, "hash of the bytes you downloaded, against data/checks.json and SHA256SUMS"));
  body.append(checkRow("Events in the file", String(res.rows.length), String(p.n_all), res.rows.length === p.n_all, "every Transfer log in the month's block range"));
  body.append(checkRow("Rules replayed against the pipeline's category", `${res.agree} of ${res.rows.length}`, "all", res.agree === res.rows.length, "precedence: unresolved, creation, destruction, issuer-linked, residual"));
  for (const c of CATS) {
    const ours = toDecimalString(res.v[c], entry.decimals);
    const okN = res.n[c] === p[`n_${c}`];
    const okV = relDiff(ours, p[`v_${c}`]) < 1e-12;
    body.append(checkRow(`${CAT_LABEL[c]}: events and volume`, `${res.n[c]} · ${fmt(ours, 6)}`, `${p[`n_${c}`]} · ${fmt(p[`v_${c}`], 6)}`, okN && okV, "exact integer sum of raw amounts"));
  }
  if (res.rows.length) {
    const tall = Number(toDecimalString(res.vall, entry.decimals)) / p.supply;
    const tres = Number(toDecimalString(res.v.residual, entry.decimals)) / p.supply;
    body.append(checkRow("Recorded turnover T_all", (100 * tall).toFixed(4) + "%", (100 * p.t_all).toFixed(4) + "%", relDiff(tall, p.t_all) < 1e-9, "all volume ÷ closing supply"));
    body.append(checkRow("Residual turnover T_res", (100 * tres).toFixed(4) + "%", p.t_res === null ? "n/a" : (100 * p.t_res).toFixed(4) + "%", p.t_res === null ? res.v.residual === 0n : relDiff(tres, p.t_res) < 1e-9, "residual volume ÷ closing supply"));
  }
  table.append(body);
  const passed = body.querySelectorAll("tr.ok").length, total = body.children.length;
  const summary = el("p", { class: passed === total ? "check-summary pass" : "check-summary fail", text: `${passed} of ${total} checks match, recomputed in ${ms} ms in this browser from ${entry.file}.` });
  out.replaceChildren(summary, el("div", { class: "scroll-x" }, table), res.rows.length ? eventsTable(res.rows, entry) : el("p", { class: "foot", text: "The month has no Transfer events." }));
}

function eventsTable(rows, entry) {
  const wrap = el("details", { class: "events" });
  wrap.append(el("summary", { text: `All ${rows.length} events, each linked to its transaction on Etherscan` }));
  const filter = el("select", { "aria-label": "Filter events by category" }, [el("option", { value: "", text: "All categories" }), ...CATS.map((c) => el("option", { value: c, text: CAT_LABEL[c] }))]);
  const table = el("table", { class: "data events-table" });
  table.append(el("thead", {}, el("tr", {}, ["Time (UTC)", "Transaction", "From", "To", "Amount", "Category"].map((h) => el("th", { text: h })))));
  const body = el("tbody");
  const roles = new Map(entry.roles.map((r) => [r.address.toLowerCase(), r.label]));
  const who = (a) => {
    const x = a.toLowerCase();
    if (x === ZERO) return el("span", { class: "muted", text: "zero address" });
    const link = el("a", { href: `https://etherscan.io/address/${x}`, target: "_blank", rel: "noopener", class: "mono", text: short(x) });
    return roles.has(x) ? el("span", {}, [link, el("span", { class: "muted", text: ` ${roles.get(x)}` })]) : link;
  };
  const LIMIT = 500;
  const draw = () => {
    const shown = rows.filter((r) => !filter.value || r.category === filter.value);
    body.replaceChildren(...shown.slice(0, LIMIT).map((r) =>
      el("tr", {}, [
        el("td", { text: r.block_time.replace("T", " ").replace("Z", "") }),
        el("td", {}, el("a", { href: `https://etherscan.io/tx/${r.tx_hash}`, target: "_blank", rel: "noopener", class: "mono", text: short(r.tx_hash) })),
        el("td", {}, who(r.from_address)),
        el("td", {}, who(r.to_address)),
        el("td", { class: "num", text: fmt(r.amount, 4) }),
        el("td", { text: CAT_LABEL[r.category] || r.category }),
      ])));
    if (shown.length > LIMIT) body.append(el("tr", {}, el("td", { colspan: 6, class: "muted", text: `First ${LIMIT} of ${shown.length} shown; the CSV has all of them.` })));
  };
  filter.addEventListener("change", draw);
  draw();
  table.append(body);
  wrap.append(el("div", { class: "events-tools" }, [filter, el("a", { href: `data/${entry.file}`, download: "", text: "Download CSV" })]), el("div", { class: "scroll-x" }, table));
  return wrap;
}

export function renderCheck(symbol, month) {
  const host = document.getElementById("check-body");
  if (!host || !checks) return;
  const entry = checks.event_months.find((e) => e.symbol === symbol && e.month === month);
  if (!entry) {
    const available = checks.event_months.map((e) => `${e.symbol} ${e.month}`);
    host.replaceChildren(el("p", { class: "foot", text: `No event file is published for ${symbol} in ${month}; only monthly totals exist for it. Event files: ${available.join(", ")}.` }));
    return;
  }
  const out = el("div", { class: "check-out" });
  const button = el("button", { type: "button", class: "primary", text: `Recompute ${symbol}, ${month} in this browser` });
  button.addEventListener("click", () => runCheck(entry, out));
  host.replaceChildren(
    el("p", { class: "lede", text: `This downloads ${entry.file} (${entry.n_all} events, blocks ${entry.blocks[0].toLocaleString("en-US")} to ${entry.blocks[1].toLocaleString("en-US")}), hashes it, classifies every event again with the rules written out in assets/verify.js and the ${entry.issuers.length} issuer address${entry.issuers.length === 1 ? "" : "es"} in the evidence registry, adds the raw integer amounts exactly, and compares the result with the published panel row and with the pipeline's own category column.` }),
    button,
    out,
  );
}

// ---------------------------------------------------------------- evidence registry

function presenceStrip(versions) {
  // One mark per archived version of the page: filled when the address is in it.
  const W = 220, H = 18;
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  for (const [k, v] of Object.entries({ viewBox: `0 0 ${W} ${H}`, width: W, height: H, class: "strip", role: "img" })) svg.setAttribute(k, v);
  const t = (ts) => Date.UTC(+ts.slice(0, 4), +ts.slice(4, 6) - 1, +ts.slice(6, 8));
  const t0 = t("20240101"), t1 = t("20261201");
  svg.setAttribute("aria-label", `${versions.filter((v) => v.present).length} of ${versions.length} archived versions list this address`);
  const line = document.createElementNS(ns, "line");
  for (const [k, v] of Object.entries({ x1: 4, x2: W - 4, y1: H / 2, y2: H / 2, class: "strip-axis" })) line.setAttribute(k, v);
  svg.append(line);
  for (const v of versions) {
    const c = document.createElementNS(ns, "circle");
    const x = 4 + ((t(v.timestamp) - t0) / (t1 - t0)) * (W - 8);
    for (const [k, val] of Object.entries({ cx: x.toFixed(1), cy: H / 2, r: 3.6, class: v.present === true ? "strip-on" : v.present === false ? "strip-off" : "strip-na" })) c.setAttribute(k, val);
    const title = document.createElementNS(ns, "title");
    title.textContent = `${v.timestamp.slice(0, 4)}-${v.timestamp.slice(4, 6)}-${v.timestamp.slice(6, 8)}: ${v.present === true ? "listed" : v.present === false ? "not in the archived HTML" : "capture not readable"}`;
    c.append(title);
    svg.append(c);
  }
  return svg;
}

export function renderRegistry() {
  const host = document.getElementById("registry-body");
  if (!host || !evidence) return;
  const select = el("select", { "aria-label": "Filter by asset" }, [el("option", { value: "", text: "All assets" }), ...[...new Set(evidence.roles.map((r) => r.token_symbol))].sort().map((s) => el("option", { value: s, text: s }))]);
  const table = el("table", { class: "data registry" });
  table.append(el("thead", {}, el("tr", {}, ["Asset", "Address", "Role", "Label", "Evidence", "Source", "Archived versions, 2024 to 2026", "Last checked"].map((h) => el("th", { text: h })))));
  const body = el("tbody");
  const draw = () => {
    body.replaceChildren(...evidence.roles.filter((r) => !select.value || r.token_symbol === select.value).map((r) => {
      const src = r.primary_url && r.primary_url !== "unknown" ? el("a", { href: r.primary_url, target: "_blank", rel: "noopener", text: new URL(r.primary_url).hostname }) : el("span", { class: "muted", text: "none" });
      const arch = r.archived_url && r.archived_url !== "unknown" ? el("a", { href: r.archived_url, target: "_blank", rel: "noopener", text: "archived copy" }) : null;
      const versions = r.web_history?.versions || [];
      const strip = versions.length ? el("div", { class: "strip-cell" }, [presenceStrip(versions), el("span", { class: "muted", text: r.web_history.summary })]) : el("span", { class: "muted", text: r.web_history?.summary || "no issuer page" });
      return el("tr", {}, [
        el("td", { text: r.token_symbol }),
        el("td", {}, el("a", { href: `https://etherscan.io/address/${r.role_address}`, target: "_blank", rel: "noopener", class: "mono", text: short(r.role_address) })),
        el("td", { text: r.claimed_role === "intermediary" ? "pool" : r.claimed_role }),
        el("td", { text: r.label }),
        el("td", {}, [el("span", { class: "glyph", text: (EV_GLYPH[r.evidence_type] || "") + " " }), EV_LABEL[r.evidence_type] || r.evidence_type]),
        el("td", {}, [src, arch ? el("br") : null, arch]),
        el("td", {}, strip),
        el("td", { text: r.last_checked || r.accessed_at }),
      ]);
    }));
  };
  select.addEventListener("change", draw);
  draw();
  table.append(body);
  host.replaceChildren(
    el("div", { class: "events-tools" }, [select, el("a", { href: "data/evidence.json", download: "", text: "Download registry (JSON)" }), el("a", { href: "data/address_evidence.csv", download: "", text: "CSV" })]),
    el("div", { class: "scroll-x" }, table),
    el("p", { class: "foot", text: evidence.note || "" }),
  );
}

export async function initVerify(getSelection) {
  try {
    const [c, e] = await Promise.all([fetch("data/checks.json"), fetch("data/evidence.json")]);
    if (c.ok) checks = await c.json();
    if (e.ok) evidence = await e.json();
  } catch (error) {
    console.error(error);
  }
  renderRegistry();
  const sel = getSelection();
  renderCheck(sel.symbol, sel.month);
}
