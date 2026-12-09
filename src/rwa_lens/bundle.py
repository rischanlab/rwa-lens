"""Assembling the JSON bundle the page reads."""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any

from rwa_lens import __version__
from rwa_lens.activity import CATEGORIES, LADDER_ORDER
from rwa_lens.datasets import load_event_directory, load_panel
from rwa_lens.evidence import AssetEvidence, apply_manifest, load_evidence_file, load_package_evidence
from rwa_lens.graph import EVIDENCE, LANES

__all__ = ["build_bundle", "write_bundle"]


def _clean(value: Any) -> Any:
    """Replace NaN and infinities, which JSON cannot carry, with null."""
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_clean(v) for v in value]
    return value


def build_bundle(
    *,
    panel: Path | None,
    event_dirs: list[tuple[Path, str]],
    addresses: list[Path],
    manifest: Path | None = None,
    max_holders: int = 12,
) -> dict[str, Any]:
    """Return the page's bundle.

    Args:
        panel: `rwa-liquidity`'s `paper/panel.csv`, or `None` to leave it out.
        event_dirs: `(directory, dataset name)` pairs of event-level data.
        addresses: Extra known-addresses files, merged over `rwa-liquidity`'s own.
        manifest: A provenance manifest whose rows override the evidence read
            from registry comments (see `rwa_lens.evidence.apply_manifest`).
        max_holders: Holders drawn individually in each lifecycle graph.
    """
    evidence: dict[str, AssetEvidence] = load_package_evidence()
    if manifest is not None:
        evidence = apply_manifest(evidence, manifest)
    for path in addresses:
        evidence.update(load_evidence_file(path))

    assets: list[dict[str, Any]] = []
    if panel is not None:
        assets += load_panel(panel, evidence)
    for directory, name in event_dirs:
        for record in load_event_directory(directory, evidence, dataset=name, max_holders=max_holders):
            if not _attach_events(assets, record):
                assets.append(record)

    return _clean(
        {
            "meta": {
                "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
                "rwa_lens": __version__,
                "rwa_liquidity": version("rwa-liquidity"),
                "categories": list(CATEGORIES),
                "ladder_order": list(LADDER_ORDER),
                "lanes": list(LANES),
                "evidence_classes": EVIDENCE,
                "units": "Turnover is native-token transfer volume divided by closing supply.",
            },
            "assets": assets,
        }
    )


def _attach_events(assets: list[dict[str, Any]], record: dict[str, Any]) -> bool:
    """Attach a real event-level month to the panel asset with the same uid.

    The event record's graph and address-level fields are stored on the panel month,
    under `event`, and the graph under the asset's `graphs` by month. The panel's own
    volumes, counts and ownership stay as they are, so the event data can be checked
    against them; the fields that need endpoints (evidence per edge, the pool split
    of residual, the endpoint-based residual definitions) are taken from the events.
    Synthetic records and assets without a panel row are not merged.
    """
    if record["synthetic"]:
        return False
    for asset in assets:
        if asset["uid"] != record["uid"] or asset.get("level") != "panel":
            continue
        event_month = record["months"][0]
        for month in asset["months"]:
            if month["month"] == event_month["month"]:
                month["event"] = {
                    "dataset": record["dataset"],
                    "n_all": event_month["n_all"],
                    "counts": event_month["counts"],
                    "volumes": event_month["volumes"],
                    "residual_split": event_month["residual_split"],
                    "evidence_volume": event_month["evidence_volume"],
                    "alternatives": event_month["alternatives"],
                    "ownership": event_month["ownership"],
                }
                # Address-level fields the panel cannot have: which evidence each
                # edge rests on, the pool split of residual, and the residual
                # definitions that need endpoints.
                month["evidence_volume"] = event_month["evidence_volume"]
                month["residual_split"] = event_month["residual_split"]
                month["alternatives"] = {**(month.get("alternatives") or {}), **event_month["alternatives"]}
                asset.setdefault("graphs", {})[month["month"]] = record["graph"]
                return True
    return False


def write_bundle(bundle: dict[str, Any], out: Path) -> None:
    """Write the bundle as compact JSON."""
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(bundle, separators=(",", ":"), default=str), encoding="utf-8")
