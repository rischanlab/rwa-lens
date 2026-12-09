"""Checks added for the second review: dated evidence, look-ahead bound, derived HHI, statuses."""

from __future__ import annotations

import csv
import math

import pytest

from conftest import MANIFEST
from rwa_lens.evidence import apply_manifest, load_package_evidence

OUSG = "ethereum:0x1b19c19393e2d034d8ff31ff34c81252fcbbee92"


def _month(asset: dict, month: str) -> dict:
    return next(m for m in asset["months"] if m["month"] == month)


def test_manifest_marks_three_ousg_roles_deprecated(by_symbol):
    issuers = {a["address"].lower(): a for a in by_symbol["OUSG"]["evidence"]["issuers"]}
    assert len(issuers) == 5
    deprecated = {k: v for k, v in issuers.items() if v["source_type"] == "official_issuer_deprecated"}
    assert set(deprecated) == {
        "0x2826989983e3a66f0622132d019c2ae173eb6a43",
        "0xf16c188c2d411627d39655a60409ec6707d3d5e8",
        "0x3501883a646f1f8417bcb62162372550954d618f",
    }
    assert {v["valid_to"] for v in deprecated.values()} == {"2025-04-07", "2024-04-15", "2023-12-13"}
    # Every deprecation date is before the first panel month.
    assert all(v["valid_to"] < "2025-12-01" for v in deprecated.values())
    current = [v for v in issuers.values() if v["source_type"] == "official_issuer"]
    assert len(current) == 2
    # Rechecked against the live page and the Internet Archive on 2026-11-30.
    assert all(v["accessed_at"] == "2026-11-30" for v in issuers.values())


def test_mixed_issuer_evidence_is_not_counted_as_current(by_symbol):
    # Monthly totals only: which issuer address carried the volume is unknown.
    ev = _month(by_symbol["OUSG"], "2026-07")["evidence_volume"]
    assert "official_issuer" not in ev
    assert ev["mixed"] > 0


def test_event_data_resolve_which_issuer_address_was_used(by_symbol):
    # With the August events, every issuer-linked transfer touched an address on
    # Ondo's current page, so nothing is left as mixed.
    ev = _month(by_symbol["OUSG"], "2026-08")["evidence_volume"]
    assert "mixed" not in ev
    assert ev["official_issuer"] == pytest.approx(264264.44260365)


def test_manifest_row_not_in_registry_is_rejected(tmp_path):
    rows = list(csv.DictReader(MANIFEST.open()))
    rows[0] = {**rows[0], "role_address": "0x" + "ab" * 20}
    bad = tmp_path / "bad.csv"
    with bad.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    with pytest.raises(ValueError):
        apply_manifest(load_package_evidence(), bad)


def test_manifest_unknown_evidence_type_is_rejected(tmp_path):
    rows = list(csv.DictReader(MANIFEST.open()))
    rows[0] = {**rows[0], "evidence_type": "rumour"}
    bad = tmp_path / "bad.csv"
    with bad.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    with pytest.raises(ValueError):
        apply_manifest(load_package_evidence(), bad)


def test_no_issuer_roles_bound_moves_issuer_volume_to_residual(by_symbol):
    m = _month(by_symbol["OUSG"], "2026-08")
    v, s = m["volumes"], m["supply"]
    assert m["alternatives"]["pipeline"] == pytest.approx(v["residual"] / s)
    assert m["alternatives"]["no_issuer_roles"] == pytest.approx((v["residual"] + v["issuer_linked"]) / s)
    assert m["alternatives"]["no_issuer_roles"] == pytest.approx(0.27558, abs=5e-5)


def test_label_timing_flags_months_before_the_registry_check(by_symbol):
    timing = {m["month"]: m["label_timing"] for m in by_symbol["OUSG"]["months"]}
    assert timing["2025-12"] == "known_only_later"
    assert timing["2026-07"] == "known_only_later"
    assert timing["2026-08"] == "not_verifiable"


def test_low_coverage_conditional_hhi_is_derived_and_flagged(by_symbol):
    lows = [
        (a["symbol"], m)
        for a in by_symbol.values()
        if a["level"] == "panel"
        for m in a["months"]
        if m["ownership"] and not m["ownership"]["assessable"] and m["ownership"].get("h_ret") is not None
    ]
    assert lows, "expected at least one asset-month below the coverage floor"
    for _, m in lows:
        o = m["ownership"]
        assert o["h_cond"] is None  # the pipeline withholds it
        assert o["h_cond_low_coverage"] == pytest.approx(o["h_ret"] / o["coverage"] ** 2)
    usyc = _month(by_symbol["USYC"], "2025-12")["ownership"]
    assert usyc["coverage"] < 0.5
    assert math.isclose(usyc["h_cond_low_coverage"], usyc["h_ret"] / usyc["coverage"] ** 2)


@pytest.mark.parametrize("symbol", ["USDM", "STBT"])
def test_unreconciled_turnover_is_provisional(by_symbol, symbol):
    m = _month(by_symbol[symbol], "2026-08")
    assert m["status"]["holders"] == "unreconciled"
    assert m["status"]["turnover"] == "provisional_unreconciled"


def test_reconciled_turnover_is_not_provisional(by_symbol):
    assert _month(by_symbol["OUSG"], "2026-08")["status"]["turnover"] == "measured"
