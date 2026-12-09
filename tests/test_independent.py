"""Checks that do not reuse the code they check.

`test_parity.py` compares the page with rwa-liquidity's own functions, which
catches export drift but would pass a shared error. The tests here use hand-
labelled expectations and plain-Python recomputation from the raw CSV files,
with no polars and no rwa-liquidity code on the expectation side.
"""

from __future__ import annotations

import csv
from collections import Counter, defaultdict

import polars as pl
import pytest
from rwa_liquidity.paper import categorize

from conftest import DEMO

ZERO = "0x" + "0" * 40
DEAD = "0x000000000000000000000000000000000000dead"
ISSUER = "0x" + "1" * 40
POOL = "0x" + "2" * 40
ALICE = "0x" + "a" * 40
BOB = "0x" + "b" * 40

#: (from, to, expected category), labelled by hand from the paper's rule order:
#: unresolved > creation > destruction > issuer-linked > residual.
CASES = [
    (ZERO, ALICE, "creation"),
    (ALICE, ZERO, "destruction"),
    (ALICE, DEAD, "destruction"),
    (DEAD, ALICE, "creation"),
    (ZERO, DEAD, "unresolved"),
    (DEAD, ZERO, "unresolved"),
    (ZERO, ZERO, "unresolved"),
    (ZERO, ISSUER, "creation"),  # creation outranks issuer-linked
    (ISSUER, ZERO, "destruction"),  # destruction outranks issuer-linked
    (ALICE, ISSUER, "issuer_linked"),
    (ISSUER, ALICE, "issuer_linked"),
    (ISSUER, POOL, "issuer_linked"),  # a pool is not a classification rule
    (ALICE, POOL, "residual"),
    (POOL, BOB, "residual"),
    (ALICE, BOB, "residual"),
    (ALICE, ALICE, "residual"),
]


@pytest.mark.parametrize(("sender", "recipient", "expected"), CASES)
def test_rule_precedence(sender, recipient, expected):
    frame = pl.DataFrame({"from_address": [sender], "to_address": [recipient], "amount": [1.0]})
    assert categorize(frame, issuers=[ISSUER])["category"][0] == expected


def test_mixed_case_addresses_classify_the_same():
    frame = pl.DataFrame(
        {"from_address": [ALICE.upper().replace("0X", "0x")], "to_address": [ISSUER], "amount": [1.0]}
    )
    assert categorize(frame, issuers=[ISSUER])["category"][0] == "issuer_linked"


def _hand_category(sender: str, recipient: str, issuers: set[str]) -> str:
    boundary = {ZERO, DEAD}
    if sender in boundary and recipient in boundary:
        return "unresolved"
    if sender in boundary:
        return "creation"
    if recipient in boundary:
        return "destruction"
    if sender in issuers or recipient in issuers:
        return "issuer_linked"
    return "residual"


@pytest.fixture(scope="module")
def demo_rows():
    with (DEMO / "transfer_events.csv").open(encoding="utf-8") as handle:
        return [
            (
                r["from_address"].lower(),
                r["to_address"].lower(),
                float(r["amount"]),
                r["tx_hash"],
                int(r["log_index"]),
            )
            for r in csv.DictReader(handle)
        ]


@pytest.fixture(scope="module")
def demo_supply():
    with (DEMO / "asset_snapshots.csv").open(encoding="utf-8") as handle:
        return float(next(csv.DictReader(handle))["total_supply"])


MANAGER = "0x00000000000000000000000000000000000fb001"
RECIPIENT = "0x00000000000000000000000000000000000fb002"
DEMO_POOL = "0x00000000000000000000000000000000000fc001"


def test_demo_recomputed_by_hand(demo_rows, demo_supply, by_symbol):
    volume: dict[str, float] = defaultdict(float)
    pool_residual = 0.0
    for sender, recipient, amount, *_ in demo_rows:
        category = _hand_category(sender, recipient, {MANAGER, RECIPIENT})
        volume[category] += amount
        if category == "residual" and DEMO_POOL in (sender, recipient):
            pool_residual += amount
    month = by_symbol["SYNTH-FUND"]["months"][0]
    for category, value in volume.items():
        assert month["volumes"][category] == pytest.approx(value)
    assert month["supply"] == pytest.approx(demo_supply)
    assert month["residual_split"]["via_intermediary"] == pytest.approx(pool_residual)
    # Figures stated in the paper.
    assert len(demo_rows) == 39
    assert volume["residual"] == pytest.approx(7_540_419.06)
    assert pool_residual == pytest.approx(5_625_000.0)
    assert round(volume["residual"] / demo_supply * 100, 1) == 7.3
    assert round(pool_residual / volume["residual"] * 100) == 75


def test_demo_redemptions_are_two_events_in_one_transaction(demo_rows):
    """An instant redemption is logged twice: investor -> manager (log 0), manager -> 0x0 (log 1)."""
    by_tx: dict[str, list[tuple]] = defaultdict(list)
    for row in demo_rows:
        by_tx[row[3]].append(row)
    pairs = [rows for rows in by_tx.values() if any(r[1] == MANAGER for r in rows)]
    assert len(pairs) == 6
    for rows in pairs:
        rows.sort(key=lambda r: r[4])
        (a, b) = rows
        assert a[1] == MANAGER and a[4] == 0
        assert b[0] == MANAGER and b[1] == ZERO and b[4] == 1
        assert a[2] == b[2]


def test_baseline_hub_statistics(demo_rows):
    """Degree on the undirected simple graph; fractions over transfer events (multigraph)."""
    neighbours: dict[str, set[str]] = defaultdict(set)
    for sender, recipient, *_ in demo_rows:
        if sender != recipient:
            neighbours[sender].add(recipient)
            neighbours[recipient].add(sender)
    degree = Counter({a: len(n) for a, n in neighbours.items()})
    assert len(degree) == 26
    assert degree[ZERO] == 10
    assert max(v for a, v in degree.items() if a != ZERO) == 8
    touching = [r for r in demo_rows if ZERO in (r[0], r[1])]
    total = sum(r[2] for r in demo_rows)
    assert round(len(touching) / len(demo_rows) * 100) == 44
    assert round(sum(r[2] for r in touching) / total * 100) == 58


def test_panel_statuses_are_distinct(by_symbol):
    august = {s: a["months"][-1]["status"] for s, a in by_symbol.items() if a["level"] == "panel"}
    assert august["PAXG"]["activity"] == "not_measured"
    assert {s for s, st in august.items() if st["activity"] == "no_transfers"} == {
        "RCOIN",
        "ZTLN",
        "HLSCOPE",
        "ATT",
    }
    assert august["USDM"]["holders"] == "unreconciled"
    assert august["STBT"]["holders"] == "unreconciled"
    assert august["CGT"]["factor"] == "defined"
    usyc_dec = by_symbol["USYC"]["months"][0]
    assert usyc_dec["status"]["holders"] == "below_floor"
    assert usyc_dec["ownership"]["h_cond"] is None
    assert usyc_dec["ownership"]["h_cond_low_coverage"] == pytest.approx(
        usyc_dec["ownership"]["h_ret"] / usyc_dec["ownership"]["coverage"] ** 2
    )
