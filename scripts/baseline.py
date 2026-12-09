"""The baselines the lifecycle lanes are compared with: force-directed address graphs.

    pip install networkx matplotlib
    python scripts/baseline.py

Writes `docs/figures/baseline_force.png`, `docs/figures/baseline_force_split.png`
and `docs/baseline_stats.json`, and prints the same statistics. The fixture is
exported beside them so the numbers can be recomputed without this script:
`docs/baseline/edges.csv` (one row per Transfer event, with its category and the
endpoints used in each baseline) and `docs/baseline/positions_force.json`,
`docs/baseline/positions_force_split.json` (the drawn layout coordinates).

Settings, fixed so that the figure and every number can be reproduced:

* Data: OUSG, August 2026 (real; `data/real_2026-08/transfer_events.csv`, outputs
  with suffix `_ousg`) and SYNTH-FUND (synthetic; `data/demo/transfer_events.csv`, no
  suffix), each categorised with `rwa_liquidity.paper.categorize` and its issuer list.
* Graph: one node per address. Statistics use the undirected simple graph
  (`networkx.Graph` of the transfer multigraph), so a pair of addresses with
  several transfers counts once for degree and betweenness.
* Degree: number of distinct counterparties. Betweenness:
  `networkx.betweenness_centrality` with its defaults (normalised, unweighted,
  exact).
* "Touches": share of Transfer events, and of their summed native-token volume,
  with the zero address as sender or recipient.
* Layout: `networkx.spring_layout(simple, seed=7, k=0.6)` with the default 50
  iterations and unit edge weights. Node area grows with degree; edge width is
  linear in the transfer amount; edge colours are the category hues of the page.
* Baseline B is the same layout after splitting the zero address into a
  `mint source` (sender of creations) and a `burn sink` (recipient of
  destructions), the cheapest fix a generic graph tool could adopt.
* Crossings: pairs of straight edges (simple graph) that cross in the drawn
  layout, not counting pairs that share an endpoint. They are computed for the
  two force layouts only; the lanes use curved, port-assigned edges and were
  not measured this way.
"""

from __future__ import annotations

import json
from itertools import combinations
from pathlib import Path

import matplotlib.pyplot as plt
import networkx as nx
import polars as pl
from rwa_liquidity.paper import categorize

from rwa_lens.evidence import load_evidence_file, load_package_evidence

ROOT = Path(__file__).resolve().parents[1]
COLOURS = {
    "creation": "#1baf7a",
    "destruction": "#0b7a53",
    "issuer_linked": "#eb6834",
    "residual": "#2a78d6",
    "unresolved": "#898781",
}
ZERO = "0x" + "0" * 40
SEED, K = 7, 0.6
NAMES = {
    ZERO: "zero address",
    "mint source": "mint source",
    "burn sink": "burn sink",
    "0x00000000000000000000000000000000000fc001": "lending pool",
    "0x00000000000000000000000000000000000fb001": "instant manager",
}


def _crossings(simple: nx.Graph, pos: dict) -> int:
    def ccw(a, b, c):
        return (c[1] - a[1]) * (b[0] - a[0]) - (b[1] - a[1]) * (c[0] - a[0])

    count = 0
    for (a, b), (c, d) in combinations(simple.edges(), 2):
        if len({a, b, c, d}) < 4:
            continue
        p, q, r, s = pos[a], pos[b], pos[c], pos[d]
        if (ccw(p, q, r) > 0) != (ccw(p, q, s) > 0) and (ccw(r, s, p) > 0) != (ccw(r, s, q) > 0):
            count += 1
    return count


def _stats(graph: nx.MultiDiGraph, hub: str | None) -> dict:
    simple = nx.Graph(graph)
    degree = dict(simple.degree())
    betweenness = nx.betweenness_centrality(simple)
    ranked = sorted(betweenness, key=betweenness.get, reverse=True)
    pos = nx.spring_layout(simple, seed=SEED, k=K)
    out = {
        "addresses": simple.number_of_nodes(),
        "transfer_events": graph.number_of_edges(),
        "distinct_pairs": simple.number_of_edges(),
        "top_degree": sorted(((n, d) for n, d in degree.items()), key=lambda x: -x[1])[:3],
        "top_betweenness": [(n, round(betweenness[n], 4)) for n in ranked[:3]],
        "straight_edge_crossings": _crossings(simple, pos),
    }
    if hub:
        edges = [(u, v, d) for u, v, d in graph.edges(data=True)]
        touching = [d["amount"] for u, v, d in edges if hub in (u, v)]
        total = sum(d["amount"] for *_, d in edges)
        out |= {
            "zero_degree": degree[hub],
            "max_other_degree": max(v for k, v in degree.items() if k != hub),
            "zero_betweenness_rank": ranked.index(hub) + 1,
            "zero_event_share": len(touching) / len(edges),
            "zero_volume_share": sum(touching) / total,
        }
    return out, simple, pos


