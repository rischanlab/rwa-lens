"""Shared fixtures: the bundled datasets, loaded once."""

from __future__ import annotations

from pathlib import Path

import pytest

from rwa_lens.bundle import build_bundle

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "data" / "sample"
DEMO = ROOT / "data" / "demo"
PANEL = ROOT / "data" / "panel" / "panel.csv"
DEMO_ADDRESSES = DEMO / "demo_addresses.toml"
MANIFEST = ROOT / "data" / "evidence" / "address_evidence.csv"


@pytest.fixture(scope="session")
def bundle() -> dict:
    return build_bundle(
        panel=PANEL,
        event_dirs=[
            (ROOT / "data" / "real_2026-08", "rwa-liquidity replay"),
            (SAMPLE, "rwa-liquidity sample"),
            (DEMO, "synthetic demo"),
        ],
        addresses=[DEMO_ADDRESSES],
        manifest=MANIFEST,
    )


@pytest.fixture(scope="session")
def by_symbol(bundle: dict) -> dict[str, dict]:
    return {asset["symbol"]: asset for asset in bundle["assets"]}
