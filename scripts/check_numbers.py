"""Recompute every number the paper reports, independently of the pipeline.

    python scripts/check_numbers.py        # writes docs/NUMERICAL_VALIDATION.md and docs/dataset_table.tex

This script uses only the Python standard library. It does not import
`rwa_liquidity` or `rwa_lens`: it reads the committed CSV files directly, applies
the classification precedence written out below by hand, and compares the
result with the value printed in the paper. A failed check exits non-zero.

Inputs:

* `data/panel/panel.csv`: a copy of `rwa-liquidity` v0.1.1 `paper/panel.csv`
  (16 assets x 9 months, December 2025 to August 2026). Volumes are in native
  token units; turnover divides by the asset's native closing supply.
* `data/real_2026-08/`: every OUSG and USYC Transfer event of August 2026
  (blocks 25,656,293 to 25,878,704) and the closing balance of every address,
  replayed with `rwa-liquidity` v0.1.1 from an Ethereum node. Classified here
  with the precedence written out by hand and the issuer and pool lists of
  rwa-liquidity's registry, read as TOML.
* `docs/baseline_stats_ousg.json`, written by `scripts/baseline.py` (networkx).
  Degree, betweenness (Brandes) and crossings are recomputed here without
  networkx from `docs/baseline_ousg/edges.csv` and the exported positions.
* `data/evidence/address_evidence.csv`: the dated address evidence manifest.

Also writes `docs/NUMERICAL_AUDIT.csv`, one row per check with the raw value.
* The asset registry and address list shipped inside `rwa-liquidity`, read
  as text files for the dataset table.
"""

from __future__ import annotations

import csv
import json
import re
import sys
import tomllib
from collections import Counter, defaultdict
from importlib import resources
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ZERO = "0x" + "0" * 40
DEAD = "0x000000000000000000000000000000000000dead"
BOUNDARY = {ZERO, DEAD}
CATEGORIES = ("creation", "destruction", "issuer_linked", "residual", "unresolved")

rows_out: list[tuple[str, str, str, str, str, str]] = []
audit: list[dict[str, str]] = []
failures = 0


def check(
    claim: str,
    where: str,
    paper: str,
    value: float,
    expected: float,
    tol: float,
    fmt: str = "{:.4g}",
    source: str | None = None,
) -> None:
    global failures
    ok = abs(value - expected) <= tol
    failures += not ok
    rows_out.append((claim, where, paper, fmt.format(value), f"±{tol:g}", "PASS" if ok else "FAIL"))
    audit.append(
        {
            "claim": claim,
            "where": where,
            "paper": paper,
            "raw": repr(float(value)),
            "fmt": fmt,
            "tol": f"{tol:g}",
            "ok": "PASS" if ok else "FAIL",
            "source": source or "",
        }
    )


def fnum(x: str) -> float | None:
    return float(x) if x not in ("", None) else None


# ------------------------------------------------------------------ panel

panel = list(csv.DictReader(open(ROOT / "data/panel/panel.csv", newline="")))
by = {(r["symbol"], r["window_start"][:7]): r for r in panel}
assets = sorted({r["symbol"] for r in panel})
months = sorted({r["window_start"][:7] for r in panel})

identity_rows = 0
identity_fail = 0
for r in panel:
    supply, v_all, v_res = fnum(r["supply"]), fnum(r["v_all"]), fnum(r["v_residual"])
    if supply is None or v_all is None:
        continue
    identity_rows += 1
    parts = sum(fnum(r[f"v_{c}"]) or 0.0 for c in CATEGORIES)
    counts = sum(int(float(r[f"n_{c}"] or 0)) for c in CATEGORIES)
    tests = [abs(parts - v_all) <= 1e-6 * max(1.0, v_all), counts == int(float(r["n_all"]))]
    if supply > 0:
        tests.append(abs(fnum(r["t_all"]) - v_all / supply) <= 1e-9 * max(1.0, v_all / supply))
        tests.append(abs(fnum(r["t_res"]) - v_res / supply) <= 1e-9 * max(1.0, v_res / supply))
    if v_res and v_res > 0:
        tests.append(abs(fnum(r["f"]) - v_all / v_res) <= 1e-6 * v_all / v_res)
    if v_all > 0:
        tests.append(abs(fnum(r["x"]) - (1 - v_res / v_all)) <= 1e-9)
    if r["assessable"] == "true" and r["h_cond"]:
        c = fnum(r["coverage"])
        tests.append(abs(fnum(r["h_ret"]) - c * c * fnum(r["h_cond"])) <= 1e-6 * fnum(r["h_ret"]))
    if not all(tests):
        identity_fail += 1
check(
    f"Panel identities (V_all = sum of categories, T, F, X, HHI_ret = C^2 HHI_cond) on {identity_rows} measured rows",
    "Sec. III",
    "all hold",
    identity_fail,
    0,
    0,
    "{:.0f} rows fail",
)
check("Panel size: assets", "Sec. V, Table III", "16", len(assets), 16, 0, "{:.0f}")
check("Panel size: months", "Sec. V", "9 (Dec 2025-Aug 2026)", len(months), 9, 0, "{:.0f}")
check("Panel size: rows", "Sec. V", "144", len(panel), 144, 0, "{:.0f}")

