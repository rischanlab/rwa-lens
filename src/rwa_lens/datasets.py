"""Reading `rwa-liquidity`'s outputs into the structures the page draws.

Two kinds of input are supported, both in `rwa-liquidity`'s own formats:

* **Event-level directories**: `asset_snapshots.csv`, `transfer_events.csv` and
  `holder_balances.csv`, exactly as in `rwa-liquidity`'s `data/sample/`. They are
  loaded through `rwa_liquidity.demo.load_demo_dataset`, so they pass the same
  schema validation as any source's output. An optional `dataset.json` names
  the window and says whether the data is synthetic.
* **The paper panel**: `paper/panel.csv`, one row per asset and month, written by
  `rwa-liquidity paper`. It has category volumes and the coverage decomposition
  but no addresses, so its assets get an aggregate lifecycle view.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import polars as pl
from rwa_liquidity.demo import DEMO_WINDOW, load_demo_dataset
from rwa_liquidity.metrics.base import Window, latest_holders, latest_snapshot
from rwa_liquidity.paper import categorize

from rwa_lens.activity import CATEGORIES, decompose, ladder
from rwa_lens.evidence import AssetEvidence
from rwa_lens.graph import build_graph, residual_split
from rwa_lens.ownership import coverage

__all__ = ["load_event_directory", "load_panel"]


def _evidence_for(uid: str, evidence: dict[str, AssetEvidence]) -> AssetEvidence:
    return evidence.get(uid.lower(), AssetEvidence(uid=uid.lower()))


def _evidence_json(item: AssetEvidence) -> dict[str, Any]:
    return {
        "issuers": [vars_of(a) for a in item.issuers],
        "intermediaries": [vars_of(a) for a in item.intermediaries],
        "notes": item.notes,
        "origin": item.origin,
        "provenance": item.provenance,
        "conflicts": list(item.conflicts),
    }


def _status(
    volumes: dict[str, float] | None, ownership: dict[str, Any] | None, reconciled: Any
) -> dict[str, str]:
    """Name the state of each family of figures, so the page never shows a gap as a zero."""
    if volumes is None:
        activity, factor = "not_measured", "not_measured"
    elif sum(volumes.values()) == 0:
        activity, factor = "no_transfers", "undefined_no_transfers"
    else:
        activity = "measured"
        factor = "defined" if volumes.get("residual", 0) > 0 else "undefined_zero_residual"
    if reconciled is False:
        holders = "unreconciled"
    elif ownership is None:
        holders = "not_measured"
    elif not ownership.get("assessable"):
        holders = "below_floor"
    else:
        holders = "valid"
    # Turnover of a token whose replayed ledger does not reconcile is shown, but
    # tagged provisional: it is not comparable with fully reconciled rows.
    turnover = "provisional_unreconciled" if reconciled is False and activity == "measured" else activity
    return {"activity": activity, "factor": factor, "holders": holders, "turnover": turnover}


#: The month in which the registry's labels were first checked (it says "between
#: August and October 2026"). Months before it are labelled with later knowledge.
REGISTRY_CHECKED_FROM: str = "2026-08"


def _label_timing(month: str) -> str:
    """Whether a month's issuer roles were known by its end, as far as the evidence shows."""
    if month < REGISTRY_CHECKED_FROM:
        return "known_only_later"
    return "not_verifiable"


def _panel_alternatives(volumes: dict[str, float], supply: float | None) -> dict[str, float] | None:
    """Residual turnover with and without every issuer role.

    Issuer-linked is the last rule before residual, so dropping the issuer lists
    moves exactly the issuer-linked volume into residual. This bound needs no
    event data; dropping only some issuer addresses would.
    """
    if not supply or not sum(volumes.values()):
        return None
    return {
        "pipeline": volumes.get("residual", 0.0) / supply,
        "no_issuer_roles": (volumes.get("residual", 0.0) + volumes.get("issuer_linked", 0.0)) / supply,
    }


def _evidence_volume(volumes: dict[str, float], item: AssetEvidence) -> dict[str, float]:
    """Split recorded volume by the kind of evidence each category rests on (panel level)."""
    out: dict[str, float] = {}

    def add(key: str, value: float) -> None:
        if value:
            out[key] = out.get(key, 0.0) + value

    add("chain_convention", volumes.get("creation", 0.0) + volumes.get("destruction", 0.0))
    add(item.issuer_source_type() or "not_known", volumes.get("issuer_linked", 0.0))
    add("default_exclusion", volumes.get("residual", 0.0))
    add("rule_conflict", volumes.get("unresolved", 0.0))
    return out


