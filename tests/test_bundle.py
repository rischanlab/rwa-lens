"""The bundle is valid JSON for the page and the CLI writes it."""

from __future__ import annotations

import json
import math

from conftest import DEMO, DEMO_ADDRESSES, PANEL, SAMPLE
from rwa_lens.cli import main


def _finite(value) -> bool:
    if isinstance(value, float):
        return math.isfinite(value)
    if isinstance(value, dict):
        return all(_finite(v) for v in value.values())
    if isinstance(value, list):
        return all(_finite(v) for v in value)
    return True


def test_bundle_has_every_asset(bundle):
    datasets = [a["dataset"] for a in bundle["assets"]]
    assert datasets.count("paper panel") == 16
    assert datasets.count("rwa-liquidity sample") == 3
    assert datasets.count("synthetic demo") == 1
    assert _finite(bundle)


def test_synthetic_flags(bundle):
    for asset in bundle["assets"]:
        assert asset["synthetic"] is (asset["dataset"] != "paper panel")


def test_cli_writes_bundle(tmp_path):
    out = tmp_path / "bundle.json"
    main(
        [
            "build",
            "--panel",
            str(PANEL),
            "--events",
            f"{SAMPLE}=rwa-liquidity sample",
            "--events",
            f"{DEMO}=synthetic demo",
            "--addresses",
            str(DEMO_ADDRESSES),
            "--out",
            str(out),
        ]
    )
    data = json.loads(out.read_text())
    assert len(data["assets"]) == 20
    assert data["meta"]["rwa_liquidity"] == "0.1.1"