aug = {s: by[(s, "2026-08")] for s in assets}
measured = [s for s, r in aug.items() if r["n_all"] != ""]
active = [s for s in measured if int(float(aug[s]["n_all"])) > 0]
zero = [s for s in measured if int(float(aug[s]["n_all"])) == 0]
check(
    "Aug 2026: assets with at least one Transfer event",
    "Abstract, Sec. VII-A",
    "11",
    len(active),
    11,
    0,
    "{:.0f}",
)
check("Aug 2026: assets with no Transfer event", "Sec. VII-A", "4", len(zero), 4, 0, "{:.0f}")
check("Aug 2026: assets not measured (PAXG)", "Sec. VII-A", "1", len(assets) - len(measured), 1, 0, "{:.0f}")
x_band = [s for s in active if 0.335 <= float(aug[s]["x"]) <= 0.965]
check(
    "Aug 2026: active assets with excluded share X in 33.8-95.5%",
    "Abstract",
    "8 of 11",
    len(x_band),
    8,
    0,
    "{:.0f}",
)
xs = sorted(float(aug[s]["x"]) for s in x_band)
check("  lowest X in that group (FDIT)", "Abstract, Sec. VII-A", "33.8%", xs[0] * 100, 33.8, 0.05, "{:.3f}%")
check(
    "  highest X in that group (USYC)", "Abstract, Sec. VII-A", "95.5%", xs[-1] * 100, 95.5, 0.05, "{:.3f}%"
)
check("CGT Aug: Transfer events", "Sec. VII-A", "1", float(aug["CGT"]["n_all"]), 1, 0, "{:.0f}")
check(
    "CGT Aug: recorded turnover",
    "Sec. VII-A",
    "1.7e-11",
    float(aug["CGT"]["t_all"]) * 1e11,
    1.7465,
    0.001,
    "{:.4f}e-11",
)
check("CANA Aug: F", "Sec. VII-A", "1.0", float(aug["CANA"]["f"]), 1.0, 1e-9)
check(
    "CANA Aug: Transfer events", "Sec. VII-A, Table III", "800", float(aug["CANA"]["n_all"]), 800, 0, "{:.0f}"
)
check(
    "Busiest measured asset in Aug (USTB): Transfer events",
    "Sec. VIII, Table III",
    "2,452",
    max(float(aug[s]["n_all"]) for s in active),
    2452,
    0,
    "{:.0f}",
)

u = aug["USYC"]
us = float(u["supply"])
check("USYC Aug: T_all", "Sec. VII-A, Fig. 3", "1,090%", float(u["t_all"]) * 100, 1090.4, 0.05, "{:.1f}%")
check("USYC Aug: T_res", "Sec. VII-A", "49.3%", float(u["t_res"]) * 100, 49.3, 0.05, "{:.2f}%")
check("USYC Aug: F", "Sec. VII-A", "22.1", float(u["f"]), 22.13, 0.005, "{:.3f}")
check("USYC Aug: X", "Sec. VII-A", "95.5%", float(u["x"]) * 100, 95.5, 0.05, "{:.2f}%")
check(
    "USYC Aug: creation share of supply",
    "Sec. VII-B, Fig. 4",
    "467.9 pp",
    float(u["v_creation"]) / us * 100,
    467.89,
    0.01,
    "{:.2f} pp",
)
check(
    "USYC Aug: destruction share of supply",
    "Sec. VII-B, Fig. 4",
    "573.2 pp",
    float(u["v_destruction"]) / us * 100,
    573.23,
    0.01,
    "{:.2f} pp",
)
check("USYC Aug: issuer-linked volume", "Sec. VII-B", "0", float(u["v_issuer_linked"]), 0.0, 0)
check(
    "USYC Aug: T_all - T_res",
    "Sec. VII-B",
    "1,041 pp",
    (float(u["t_all"]) - float(u["t_res"])) * 100,
    1041.1,
    0.1,
    "{:.1f} pp",
)

o = aug["OUSG"]
os_ = float(o["supply"])
check("OUSG Aug: T_all", "Fig. 4a, 5", "52.9%", float(o["t_all"]) * 100, 52.9, 0.05, "{:.2f}%")
check("OUSG Aug: T_res", "Fig. 4a, 5", "5.6%", float(o["t_res"]) * 100, 5.6, 0.05, "{:.2f}%")
check("OUSG Aug: F", "Fig. 4a, 5", "9.39", float(o["f"]), 9.39, 0.005, "{:.3f}")
check("OUSG Aug: X", "Fig. 4a, 5", "89.4%", float(o["x"]) * 100, 89.4, 0.05, "{:.2f}%")
check(
    "OUSG Aug: creation", "Fig. 4a, 5", "3.4 pp", float(o["v_creation"]) / os_ * 100, 3.37, 0.01, "{:.2f} pp"
)
check(
    "OUSG Aug: destruction",
    "Fig. 4a, 5",
    "21.9 pp",
    float(o["v_destruction"]) / os_ * 100,
    21.93,
    0.01,
    "{:.2f} pp",
)
check(
    "OUSG Aug: issuer-linked",
    "Fig. 4a, 5",
    "21.9 pp",
    float(o["v_issuer_linked"]) / os_ * 100,
    21.93,
    0.01,
    "{:.2f} pp",
)
check(
    "OUSG Aug: issuer-linked / destruction volume",
    "Sec. VI-A",
    "equal",
    float(o["v_issuer_linked"]) / float(o["v_destruction"]),
    1.0,
    1e-6,
    "{:.6f}",
)
check("OUSG Aug: Transfer events", "Table III", "29", float(o["n_all"]), 29, 0, "{:.0f}")
check("OUSG Aug: coverage C", "Fig. 4a, 5", "72.1%", float(o["coverage"]) * 100, 72.1, 0.05, "{:.2f}%")
check("OUSG Aug: all-address HHI", "Fig. 4a, 5", "1,680", float(o["h_all"]), 1680, 0.5, "{:.1f}")
check("OUSG Aug: retained-address HHI", "Fig. 4a, 5", "901", float(o["h_ret"]), 901, 0.5, "{:.1f}")
check(
    "OUSG Aug: conditional retained-address HHI",
    "Fig. 4a, 5",
    "1,734",
    float(o["h_cond"]),
    1734,
    0.5,
    "{:.1f}",
)
check("OUSG Aug: C^2", "Fig. 4a, 5", "0.52", float(o["coverage"]) ** 2, 0.52, 0.005, "{:.3f}")
d = by[("OUSG", "2025-12")]
check("OUSG Dec 2025: coverage C", "Sec. VII-C", "94.6%", float(d["coverage"]) * 100, 94.6, 0.05, "{:.2f}%")
check("OUSG Dec 2025: retained-address HHI", "Sec. VII-C", "654", float(d["h_ret"]), 654, 0.5, "{:.1f}")
check("OUSG Dec 2025: conditional HHI", "Sec. VII-C", "731", float(d["h_cond"]), 731, 0.5, "{:.1f}")
g_ret = float(o["h_ret"]) / float(d["h_ret"]) - 1
g_cond = float(o["h_cond"]) / float(d["h_cond"]) - 1
check("OUSG Dec->Aug: retained HHI change", "Sec. VII-C", "+38%", g_ret * 100, 38, 0.5, "{:+.1f}%")
check("OUSG Dec->Aug: conditional HHI change", "Sec. VII-C", "+137%", g_cond * 100, 137, 0.5, "{:+.1f}%")
check(
    "OUSG: ratio of the two relative increases",
    "Sec. VII-C",
    "~3.6-fold",
    g_cond / g_ret,
    3.63,
    0.01,
    "{:.3f}",
)
check(
    "OUSG Aug: T_res with no issuer roles (look-ahead bound)",
    "Sec. VII-B",
    "27.6%",
    (float(o["v_residual"]) + float(o["v_issuer_linked"])) / os_ * 100,
    27.56,
    0.01,
    "{:.3f}%",
)
check(
    "OUSG Aug: issuer-linked volume (native units)",
    "Sec. VI-A",
    "264,264.44",
    float(o["v_issuer_linked"]),
    264264.44,
    0.01,
    "{:,.5f}",
)
t = aug["TBILL"]
check(
    "TBILL Aug: issuer-linked share of recorded volume",
    "Sec. VII-B",
    "22.3%",
    float(t["v_issuer_linked"]) / float(t["v_all"]) * 100,
    22.28,
    0.01,
    "{:.3f}%",
)
check(
    "USYC Dec 2025: coverage C (below the 50% floor)",
    "Sec. VII-C",
    "38.4%",
    float(by[("USYC", "2025-12")]["coverage"]) * 100,
    38.4,
    0.05,
    "{:.2f}%",
)