def _low_coverage(ownership: dict[str, Any] | None) -> None:
    """Add the conditional figures the pipeline withholds below the floor, flagged as such."""
    if not ownership or ownership.get("assessable") or not ownership.get("coverage"):
        return
    c = ownership["coverage"]
    if ownership.get("h_ret") is not None:
        ownership["h_cond_low_coverage"] = ownership["h_ret"] / c**2
    if ownership.get("k_ret") is not None:
        ownership["k_cond_low_coverage"] = ownership["k_ret"] / c


def vars_of(item: Any) -> dict[str, str]:
    """Return a slotted dataclass as a plain dict."""
    return {name: getattr(item, name) for name in item.__slots__}


def _read_meta(directory: Path) -> dict[str, Any]:
    path = directory / "dataset.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def _window(meta: dict[str, Any]) -> Window:
    if "window" not in meta:
        return DEMO_WINDOW
    start, end = (datetime.fromisoformat(v).astimezone(UTC) for v in meta["window"])
    return Window(start=start, end=end)


def load_event_directory(
    directory: Path,
    evidence: dict[str, AssetEvidence],
    *,
    dataset: str,
    synthetic: bool | None = None,
    max_holders: int = 12,
    max_movers: int = 4,
) -> list[dict[str, Any]]:
    """Return one asset record per asset in an event-level directory.

    Args:
        directory: A directory holding the three CSVs in `rwa-liquidity`'s schema.
        evidence: Documented addresses per asset uid.
        dataset: A short name for where the data came from, shown on the page.
        synthetic: Whether the data was constructed rather than observed. Read from
            `dataset.json` when not given; assumed synthetic when neither says.
        max_holders: Holders drawn individually in the lifecycle graph.
        max_movers: Further addresses drawn individually by volume moved.
    """
    meta = _read_meta(directory)
    window = _window(meta)
    synthetic = bool(meta.get("synthetic", True)) if synthetic is None else synthetic
    frames = load_demo_dataset(directory)
    records = []
    for uid in sorted(frames.snapshots["asset_uid"].unique().to_list()):
        snapshots = frames.snapshots.filter(pl.col("asset_uid") == uid)
        snapshot = latest_snapshot(snapshots, window)
        transfers = frames.transfers.filter(
            (pl.col("asset_uid") == uid)
            & (pl.col("block_time") >= window.start)
            & (pl.col("block_time") < window.end)
        )
        holders = latest_holders(frames.holders.filter(pl.col("asset_uid") == uid), window)
        balances = dict(zip(holders["address"].to_list(), holders["balance"].to_list(), strict=True))
        supply = snapshot.get("total_supply")
        supply = float(supply) if supply is not None else (sum(balances.values()) or None)
        reported = snapshot.get("holder_count")
        item = _evidence_for(uid, evidence)

        categorized = categorize(transfers, issuers=item.issuer_addresses)
        volumes = {c: float(categorized.filter(pl.col("category") == c)["amount"].sum()) for c in CATEGORIES}
        counts = {c: categorized.filter(pl.col("category") == c).height for c in CATEGORIES}
        graph = build_graph(
            transfers, item, balances=balances, supply=supply, max_holders=max_holders, max_movers=max_movers
        )
        owner = (
            coverage(
                balances,
                supply=supply,
                exclude=item.intermediary_addresses,
                labels={a.address: a.label for a in item.intermediaries},
            )
            if balances and supply
            else None
        )
        warnings = []
        if reported and owner and owner["holders"] < 0.5 * int(reported):
            warnings.append(
                f"The holder list covers {owner['holders']} of {reported} reported holders, "
                f"so concentration is biased downward."
            )
        if len(snapshots["source"].unique()) > 1:
            values = sorted({float(v) for v in snapshots["total_supply"].drop_nulls().to_list()})
            if len(values) > 1:
                warnings.append(
                    f"Sources disagree on supply ({values[0]:,.0f} vs {values[-1]:,.0f}); "
                    f"the most recent non-null value is used, as in rwa-liquidity."
                )
        _low_coverage(owner)
        split = residual_split(graph["edges"])  # type: ignore[arg-type]
        official = tuple(a.address for a in item.issuers if a.source_type.startswith("official"))
        official_res = float(
            categorize(transfers, issuers=official).filter(pl.col("category") == "residual")["amount"].sum()
        )
        evidence_volume: dict[str, float] = {}
        for edge in graph["edges"]:  # type: ignore[union-attr]
            key = str(edge["evidence"])
            evidence_volume[key] = evidence_volume.get(key, 0.0) + float(edge["amount"])
        month = {
            "month": window.start.strftime("%Y-%m"),
            "window": [window.start.isoformat(), window.end.isoformat()],
            "n_all": transfers.height,
            "status": _status(volumes, owner, None),
            "evidence_volume": evidence_volume,
            "alternatives": {
                "pipeline": volumes["residual"] / supply if supply else None,
                "pool_flows_excluded": split["between_holders"] / supply if supply else None,
                "official_issuers_only": official_res / supply if supply else None,
            },
            "supply": supply,
            "holders": owner["holders"] if owner else None,
            "volumes": volumes,
            "counts": counts,
            **decompose(volumes, supply),
            "ladder": ladder(volumes, supply),
            "residual_split": split,
            "ownership": owner,
            "reconciled": None,
            "missing": None,
        }
        records.append(
            {
                "uid": uid,
                "symbol": snapshot.get("symbol") or uid[-6:],
                "name": snapshot.get("name"),
                "dataset": dataset,
                "synthetic": synthetic,
                "level": "event",
                "evidence": _evidence_json(item),
                "months": [month],
                "graph": graph,
                "warnings": warnings,
                "description": meta.get("descriptions", {}).get(str(snapshot.get("symbol")), ""),
            }
        )
    return records