def _draw(graph: nx.MultiDiGraph, simple: nx.Graph, pos: dict, out: Path) -> None:
    degree = dict(simple.degree())
    fig, ax = plt.subplots(figsize=(4.2, 3.6), dpi=300)
    top = max(d["amount"] for *_, d in graph.edges(data=True))
    nx.draw_networkx_edges(
        graph,
        pos,
        ax=ax,
        edge_color=[COLOURS[d["category"]] for *_, d in graph.edges(data=True)],
        width=[0.4 + 3.0 * d["amount"] / top for *_, d in graph.edges(data=True)],
        alpha=0.8,
        arrows=False,
    )
    nx.draw_networkx_nodes(
        simple,
        pos,
        ax=ax,
        node_size=[12 + 9 * degree[n] for n in simple.nodes()],
        node_color="#52514e",
        linewidths=0,
    )
    for address, label in (NAMES | REAL_NAMES).items():
        if address in pos:
            ax.annotate(label, pos[address], xytext=(7, -10), textcoords="offset points", fontsize=7)
    ax.set_axis_off()
    fig.tight_layout()
    fig.savefig(out, bbox_inches="tight")
    plt.close(fig)


#: name -> (event directory, asset uid, output suffix, extra known-addresses file)
DATASETS = {
    "demo": (
        "data/demo",
        "ethereum:0x00000000000000000000000000000000000000f1",
        "",
        "data/demo/demo_addresses.toml",
    ),
    "ousg": ("data/real_2026-08", "ethereum:0x1b19c19393e2d034d8ff31ff34c81252fcbbee92", "_ousg", None),
}
REAL_NAMES = {
    "0x1dd7950c266fb1be96180a8fdb0591f70200e018": "Flux pool",
    "0x93358db73b6cd4b98d89c8f5f230e81a95c2643a": "InstantManager",
    "0x72be8c14b7564f7a61ba2f6b7e50d18dc1d4b63d": "Recipient",
}


def main() -> None:
    for name in DATASETS:
        run(name)


def run(name: str) -> None:
    directory, uid, suffix, extra = DATASETS[name]
    evidence = load_package_evidence()
    if extra:
        evidence |= load_evidence_file(ROOT / extra)
    transfers = (
        pl.read_csv(ROOT / directory / "transfer_events.csv", infer_schema_length=0)
        .with_columns(pl.col("amount").cast(pl.Float64))
        .filter(pl.col("asset_uid") == uid)
    )
    frame = categorize(transfers, issuers=evidence[uid].issuer_addresses)
    rows = frame.select("from_address", "to_address", "amount", "category").iter_rows()

    graph, split = nx.MultiDiGraph(), nx.MultiDiGraph()
    for sender, recipient, amount, category in rows:
        graph.add_edge(sender, recipient, amount=amount, category=category)
        s = "mint source" if sender == ZERO else sender
        r = "burn sink" if recipient == ZERO else recipient
        split.add_edge(s, r, amount=amount, category=category)

    figures = ROOT / "docs/figures"
    figures.mkdir(parents=True, exist_ok=True)
    stats_a, simple_a, pos_a = _stats(graph, ZERO)
    stats_b, simple_b, pos_b = _stats(split, None)
    _draw(graph, simple_a, pos_a, figures / f"baseline_force{suffix}.png")
    _draw(split, simple_b, pos_b, figures / f"baseline_force_split{suffix}.png")
    report = {
        "settings": {
            "networkx": nx.__version__,
            "layout": f"spring_layout(seed={SEED}, k={K}, iterations=50)",
            "betweenness": "betweenness_centrality, normalised, unweighted",
            "graph_for_statistics": "undirected simple graph",
        },
        "data": f"{directory}/transfer_events.csv, asset {uid}",
        "force": stats_a,
        "force_zero_split": stats_b,
    }
    fixture = ROOT / f"docs/baseline{suffix}"
    fixture.mkdir(parents=True, exist_ok=True)
    edge_rows = frame.select(
        "tx_hash", "log_index", "block_time", "from_address", "to_address", "amount", "category"
    ).with_columns(
        pl.when(pl.col("from_address") == ZERO)
        .then(pl.lit("mint source"))
        .otherwise(pl.col("from_address"))
        .alias("split_from"),
        pl.when(pl.col("to_address") == ZERO)
        .then(pl.lit("burn sink"))
        .otherwise(pl.col("to_address"))
        .alias("split_to"),
    )
    edge_rows.write_csv(fixture / "edges.csv")
    for name, pos in (("positions_force.json", pos_a), ("positions_force_split.json", pos_b)):
        coords = {n: [round(float(x), 6), round(float(y), 6)] for n, (x, y) in sorted(pos.items())}
        (fixture / name).write_text(json.dumps(coords, indent=1) + "\n")
    report["settings"]["crossing_definition"] = (
        "pairs of straight segments between layout positions of distinct simple-graph edges "
        "with four distinct endpoints whose orientations strictly separate (ccw test)"
    )
    report["settings"]["fixture"] = f"docs/baseline{suffix}/edges.csv; docs/baseline{suffix}/positions_*.json"
    (ROOT / f"docs/baseline_stats{suffix}.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