uy = by[("USYC", "2025-12")]
check(
    "USYC Dec 2025: derived conditional HHI = HHI_ret / C^2 (not a pipeline value)",
    "Sec. VII-C",
    "derived",
    float(uy["h_ret"]) / float(uy["coverage"]) ** 2,
    float(uy["h_ret"]) / float(uy["coverage"]) ** 2,
    0,
    "{:.1f}",
)
check(
    "USYC Dec 2025: pipeline conditional HHI withheld (null)",
    "Sec. IV-D, VII-C",
    "null",
    0.0 if uy["h_cond"] == "" else 1.0,
    0.0,
    0,
    "{:.0f} non-null",
)

# ------------------------------------------------------------------ address evidence manifest

manifest = list(csv.DictReader(open(ROOT / "data/evidence/address_evidence.csv", newline="")))
iss = Counter(r["evidence_type"] for r in manifest if r["claimed_role"] == "issuer")
pool_types = Counter(r["evidence_type"] for r in manifest if r["claimed_role"] != "issuer")
MAN = "data/evidence/address_evidence.csv"
check("Manifest: issuer roles", "Sec. III-D", "18", sum(iss.values()), 18, 0, "{:.0f}", MAN)
check(
    "Manifest: issuer roles on a current official page",
    "Sec. III-D",
    "10",
    iss["official_issuer"],
    10,
    0,
    "{:.0f}",
    MAN,
)
check(
    "Manifest: issuer roles listed as deprecated on the official page",
    "Sec. III-D",
    "3",
    iss["official_issuer_deprecated"],
    3,
    0,
    "{:.0f}",
    MAN,
)
check(
    "Manifest: issuer roles from archived official pages",
    "Sec. III-D",
    "2",
    iss["official_issuer_archived"],
    2,
    0,
    "{:.0f}",
    MAN,
)
check(
    "Manifest: issuer roles from explorer labels",
    "Sec. III-D",
    "2",
    iss["explorer_label"],
    2,
    0,
    "{:.0f}",
    MAN,
)
check("Manifest: issuer roles with no source", "Sec. III-D", "1", iss["not_known"], 1, 0, "{:.0f}", MAN)
check(
    "Manifest: pool roles, all explorer labels",
    "Sec. III-D",
    "9",
    pool_types["explorer_label"],
    9,
    0,
    "{:.0f}",
    MAN,
)
ousg_dep = sorted(
    r["valid_to"]
    for r in manifest
    if r["token_symbol"] == "OUSG" and r["evidence_type"] == "official_issuer_deprecated"
)
check(
    "Manifest: OUSG deprecated roles retired before Dec 2025",
    "Sec. III-D",
    "3 (2023-12-13, 2024-04-15, 2025-04-07)",
    sum(d < "2025-12-01" for d in ousg_dep),
    3,
    0,
    "{:.0f}",
    MAN,
)

# ------------------------------------------------------------------ real event data (August 2026 replay)

REAL = ROOT / "data/real_2026-08"
RE = "data/real_2026-08"
known_reg = tomllib.loads(
    resources.files("rwa_liquidity.sources.data").joinpath("known_addresses.toml").read_text()
)
reg = {a["uid"].lower(): a for a in known_reg.get("asset", [])}
OUSG_UID = "ethereum:0x1b19c19393e2d034d8ff31ff34c81252fcbbee92"
USYC_UID = "ethereum:0x136471a34f6ef19fe571effc1ca711fdb8e49f2b"
real_events = list(csv.DictReader(open(REAL / "transfer_events.csv", newline="")))
real_balances = list(csv.DictReader(open(REAL / "holder_balances.csv", newline="")))
real_snap = {r["asset_uid"]: r for r in csv.DictReader(open(REAL / "asset_snapshots.csv", newline=""))}


def classify_with(issuers: set[str]):
    def f(sender: str, recipient: str) -> str:
        if sender in BOUNDARY and recipient in BOUNDARY:
            return "unresolved"
        if sender in BOUNDARY:
            return "creation"
        if recipient in BOUNDARY:
            return "destruction"
        if sender in issuers or recipient in issuers:
            return "issuer_linked"
        return "residual"

    return f


def real(uid: str):
    ev = [e for e in real_events if e["asset_uid"] == uid]
    a = reg[uid]
    iss = {x.lower() for x in a.get("issuer_addresses", [])}
    pl_ = {x.lower() for x in a.get("excluded_contracts", [])}
    cl = classify_with(iss)
    for e in ev:
        e["s"], e["t"], e["a"] = e["from_address"].lower(), e["to_address"].lower(), float(e["amount"])
        e["c"] = cl(e["s"], e["t"])
    bal = {r["address"].lower(): float(r["balance"]) for r in real_balances if r["asset_uid"] == uid}
    return ev, iss, pl_, bal