_OWNERSHIP_KEYS = ("coverage", "h_all", "h_ret", "h_cond", "k_all", "k_ret", "k_cond", "assessable")


def _num(value: Any) -> float | None:
    if value is None or value == "":
        return None
    return float(value)


def load_panel(path: Path, evidence: dict[str, AssetEvidence]) -> list[dict[str, Any]]:
    """Return one asset record per asset in `rwa-liquidity`'s `paper/panel.csv`."""
    panel = pl.read_csv(path, infer_schema_length=None)
    records = []
    for uid in panel["asset_uid"].unique(maintain_order=True).to_list():
        rows = panel.filter(pl.col("asset_uid") == uid).sort("window_start")
        item = _evidence_for(uid, evidence)
        months = []
        for row in rows.iter_rows(named=True):
            supply = _num(row["supply"])
            volumes = {c: _num(row[f"v_{c}"]) or 0.0 for c in CATEGORIES}
            counts = {c: int(row[f"n_{c}"] or 0) for c in CATEGORIES}
            measured = row["missing"] in (None, "") or "transfers" not in str(row["missing"])
            ownership = None
            if row["coverage"] not in (None, ""):
                ownership = {k: row[k] if k == "assessable" else _num(row[k]) for k in _OWNERSHIP_KEYS}
                ownership["assessable"] = str(row["assessable"]).lower() == "true"
                ownership["holders"] = int(row["holders"]) if row["holders"] is not None else None
                ownership["retained_holders"] = row["retained_holders"]
                pools = [
                    {"kind": "intermediary", "address": a.address, "label": a.label, "share": None}
                    for a in item.intermediaries
                ]
                c = ownership["coverage"] or 0.0
                ownership["parts"] = [
                    *pools,
                    {"kind": "top", "share": ownership["k_ret"]},
                    {"kind": "rest", "share": max(c - (ownership["k_ret"] or 0.0), 0.0)},
                ]
                if pools:
                    excluded = max(1.0 - c, 0.0)
                    for p in pools:
                        p["share"] = excluded / len(pools)
                    ownership["pool_split_unknown"] = len(pools) > 1
            reconciled = None if row["reconciled"] is None else str(row["reconciled"]).lower() == "true"
            _low_coverage(ownership)
            months.append(
                {
                    "month": str(row["window_start"])[:7],
                    "n_all": int(row["n_all"]) if measured and row["n_all"] is not None else None,
                    "status": _status(volumes if measured else None, ownership, reconciled),
                    "evidence_volume": _evidence_volume(volumes, item) if measured else None,
                    "alternatives": _panel_alternatives(volumes, supply) if measured else None,
                    "label_timing": _label_timing(str(row["window_start"])[:7]),
                    "window": [row["window_start"], row["window_end"]],
                    "blocks": [row["start_block"], row["end_block"], row["head_block"]],
                    "supply": supply,
                    "holders": row["holders"],
                    "volumes": volumes if measured else None,
                    "counts": counts if measured else None,
                    **(decompose(volumes, supply) if measured else {}),
                    "ladder": ladder(volumes, supply) if measured else [],
                    "ownership": ownership,
                    "reconciled": None
                    if row["reconciled"] is None
                    else str(row["reconciled"]).lower() == "true",
                    "dropped_transfers": row["dropped_transfers"],
                    "missing": row["missing"] or None,
                }
            )
        records.append(
            {
                "uid": uid,
                "symbol": rows["symbol"][0],
                "name": None,
                "dataset": "paper panel",
                "synthetic": False,
                "level": "panel",
                "evidence": _evidence_json(item),
                "months": months,
                "graph": None,
                "warnings": [],
                "description": "",
            }
        )
    return records
