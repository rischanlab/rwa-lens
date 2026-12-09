"""The files behind "Check it yourself" and the evidence registry."""

import csv
import hashlib
import json
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site" / "data"
ZERO = "0x0000000000000000000000000000000000000000"
DEAD = "0x000000000000000000000000000000000000dead"


def classify(f, t, issuers):
    fb, tb = f in (ZERO, DEAD), t in (ZERO, DEAD)
    if fb and tb:
        return "unresolved"
    if fb:
        return "creation"
    if tb:
        return "destruction"
    if f in issuers or t in issuers:
        return "issuer_linked"
    return "residual"


def test_every_measured_asset_has_an_august_event_file():
    checks = json.loads((SITE / "checks.json").read_text())
    syms = {e["symbol"] for e in checks["event_months"]}
    panel = [
        r
        for r in csv.DictReader(open(ROOT / "data/panel/panel.csv"))
        if r["window_start"].startswith("2026-08") and not r["missing"]
    ]
    assert syms == {r["symbol"] for r in panel}
    assert len(syms) == 15


def test_event_files_reproduce_the_panel_exactly():
    checks = json.loads((SITE / "checks.json").read_text())
    for e in checks["event_months"]:
        path = SITE / e["file"]
        assert hashlib.sha256(path.read_bytes()).hexdigest() == checks["files"][e["file"]]["sha256"]
        issuers = {a.lower() for a in e["issuers"]}
        n, v = {}, {}
        for r in csv.DictReader(open(path)):
            c = classify(r["from_address"].lower(), r["to_address"].lower(), issuers)
            assert c == r["category"], (e["symbol"], r["tx_hash"])
            n[c] = n.get(c, 0) + 1
            v[c] = v.get(c, 0) + int(r["raw_amount"])
        for c in ("creation", "destruction", "issuer_linked", "residual", "unresolved"):
            assert n.get(c, 0) == e["panel"][f"n_{c}"], (e["symbol"], c)
            ours = Decimal(v.get(c, 0)) / Decimal(10) ** e["decimals"]
            published = Decimal(e["panel"][f"v_{c}"])
            assert abs(ours - published) <= Decimal("1e-9") * max(Decimal(1), abs(published)), (
                e["symbol"],
                c,
            )


def test_registry_joins_archive_history():
    ev = json.loads((SITE / "evidence.json").read_text())
    rows = {(r["token_symbol"], r["role_address"]): r for r in ev["roles"]}
    old_teller = rows[("USYC", "0x5c73e1cfdd85b7f1d608f7f7736fc8c653513b7a")]
    listed = [v["timestamp"][:8] for v in old_teller["web_history"]["versions"] if v["present"]]
    assert listed == ["20250623", "20250917"]
    xchain = rows[("USYC", "0x5575a88bec5b47ce8d270f6a4f2418865f16afd5")]
    assert [v["timestamp"][:8] for v in xchain["web_history"]["versions"] if v["present"]] == ["20260113"]
    for (sym, _addr), r in rows.items():
        if sym == "mTBILL" and r["claimed_role"] == "issuer":
            assert all(v["present"] for v in r["web_history"]["versions"])
            assert r["verification_status"] == "verified_archived_page_live_blocked"


def test_sha256sums_cover_site_data():
    lines = (SITE / "SHA256SUMS").read_text().split("\n")
    sums = dict(reversed(line.split("  ", 1)) for line in lines if line)
    for name, digest in sums.items():
        assert hashlib.sha256((SITE / name).read_bytes()).hexdigest() == digest, name