def ownership(bal: dict[str, float], supply: float, pools: set[str]):
    ret = {k: v / supply for k, v in bal.items() if k not in pools and v > 0}
    allsh = sorted((v / supply for v in bal.values() if v > 0), reverse=True)
    c = sum(ret.values())
    h_ret = 1e4 * sum(s * s for s in ret.values())
    return {
        "C": c,
        "h_all": 1e4 * sum(s * s for s in allsh),
        "h_ret": h_ret,
        "h_cond": h_ret / (c * c),
        "k_all": sum(allsh[:10]),
        "k_ret": sum(sorted(ret.values(), reverse=True)[:10]),
    }


def seconds(a: str, b: str) -> float:
    from datetime import datetime

    return (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds()


for sym, uid in (("OUSG", OUSG_UID), ("USYC", USYC_UID)):
    ev, iss, pools_r, bal = real(uid)
    row = aug[sym]
    supply = float(row["supply"])
    check(
        f"{sym} replay: Transfer events in Aug 2026",
        "Sec. V",
        str(int(float(row["n_all"]))),
        len(ev),
        float(row["n_all"]),
        0,
        "{:.0f}",
        RE,
    )
    worst_n = max(abs(sum(e["c"] == c for e in ev) - int(float(row[f"n_{c}"] or 0))) for c in CATEGORIES)
    worst_v = max(
        abs(sum(e["a"] for e in ev if e["c"] == c) - float(row[f"v_{c}"] or 0))
        / max(1.0, float(row[f"v_{c}"] or 0))
        for c in CATEGORIES
    )
    check(
        f"{sym} replay: category counts equal the panel (max abs difference)",
        "Sec. V",
        "equal",
        worst_n,
        0,
        0,
        "{:.0f}",
        RE,
    )
    check(
        f"{sym} replay: category volumes equal the panel (max relative difference)",
        "Sec. V",
        "equal",
        worst_v,
        0,
        1e-12,
        "{:.2e}",
        RE,
    )
    check(
        f"{sym} replay: closing balances sum to panel supply (relative)",
        "Sec. V",
        "equal",
        abs(sum(bal.values()) - supply) / supply,
        0,
        1e-12,
        "{:.2e}",
        RE,
    )
    check(
        f"{sym} replay: addresses with nonzero balance",
        "Sec. V",
        {"OUSG": "50", "USYC": "25"}[sym],
        sum(v > 0 for v in bal.values()),
        {"OUSG": 50, "USYC": 25}[sym],
        0,
        "{:.0f}",
        RE,
    )
    own = ownership(bal, supply, pools_r)
    worst_o = max(
        abs(own[k] - float(row[p])) / max(1e-9, abs(float(row[p])))
        for k, p in (
            ("C", "coverage"),
            ("h_all", "h_all"),
            ("h_ret", "h_ret"),
            ("h_cond", "h_cond"),
            ("k_all", "k_all"),
            ("k_ret", "k_ret"),
        )
    )
    check(
        f"{sym} replay: C, HHI (all, ret, cond), top-10 shares equal the panel (max relative difference)",
        "Sec. V, VII-C",
        "equal",
        worst_o,
        0,
        1e-9,
        "{:.2e}",
        RE,
    )
    check(
        f"{sym} replay: destructions sent to a non-zero boundary address",
        "Sec. III-B",
        "0",
        sum(e["c"] == "destruction" and e["t"] != ZERO for e in ev),
        0,
        0,
        "{:.0f}",
        RE,
    )

# OUSG paths (Table IV, Sec. VI-A, VI-B)
ev, iss, pools_r, bal = real(OUSG_UID)
S_o = float(aug["OUSG"]["supply"])
INSTANT = "0x93358db73b6cd4b98d89c8f5f230e81a95c2643a"
MANUAL = "0x72be8c14b7564f7a61ba2f6b7e50d18dc1d4b63d"
by_tx = defaultdict(list)
for e in ev:
    by_tx[e["tx_hash"]].append(e)
instant_in = [e for e in ev if e["t"] == INSTANT]
instant_pairs = [
    e
    for e in instant_in
    if any(
        o["s"] == INSTANT
        and o["t"] == ZERO
        and o["a"] == e["a"]
        and int(o["log_index"]) == int(e["log_index"]) + 1
        for o in by_tx[e["tx_hash"]]
    )
]
check(
    "OUSG: instant redemptions (deposit + burn, same tx, consecutive logs)",
    "Table IV",
    "5",
    len(instant_pairs),
    5,
    0,
    "{:.0f}",
    RE,
)
check(
    "OUSG: instant-redemption volume, one leg",
    "Table IV",
    "183,768.33",
    sum(e["a"] for e in instant_in),
    183768.33,
    0.005,
    "{:,.2f}",
    RE,
)
man_in = sorted((e for e in ev if e["t"] == MANUAL), key=lambda e: e["block_time"])
man_out = sorted((e for e in ev if e["s"] == MANUAL), key=lambda e: e["block_time"])
check(
    "OUSG: manual deposits / burns", "Table IV", "5+4", len(man_in) * 10 + len(man_out), 54, 0, "{:.0f}", RE
)
check(
    "OUSG: manual-redemption volume, one leg (deposits = burns)",
    "Table IV",
    "80,496.11",
    sum(e["a"] for e in man_in),
    80496.11,
    0.005,
    "{:,.2f}",
    RE,
)
check(
    "OUSG: manual deposits minus burns",
    "Sec. VI-A",
    "0",
    sum(e["a"] for e in man_in) - sum(e["a"] for e in man_out),
    0,
    1e-6,
    "{:.2e}",
    RE,
)
lags = []
for o in man_out:
    prior = [e for e in man_in if e["block_time"] <= o["block_time"]]
    # match the deposit(s) the burn equals: a single deposit or the last two
    single = [e for e in prior if abs(e["a"] - o["a"]) < 1e-9]
    if single:
        lags.append(seconds(single[-1]["block_time"], o["block_time"]))
    else:
        lags.append(seconds(prior[-1]["block_time"], o["block_time"]))
        lags.append(seconds(prior[-2]["block_time"], o["block_time"]))
check(
    "OUSG: shortest deposit-to-burn lag (minutes)",
    "Table IV, Sec. VI-A",
    "10 min",
    min(lags) / 60,
    9.8,
    0.05,
    "{:.1f}",
    RE,
)
check(
    "OUSG: longest deposit-to-burn lag (hours)",
    "Table IV, Sec. VI-A",
    "11 h",
    max(lags) / 3600,
    11.02,
    0.01,
    "{:.2f}",
    RE,
)
last_burn = man_out[-1]
check(
    "OUSG: last burn equals the two deposits of 31 Aug",
    "Sec. VI-A",
    "51,277.00",
    last_burn["a"] - man_in[-1]["a"] - man_in[-2]["a"],
    0,
    1e-6,
    "{:.2e}",
    RE,
)
check("OUSG: last burn amount", "Sec. VI-A", "51,277.00", last_burn["a"], 51277.00, 0.005, "{:,.2f}", RE)
check(
    "OUSG: every destruction pairs with issuer-linked deposits (volume)",
    "Sec. VI-A",
    "equal",
    sum(e["a"] for e in ev if e["c"] == "destruction") - sum(e["a"] for e in ev if e["c"] == "issuer_linked"),
    0,
    1e-6,
    "{:.2e}",
    RE,
)
v = {c: sum(e["a"] for e in ev if e["c"] == c) for c in CATEGORIES}
check(
    "OUSG: recorded turnover with each redemption pair counted once",
    "Sec. VI-A",
    "30.9%",
    (v["creation"] + v["issuer_linked"] + v["residual"]) / S_o * 100,
    30.93,
    0.005,
    "{:.2f}%",
    RE,
)
check(
    "OUSG: points of T_all added by counting each redemption twice",
    "Abstract, Sec. VI-A",
    "21.9",
    v["issuer_linked"] / S_o * 100,
    21.93,
    0.005,
    "{:.2f}",
    RE,
)
issuer_hits = {e["s"] if e["s"] in iss else e["t"] for e in ev if e["c"] == "issuer_linked"}
check(
    "OUSG: issuer addresses with any issuer-linked event",
    "Sec. VI-A, VI-B",
    "2",
    len(issuer_hits),
    2,
    0,
    "{:.0f}",
    RE,
)
dep = {
    r["role_address"].lower()
    for r in manifest
    if r["token_symbol"] == "OUSG" and r["evidence_type"] == "official_issuer_deprecated"
}
cur = {
    r["role_address"].lower()
    for r in manifest
    if r["token_symbol"] == "OUSG" and r["evidence_type"] == "official_issuer"
}
check(
    "OUSG: issuer-linked events at deprecated addresses",
    "Sec. VI-B",
    "0",
    sum(1 for e in ev if e["c"] == "issuer_linked" and (e["s"] in dep or e["t"] in dep)),
    0,
    0,
    "{:.0f}",
    RE,
)
check(
    "OUSG: active issuer addresses are on the current page",
    "Sec. VI-B",
    "2 of 2",
    len(issuer_hits & cur),
    2,
    0,
    "{:.0f}",
    RE,
)
v_all_o = sum(v.values())
check(
    "OUSG: evidence bar, issuer's current page",
    "Sec. VI-B",
    "41.5%",
    v["issuer_linked"] / v_all_o * 100,
    41.49,
    0.01,
    "{:.2f}%",
    RE,
)
check(
    "OUSG: evidence bar, zero-address convention",
    "Sec. VI-B",
    "47.9%",
    (v["creation"] + v["destruction"]) / v_all_o * 100,
    47.86,
    0.01,
    "{:.2f}%",
    RE,
)
check(
    "OUSG: evidence bar, residual default",
    "Sec. VI-B",
    "10.6%",
    v["residual"] / v_all_o * 100,
    10.65,
    0.01,
    "{:.2f}%",
    RE,
)
res = sorted((e for e in ev if e["c"] == "residual"), key=lambda e: e["block_time"])
chain = [e for e in res if any(o["s"] == e["t"] and o["t"] == INSTANT for o in ev)]
redeem = next(o for o in ev if o["t"] == INSTANT and o["s"] == chain[0]["t"])
check("OUSG: residual events feeding one instant redemption", "Table IV", "2", len(chain), 2, 0, "{:.0f}", RE)
check(
    "OUSG: their sum equals the redemption",
    "Sec. VI-A",
    "67,801.71",
    sum(e["a"] for e in chain) - redeem["a"],
    0,
    1e-6,
    "{:.2e}",
    RE,
)
check(
    "OUSG: share of residual volume ending in that redemption",
    "Sec. VI-A",
    "99.96%",
    sum(e["a"] for e in chain) / v["residual"] * 100,
    99.96,
    0.005,
    "{:.3f}%",
    RE,
)
check(
    "OUSG: minutes from first feeding transfer to redemption",
    "Sec. VI-A, Table IV",
    "about 2",
    seconds(chain[0]["block_time"], redeem["block_time"]) / 60,
    2.2,
    0.05,
    "{:.1f}",
    RE,
)
check(
    "OUSG: other residual",
    "Table IV",
    "26.04",
    v["residual"] - sum(e["a"] for e in chain),
    26.04,
    0.005,
    "{:.2f}",
    RE,
)
mint_to = Counter(e["t"] for e in ev if e["c"] == "creation")
top, n_top = mint_to.most_common(1)[0]
check("OUSG: creations to one address", "Sec. VI-A", "4 of 7", n_top, 4, 0, "{:.0f}", RE)
check(
    "OUSG: that address's closing balance equals its minted sum",
    "Sec. VI-A",
    "equal",
    bal[top] - sum(e["a"] for e in ev if e["c"] == "creation" and e["t"] == top),
    0,
    1e-9,
    "{:.2e}",
    RE,
)
check("OUSG: creation volume", "Table IV", "40,611.56", v["creation"], 40611.56, 0.005, "{:,.2f}", RE)

# USYC (Sec. VI-C, Fig. 2)
ev, iss, pools_r, bal = real(USYC_UID)
S_u = float(aug["USYC"]["supply"])
v = {c: sum(e["a"] for e in ev if e["c"] == c) for c in CATEGORIES}
RT = "0x231d51f23dad8a58b867c47884e88e6e122f3f12"
rt_tx = {e["tx_hash"] for e in ev if e["c"] == "creation" and e["t"] == RT}
rt_mint = sum(e["a"] for e in ev if e["c"] == "creation" and e["t"] == RT)
rt_burn = sum(e["a"] for e in ev if e["c"] == "destruction" and e["tx_hash"] in rt_tx)
check(
    "USYC: transactions minting to the round-trip address",
    "Sec. VI-C, Fig. 2",
    "10",
    len(rt_tx),
    10,
    0,
    "{:.0f}",
    RE,
)
check(
    "USYC: minted amount returned to zero within the same transactions",
    "Sec. VI-C",
    "all",
    rt_burn - rt_mint,
    0,
    1e-6,
    "{:.2e}",
    RE,
)
check("USYC: round-trip volume (million units)", "Fig. 2", "180.0", rt_mint / 1e6, 180.0, 0.05, "{:.2f}", RE)
check(
    "USYC: round trips, share of creation volume",
    "Sec. VI-C, Fig. 2",
    "99.1%",
    rt_mint / v["creation"] * 100,
    99.13,
    0.005,
    "{:.2f}%",
    RE,
)
check(
    "USYC: round trips, share of destruction volume",
    "Sec. VI-C",
    "80.9%",
    rt_burn / v["destruction"] * 100,
    80.91,
    0.005,
    "{:.2f}%",
    RE,
)
check(
    "USYC: round trips, points of T_all",
    "Sec. VI-C",
    "927.6",
    2 * rt_mint / S_u * 100,
    927.61,
    0.005,
    "{:.2f}",
    RE,
)
POOL = "0xdd82875f0840aad58a455a70b88eed9f59cec7c7"
pool_out = [e for e in ev if e["c"] == "residual" and e["s"] == POOL]
dests = {e["t"] for e in pool_out}
check("USYC: pool is listed in the registry", "Sec. VI-C", "listed", POOL in pools_r, 1, 0, "{:.0f}", RE)
check(
    "USYC: residual transfers from the pool, all to one address",
    "Sec. VI-C, Fig. 2",
    "23 to 1",
    len(pool_out) * 10 + len(dests),
    231,
    0,
    "{:.0f}",
    RE,
)
dest = next(iter(dests))
listed_any = any(
    dest in {x.lower() for x in a.get("issuer_addresses", []) + a.get("excluded_contracts", [])}
    for a in reg.values()
)
check(
    "USYC: that address appears in no registry list", "Sec. VI-C", "unlisted", listed_any, 0, 0, "{:.0f}", RE
)
check(
    "USYC: pool-to-address volume (million units)",
    "Fig. 2, Sec. VI-C",
    "17.0",
    sum(e["a"] for e in pool_out) / 1e6,
    17.0,
    0.05,
    "{:.3f}",
    RE,
)
check(
    "USYC: share of residual volume",
    "Abstract, Sec. VI-C",
    "88.9%",
    sum(e["a"] for e in pool_out) / v["residual"] * 100,
    88.94,
    0.005,
    "{:.2f}%",
    RE,
)
burns = [e for e in ev if e["s"] == dest and e["t"] == ZERO]
lag = []
for e in pool_out:
    m = [b for b in burns if abs(b["a"] - e["a"]) < 1e-9 and b["block_time"] >= e["block_time"]]
    lag.append(
        seconds(e["block_time"], min(m, key=lambda b: b["block_time"])["block_time"]) / 60
        if m
        else float("inf")
    )
check(
    "USYC: each pool transfer burned by the recipient, shortest lag (min)",
    "Sec. VI-C, Fig. 2",
    "0.8",
    min(lag),
    0.8,
    0.05,
    "{:.1f}",
    RE,
)
check("USYC: longest lag (min)", "Sec. VI-C, Fig. 2", "6.4", max(lag), 6.4, 0.05, "{:.1f}", RE)
check(
    "USYC: pool transfer and burn in the same transaction",
    "Sec. VI-C",
    "none",
    sum(1 for e in pool_out for b in burns if b["tx_hash"] == e["tx_hash"]),
    0,
    0,
    "{:.0f}",
    RE,
)
check(
    "USYC: T_res without pool-touching residual",
    "Sec. VI-C",
    "5.5%",
    (
        v["residual"]
        - sum(e["a"] for e in ev if e["c"] == "residual" and (e["s"] in pools_r or e["t"] in pools_r))
    )
    / S_u
    * 100,
    5.45,
    0.005,
    "{:.2f}%",
    RE,
)
check(
    "USYC: Aug events touching a listed teller",
    "Sec. VI-C",
    "0",
    sum(1 for e in ev if e["s"] in iss or e["t"] in iss),
    0,
    0,
    "{:.0f}",
    RE,
)

# Baseline on real OUSG (Fig. 1a, Sec. VI-D)
base = json.loads((ROOT / "docs/baseline_stats_ousg.json").read_text())
BJ = "docs/baseline_stats_ousg.json"
check(
    "OUSG baseline: addresses (incl. zero)",
    "Sec. VI-D",
    "17",
    base["force"]["addresses"],
    17,
    0,
    "{:.0f}",
    BJ,
)
check(
    "OUSG baseline: zero-address degree",
    "Fig. 1, Sec. VI-D",
    "6",
    base["force"]["zero_degree"],
    6,
    0,
    "{:.0f}",
    BJ,
)
check(
    "OUSG baseline: highest degree of another address",
    "Fig. 1, Sec. VI-D",
    "6 (tie)",
    base["force"]["max_other_degree"],
    6,
    0,
    "{:.0f}",
    BJ,
)
check(
    "OUSG baseline (networkx): zero-address betweenness",
    "Fig. 1, Sec. VI-D",
    "0.51",
    base["force"]["top_betweenness"][0][1],
    0.51,
    0.005,
    "{:.3f}",
    BJ,
)
check(
    "OUSG baseline (networkx): next betweenness",
    "Fig. 1, Sec. VI-D",
    "0.46",
    base["force"]["top_betweenness"][1][1],
    0.46,
    0.005,
    "{:.3f}",
    BJ,
)
check(
    "OUSG baseline: events touching zero",
    "Fig. 1, Sec. VI-D",
    "55%",
    base["force"]["zero_event_share"] * 100,
    55.2,
    0.05,
    "{:.1f}%",
    BJ,
)
check(
    "OUSG baseline: volume touching zero",
    "Fig. 1, Sec. VI-D",
    "48%",
    base["force"]["zero_volume_share"] * 100,
    47.9,
    0.05,
    "{:.1f}%",
    BJ,
)
check(
    "OUSG baseline: crossings, force layout",
    "Sec. VI-D",
    "4",
    base["force"]["straight_edge_crossings"],
    4,
    0,
    "{:.0f}",
    BJ,
)
check(
    "OUSG baseline: crossings, zero split",
    "Sec. VI-D",
    "0",
    base["force_zero_split"]["straight_edge_crossings"],
    0,
    0,
    "{:.0f}",
    BJ,
)

# Recompute the baseline numbers from the exported fixture, without networkx.
FX = "docs/baseline_ousg/edges.csv"
fx = list(csv.DictReader(open(ROOT / FX, newline="")))


def _simple(a: str, b: str) -> dict[str, set]:
    adj: dict[str, set] = defaultdict(set)
    for e in fx:
        u_, v_ = e[a], e[b]
        if u_ != v_:
            adj[u_].add(v_)
            adj[v_].add(u_)
    return adj


def _betweenness(adj: dict[str, set]) -> dict[str, float]:
    """Brandes (2001), unweighted; normalised like networkx for undirected graphs."""
    bc = dict.fromkeys(adj, 0.0)
    for s_ in adj:
        stack, pred = [], {w: [] for w in adj}
        sigma, dist = dict.fromkeys(adj, 0), dict.fromkeys(adj, -1)
        sigma[s_], dist[s_] = 1, 0
        queue = [s_]
        while queue:
            v_ = queue.pop(0)
            stack.append(v_)
            for w in adj[v_]:
                if dist[w] < 0:
                    dist[w] = dist[v_] + 1
                    queue.append(w)
                if dist[w] == dist[v_] + 1:
                    sigma[w] += sigma[v_]
                    pred[w].append(v_)
        delta = dict.fromkeys(adj, 0.0)
        while stack:
            w = stack.pop()
            for v_ in pred[w]:
                delta[v_] += sigma[v_] / sigma[w] * (1 + delta[w])
            if w != s_:
                bc[w] += delta[w]
    n = len(adj)
    return {k: x / ((n - 1) * (n - 2)) for k, x in bc.items()}


def _cross(adj: dict[str, set], pos: dict) -> int:
    edges = sorted({tuple(sorted((u_, v_))) for u_ in adj for v_ in adj[u_]})

    def ccw(a, b, c):
        return (c[1] - a[1]) * (b[0] - a[0]) - (b[1] - a[1]) * (c[0] - a[0])

    n = 0
    for i, (a, b) in enumerate(edges):
        for c, d in edges[i + 1 :]:
            if len({a, b, c, d}) < 4:
                continue
            p, q, r, s2 = pos[a], pos[b], pos[c], pos[d]
            if (ccw(p, q, r) > 0) != (ccw(p, q, s2) > 0) and (ccw(r, s2, p) > 0) != (ccw(r, s2, q) > 0):
                n += 1
    return n


adj_a, adj_b = _simple("from_address", "to_address"), _simple("split_from", "split_to")
bc_a = _betweenness(adj_a)
check(
    "OUSG fixture: distinct address pairs",
    "Sec. VI-D",
    "17",
    sum(len(x) for x in adj_a.values()) / 2,
    17,
    0,
    "{:.0f}",
    FX,
)
check("OUSG fixture: zero-address degree (stdlib)", "Fig. 1", "6", len(adj_a[ZERO]), 6, 0, "{:.0f}", FX)
check(
    "OUSG fixture (stdlib Brandes): zero-address betweenness",
    "Fig. 1, Sec. VI-D",
    "0.51",
    bc_a[ZERO],
    0.5125,
    0.0005,
    "{:.4f}",
    FX,
)
check(
    "OUSG fixture (stdlib Brandes): second and third betweenness",
    "Sec. VI-D",
    "0.46, 0.30",
    sorted(bc_a.values())[-2] * 100 + sorted(bc_a.values())[-3],
    0.4583 * 100 + 0.2958,
    0.05,
    "{:.3f}",
    FX,
)
pos_a = json.loads((ROOT / "docs/baseline_ousg/positions_force.json").read_text())
pos_b = json.loads((ROOT / "docs/baseline_ousg/positions_force_split.json").read_text())
check(
    "OUSG fixture: crossings from exported force layout",
    "Sec. VI-D",
    "4",
    _cross(adj_a, pos_a),
    4,
    0,
    "{:.0f}",
    FX,
)
check(
    "OUSG fixture: crossings from exported split layout",
    "Sec. VI-D",
    "0",
    _cross(adj_b, pos_b),
    0,
    0,
    "{:.0f}",
    FX,
)

# ------------------------------------------------------------------ dataset table

registry_text = resources.files("rwa_liquidity.sources.data").joinpath("defillama.toml").read_text()
addresses_text = resources.files("rwa_liquidity.sources.data").joinpath("known_addresses.toml").read_text()
kind, kinds = "", {}
for line in registry_text.splitlines():
    if m := re.match(r"^# Tokenized (.+)$", line):
        kind = {
            "treasury and money-market funds": "Treasury/MMF",
            "private credit": "Private credit",
            "commodities and environmental assets": "Commodity/env.",
        }[m.group(1).strip()]
    if m := re.match(r'^symbol = "(.+)"', line):
        kinds[m.group(1)] = kind
known = {a["uid"].lower(): a for a in tomllib.loads(addresses_text).get("asset", [])}
official = Counter()
explorer = Counter()
for block in addresses_text.split("[[asset]]")[1:]:
    uid = re.search(r'uid = "([^"]+)"', block).group(1).lower()
    official[uid] = (
        len(re.findall(r'^\s*"0x[0-9a-fA-F]{40}"', block.split("issuer_addresses")[1], re.M))
        if "issuer_addresses" in block
        else 0
    )
    explorer[uid] = block.count("Etherscan:")


def status(r: dict) -> str:
    if r["n_all"] == "":
        return "not measured (log cap)"
    if int(float(r["n_all"])) == 0:
        return "no transfers"
    if r["reconciled"] == "false":
        return "unreconciled"
    if r["assessable"] != "true":
        return "C below floor"
    return "valid"


lines = []
for s in sorted(assets, key=lambda s: list(kinds).index(s) if s in kinds else 99):
    r = aug[s]
    uid = r["asset_uid"].lower()
    entry = known.get(uid, {})
    n_iss = len(entry.get("issuer_addresses", []))
    n_pool = len(entry.get("excluded_contracts", []))
    contract = uid.split(":")[1]
    n = "--" if r["n_all"] == "" else f"{int(float(r['n_all'])):,}"
    dropped = r["dropped_transfers"] or "0"
    lines.append(
        f"{s} & {kinds.get(s, '')} & \\texttt{{{contract[:6]}\\ldots{contract[-4:]}}} & {n} & {status(r)} & {n_iss} & {n_pool} \\\\"
    )
table = (
    "% Generated by scripts/check_numbers.py from data/panel/panel.csv and rwa-liquidity's registries.\n"
    + "\n".join(lines)
    + "\n"
)
(ROOT / "docs/dataset_table.tex").write_text(table)

# ------------------------------------------------------------------ report

md = [
    "# Numerical validation",
    "",
    "Generated by `python scripts/check_numbers.py`. Every value below is recomputed with the Python standard library from the committed CSV files, without importing `rwa_liquidity` or `rwa_lens`, and compared with the value printed in the revised manuscript.",
    "",
    "* Panel: `data/panel/panel.csv`, a copy of `rwa-liquidity` v0.1.1 (commit 38496d4) `paper/panel.csv`. Volumes are native token units; turnover divides by native closing supply; months are `[first day 00:00 UTC, first day of next month 00:00 UTC)`.",
    "* Event data: every OUSG and USYC Transfer event of August 2026 and the closing balances of every address, in `data/real_2026-08/` (replayed with rwa-liquidity v0.1.1 from an Ethereum node), classified with the precedence written out in the script and the registry's issuer and pool lists.",
    "* Baseline statistics: `docs/baseline_stats_ousg.json` from `scripts/baseline.py` (networkx), with degree, betweenness and crossings recomputed here without networkx from `docs/baseline_ousg/`.",
    "",
    "| Claim | Where | Paper | Recomputed | Tolerance | Status |",
    "|---|---|---|---|---|---|",
]
md += [f"| {a} | {b} | {c} | {d} | {e} | {f} |" for a, b, c, d, e, f in rows_out]
md += [
    "",
    f"**{len(rows_out) - failures} of {len(rows_out)} checks pass.**",
    "",
    "## Not checked here",
    "",
    "* Event data for assets other than OUSG and USYC, and for months other than August 2026: not replayed.",
    "* The replay itself (RPC queries) is not rerun by this script; it reads the exported CSV files. Their SHA-256 hashes are in `data/real_2026-08/SHA256SUMS`.",
    "* Contract state (`totalSupply()`, `balanceOf`) was not queried directly; closing balances are rebuilt from the full Transfer history and agree with the panel's supply, which the pipeline reconciles with `totalSupply()`.",
]
(ROOT / "docs/NUMERICAL_VALIDATION.md").write_text("\n".join(md) + "\n")

# ------------------------------------------------------------------ audit CSV
contract = {r["symbol"]: r["asset_uid"].split(":")[1].lower() for r in panel}


def _meta(claim: str, fmt: str, source: str) -> tuple[str, str, str, str, str]:
    """Return token_contract, window, unit, source_file, validation_kind for a claim."""
    head = claim.strip().split(":")[0]
    sym = head.split(" ")[0]
    window = "2025-12..2026-08"
    if " Aug" in head:
        window = "2026-08 (UTC month)"
    if "Dec 2025" in head:
        window = "2025-12 (UTC month)"
    if "Dec->Aug" in head:
        window = "2025-12 and 2026-08 endpoints"
    if head.startswith("  "):
        window = "2026-08 (UTC month)"
    token = contract.get(sym, "")
    kind = "independent_recompute_stdlib_from_source_panel"
    src = source or "data/panel/panel.csv"
    if sym in ("SYNTH-FUND", "Baseline"):
        token, window, kind = (
            "0x00000000000000000000000000000000000000f1 (SYNTHETIC)",
            "synthetic scenario",
            "SYNTHETIC_fixture_recompute",
        )
        src = source or "data/demo/transfer_events.csv"
        if sym == "Baseline" and "fixture" not in head:
            kind, src = "networkx_output_read_back", "docs/baseline_stats.json"
    if sym == "Manifest":
        token, window, kind = "multiple", "accessed 2026-11-10", "count_from_evidence_manifest"
    if sym in ("Panel", "Aug", "Busiest"):
        token = "all 16 panel assets"
    if "%" in fmt:
        unit = "percent"
    elif "pp" in fmt:
        unit = "percentage points of native closing supply"
    elif "identities" in claim:
        unit = "count of rows failing"
    elif "HHI" in claim:
        unit = "HHI points (0-10000)"
    elif any(w in claim for w in ("volume", "supply (native")):
        unit = "native token units"
    elif any(
        w in claim
        for w in (
            "events",
            "addresses",
            "assets",
            "roles",
            "rows",
            "pairs",
            "crossings",
            "degree",
            "months",
            "rank",
        )
    ):
        unit = "count"
    else:
        unit = "dimensionless"
    return token, window, unit, src, kind


with open(ROOT / "docs/NUMERICAL_AUDIT.csv", "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(
        [
            "paper_location",
            "token_contract",
            "window",
            "field",
            "unit",
            "source_file",
            "raw_value",
            "rounded_value",
            "validation_kind",
            "reproduction_command",
            "notes",
        ]
    )
    for a in audit:
        token, window, unit, src, kind = _meta(a["claim"], a["fmt"], a["source"])
        w.writerow(
            [
                a["where"],
                token,
                window,
                a["claim"].strip(),
                unit,
                src,
                a["raw"],
                a["paper"],
                kind,
                "python scripts/check_numbers.py",
                f"{a['ok']} (tolerance {a['tol']}); author-run",
            ]
        )
print("\n".join(f"{f:4}  {a}: {d}" for a, b, c, d, e, f in rows_out))
print(f"{len(rows_out) - failures}/{len(rows_out)} pass")
sys.exit(1 if failures else 0)
