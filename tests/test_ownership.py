"""The coverage identity HHI_ret = C^2 * HHI_cond and the supply split."""

from __future__ import annotations

import pytest

from rwa_lens.ownership import coverage


def test_identity_holds():
    balances = {"0xa": 40.0, "0xb": 30.0, "0xpool": 20.0, "0xc": 10.0}
    out = coverage(balances, supply=100.0, exclude=["0xpool"])
    assert out["coverage"] == pytest.approx(0.8)
    assert out["h_ret"] == pytest.approx(out["coverage"] ** 2 * out["h_cond"])
    assert out["k_ret"] == pytest.approx(out["coverage"] * out["k_cond"])


def test_parts_sum_to_one():
    balances = {f"0x{i}": float(i) for i in range(1, 30)} | {"0xpool": 100.0}
    supply = sum(balances.values())
    out = coverage(balances, supply=supply, exclude=["0xpool"], labels={"0xpool": "Pool"})
    assert sum(p["share"] for p in out["parts"]) == pytest.approx(1.0)
    assert out["parts"][0]["label"] == "Pool"


def test_conditional_withheld_below_floor():
    out = coverage({"0xa": 10.0, "0xpool": 90.0}, supply=100.0, exclude=["0xpool"])
    assert not out["assessable"]
    assert out["h_cond"] is None
    assert out["k_cond"] is None


def test_burn_addresses_are_not_holders():
    out = coverage({"0xa": 50.0, "0x000000000000000000000000000000000000dead": 50.0}, supply=100.0)
    assert out["holders"] == 1


def test_rejects_non_positive_supply():
    with pytest.raises(ValueError, match="positive"):
        coverage({"0xa": 1.0}, supply=0.0)
