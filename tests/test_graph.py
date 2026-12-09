"""The lifecycle graph's structure and the evidence on every edge."""

from __future__ import annotations

import pytest

from rwa_lens.graph import EVIDENCE, LANES, OTHER_HOLDERS


def _graph(by_symbol, symbol):
    return by_symbol[symbol]["graph"]


def test_zero_address_is_split_into_source_and_sink(by_symbol):
    ids = {n["id"] for n in _graph(by_symbol, "SYNTH-FUND")["nodes"]}
    zero = "0x" + "0" * 40
    assert f"source:{zero}" in ids
    assert f"sink:{zero}" in ids
    assert zero not in ids


def test_every_edge_carries_its_evidence_basis(by_symbol):
    for symbol in ("SYNTH-FUND", "SYNTH-TBILL", "SYNTH-GOLD", "SYNTH-CREDIT"):
        for edge in _graph(by_symbol, symbol)["edges"]:
            if edge["category"] == "issuer_linked":
                # Synthetic issuer roles are scenario-defined, never documentation.
                assert edge["evidence"] == "scenario_defined"
            else:
                assert edge["evidence"] == EVIDENCE[edge["category"]]


def test_roles_follow_documented_addresses(by_symbol):
    roles = {n["address"]: n for n in _graph(by_symbol, "SYNTH-FUND")["nodes"] if n["address"]}
    assert roles["0x00000000000000000000000000000000000fb001"]["role"] == "issuer"
    assert roles["0x00000000000000000000000000000000000fb001"]["label"] == "Instant manager"
    assert roles["0x00000000000000000000000000000000000fc001"]["role"] == "intermediary"
    assert roles["0x00000000000000000000000000000000000fc001"]["basis"] == "scenario_defined"


def test_edges_conserve_category_volume(by_symbol):
    asset = by_symbol["SYNTH-FUND"]
    month = asset["months"][0]
    for category, volume in month["volumes"].items():
        drawn = sum(e["amount"] for e in asset["graph"]["edges"] if e["category"] == category)
        assert drawn == pytest.approx(volume)


def test_residual_split_separates_pool_flows(by_symbol):
    split = by_symbol["SYNTH-FUND"]["months"][0]["residual_split"]
    assert split["via_intermediary"] > 0
    assert split["between_holders"] > 0
    assert split["via_intermediary"] + split["between_holders"] == pytest.approx(
        by_symbol["SYNTH-FUND"]["months"][0]["volumes"]["residual"]
    )


def test_unresolved_runs_between_boundary_addresses(by_symbol):
    unresolved = [e for e in _graph(by_symbol, "SYNTH-FUND")["edges"] if e["category"] == "unresolved"]
    assert len(unresolved) == 1
    assert unresolved[0]["source"].startswith("source:")
    assert unresolved[0]["target"].startswith("sink:")


def test_holders_beyond_the_cap_are_merged():
    from conftest import DEMO, DEMO_ADDRESSES
    from rwa_lens.datasets import load_event_directory
    from rwa_lens.evidence import load_evidence_file, load_package_evidence

    evidence = load_package_evidence() | load_evidence_file(DEMO_ADDRESSES)
    [asset] = load_event_directory(DEMO, evidence, dataset="demo", max_holders=5, max_movers=0)
    holders = [n for n in asset["graph"]["nodes"] if n["role"] == "holder"]
    assert len(holders) == 6
    assert holders[-1]["id"] == OTHER_HOLDERS or any(n["id"] == OTHER_HOLDERS for n in holders)
    assert asset["graph"]["merged"] > 0


def test_nodes_sit_in_known_lanes(bundle):
    for asset in bundle["assets"]:
        if asset["graph"]:
            assert {n["role"] for n in asset["graph"]["nodes"]} <= set(LANES)


def test_busiest_addresses_are_drawn_even_with_no_closing_balance():
    from conftest import ROOT
    from rwa_lens.datasets import load_event_directory
    from rwa_lens.evidence import load_package_evidence

    records = load_event_directory(ROOT / "data/real_2026-08", load_package_evidence(), dataset="replay")
    usyc = next(r for r in records if r["symbol"] == "USYC")
    ids = {n["id"] for n in usyc["graph"]["nodes"]}
    # Mint-and-burn round trips and the pool-to-burn path run through these two.
    assert "0x231d51f23dad8a58b867c47884e88e6e122f3f12" in ids
    assert "0x34dc124e0ea6e0cdac7605ec3c5153dca17b6ba1" in ids
