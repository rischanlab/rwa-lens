"""Checks on the real OUSG and USYC events of August 2026.

These tests read the replayed CSV files directly and compare them with the
committed panel, so a change to either shows up here.
"""

from __future__ import annotations

import csv
from collections import defaultdict
from decimal import Decimal

from conftest import ROOT

REAL = ROOT / "data" / "real_2026-08"
PANEL = ROOT / "data" / "panel" / "panel.csv"
ZERO = "0x" + "0" * 40
OUSG = "ethereum:0x1b19c19393e2d034d8ff31ff34c81252fcbbee92"
USYC = "ethereum:0x136471a34f6ef19fe571effc1ca711fdb8e49f2b"


def _panel(uid: str) -> dict[str, str]:
    with PANEL.open(newline="") as f:
        for row in csv.DictReader(f):
            if row["asset_uid"] == uid and row["window_start"].startswith("2026-08"):
                return row
    raise KeyError(uid)


def _raw(name: str) -> list[dict[str, str]]:
    with (REAL / "raw" / name).open(newline="") as f:
        return list(csv.DictReader(f))


def test_raw_files_match_their_hashes():
    import hashlib

    for line in (REAL / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split()
        assert hashlib.sha256((REAL / name).read_bytes()).hexdigest() == digest, name


def test_balances_sum_exactly_to_panel_supply():
    for name, uid in (("ousg_balances_2026-08.csv", OUSG), ("usyc_balances_2026-08.csv", USYC)):
        total = sum(Decimal(r["balance"]) for r in _raw(name))
        assert abs(float(total) - float(_panel(uid)["supply"])) <= 1e-9 * float(total)


def test_exported_categories_match_panel_totals():
    for name, uid in (("ousg_2026-08_transfers.csv", OUSG), ("usyc_2026-08_transfers.csv", USYC)):
        rows, panel = _raw(name), _panel(uid)
        volume: dict[str, Decimal] = defaultdict(Decimal)
        count: dict[str, int] = defaultdict(int)
        for r in rows:
            volume[r["category"]] += Decimal(r["amount"])
            count[r["category"]] += 1
        for c in ("creation", "destruction", "issuer_linked", "residual", "unresolved"):
            assert count[c] == int(float(panel[f"n_{c}"] or 0)), (name, c)
            assert abs(float(volume[c]) - float(panel[f"v_{c}"] or 0)) <= 1e-9 * max(1.0, float(volume[c]))


def test_every_ousg_instant_redemption_is_two_logs_in_one_transaction():
    manager = "0x93358db73b6cd4b98d89c8f5f230e81a95c2643a"
    rows = _raw("ousg_2026-08_transfers.csv")
    deposits = [r for r in rows if r["to_address"].lower() == manager]
    assert len(deposits) == 5
    for d in deposits:
        burn = [
            r
            for r in rows
            if r["tx_hash"] == d["tx_hash"]
            and r["from_address"].lower() == manager
            and r["to_address"] == ZERO
            and int(r["log_index"]) == int(d["log_index"]) + 1
        ]
        assert len(burn) == 1 and burn[0]["raw_amount"] == d["raw_amount"]


def test_usyc_round_trips_never_leave_their_transaction():
    rt = "0x231d51f23dad8a58b867c47884e88e6e122f3f12"
    rows = _raw("usyc_2026-08_transfers.csv")
    txs = {r["tx_hash"] for r in rows if r["category"] == "creation" and r["to_address"].lower() == rt}
    assert len(txs) == 10
    for tx in txs:
        legs = [r for r in rows if r["tx_hash"] == tx]
        minted = sum(int(r["raw_amount"]) for r in legs if r["category"] == "creation")
        burned = sum(int(r["raw_amount"]) for r in legs if r["category"] == "destruction")
        assert minted == burned


def test_bundle_attaches_real_events_to_the_panel_month(bundle):
    for symbol in ("OUSG", "USYC"):
        asset = next(a for a in bundle["assets"] if a["symbol"] == symbol and a["level"] == "panel")
        month = next(m for m in asset["months"] if m["month"] == "2026-08")
        assert month["event"]["counts"] == month["counts"]
        assert "2026-08" in asset["graphs"]
