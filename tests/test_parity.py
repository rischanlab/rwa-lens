"""Every number the page shows must equal the number rwa-liquidity computes.

The event-level views are recomputed here with `rwa_liquidity.paper.build_panel`,
the function that writes the paper's panel, and compared field by field.
"""

from __future__ import annotations

import math

import polars as pl
import pytest
from rwa_liquidity.demo import load_demo_dataset
from rwa_liquidity.metrics.base import latest_snapshot
from rwa_liquidity.paper import build_panel

from conftest import DEMO, DEMO_ADDRESSES, SAMPLE
from rwa_lens.datasets import _read_meta, _window
from rwa_lens.evidence import load_evidence_file, load_package_evidence

FIELDS = ("t_all", "t_res", "f", "x")
OWNERSHIP = ("coverage", "h_all", "h_ret", "k_all", "k_ret", "h_cond", "k_cond")


def _reference(directory):
    frames = load_demo_dataset(directory)
    window = _window(_read_meta(directory))
    evidence = load_package_evidence() | load_evidence_file(DEMO_ADDRESSES)
    uids = frames.snapshots.select("asset_uid", "symbol").unique(subset="asset_uid").rows()
    # When two sources report supply, build_panel takes the first row at the
    # window end while rwa-liquidity's metrics take `latest_snapshot`. Give
    # build_panel the row `latest_snapshot` picks, so both share a denominator.
    snapshots = pl.concat(
        [
            frames.snapshots.filter(
                (pl.col("asset_uid") == uid)
                & (
                    pl.col("source")
                    == latest_snapshot(frames.snapshots.filter(pl.col("asset_uid") == uid), window)["source"]
                )
            )
            for uid, _ in uids
        ]
    ).with_columns(pl.lit(window.end).alias("as_of"))
    return build_panel(
        snapshots,
        frames.transfers,
        frames.holders,
        assets=uids,
        windows=[window],
        issuers={u: evidence[u.lower()].issuer_addresses for u, _ in uids if u.lower() in evidence},
        exclude={u: evidence[u.lower()].intermediary_addresses for u, _ in uids if u.lower() in evidence},
    )


def _close(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12)


@pytest.mark.parametrize("directory", [SAMPLE, DEMO], ids=["sample", "demo"])
def test_event_views_match_build_panel(directory, by_symbol):
    reference = _reference(directory)
    for row in reference.iter_rows(named=True):
        month = by_symbol[row["symbol"]]["months"][0]
        assert _close(month["supply"], row["supply"]), row["symbol"]
        for field in FIELDS:
            assert _close(month[field], row[field]), (row["symbol"], field)
        for category in ("creation", "destruction", "issuer_linked", "residual", "unresolved"):
            assert _close(month["volumes"][category], row[f"v_{category}"]), (row["symbol"], category)
            assert month["counts"][category] == row[f"n_{category}"], (row["symbol"], category)
        if row["coverage"] is not None:
            for field in OWNERSHIP:
                assert _close(month["ownership"][field], row[field]), (row["symbol"], field)


def test_sample_matches_its_readme(by_symbol):
    """rwa-liquidity's sample README states these figures."""
    tbill = by_symbol["SYNTH-TBILL"]["months"][0]
    assert tbill["volumes"]["residual"] == 0
    assert tbill["volumes"]["creation"] == pytest.approx(280e6)
    assert tbill["volumes"]["destruction"] == pytest.approx(50e6)
    gold = by_symbol["SYNTH-GOLD"]["months"][0]
    assert gold["volumes"]["residual"] == pytest.approx(250_000)
    assert gold["t_all"] == pytest.approx(0.34)
    assert gold["t_res"] == pytest.approx(0.25)


def test_panel_values_pass_through(by_symbol):
    """Values read from the paper panel are not recomputed into something else."""
    panel = pl.read_csv(DEMO.parent / "panel" / "panel.csv", infer_schema_length=None)
    for row in panel.iter_rows(named=True):
        month = next(
            m for m in by_symbol[row["symbol"]]["months"] if m["month"] == str(row["window_start"])[:7]
        )
        if month["volumes"] is None:
            continue
        for field in FIELDS:
            assert _close(month[field], row[field]), (row["symbol"], month["month"], field)
        if month["ownership"]:
            assert _close(month["ownership"]["coverage"], row["coverage"])


def test_ladder_ends_at_residual_turnover(bundle):
    for asset in bundle["assets"]:
        for month in asset["months"]:
            if not month.get("ladder") or month["t_res"] is None:
                continue
            assert month["ladder"][0]["remaining"] == pytest.approx(month["t_all"])
            assert month["ladder"][-1]["remaining"] == pytest.approx(month["t_res"], abs=1e-12)
