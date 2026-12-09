"""The lifecycle graph: every address in a role lane, every edge with its evidence.

A force-directed layout of a tokenized fund's transfers puts the zero address
at the centre, because every creation and every destruction event touches it.
The lifecycle graph instead assigns each address a role and each role a lane:

    source -> other addresses -> intermediary -> issuer -> sink

The lanes organise *where* transfer events are recorded. They are not a trace
of individual token units: ERC-20 balances are fungible and the edges are
aggregated over a whole window, so a visually continuous path can join events
from different transactions and dates.

The zero address (and any configured burn address) appears twice, as the
source of creation events and as the sink of destruction events, so it never
becomes a hub.

Role assignment is deterministic and per asset, with this precedence:
boundary address > issuer > intermediary > other address. An address listed
as both issuer and intermediary for the same asset is drawn as an issuer,
matching the classifier, and the conflict is reported.

Each edge carries its rule category (what the classifier decided) and,
separately, the evidence basis of that decision (why):

* `chain_convention`: the zero/dead-address rule (creation, destruction),
* the issuer endpoint's source type (issuer-linked): `official_issuer`,
  `official_issuer_archived`, `explorer_label`, `scenario_defined` or `not_known`,
* `default_exclusion`: no rule applied (residual); flagged when an endpoint is
  an excluded intermediary,
* `rule_conflict`: both endpoints are boundary addresses (unresolved).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Mapping
from typing import Final

import polars as pl
from rwa_liquidity.paper import categorize
from rwa_liquidity.schema.types import BURN_ADDRESSES, ZERO_ADDRESS

from rwa_lens.activity import CATEGORIES
from rwa_lens.evidence import SOURCE_TYPES, AssetEvidence

__all__ = ["EVIDENCE", "LANES", "OTHER_HOLDERS", "build_graph", "edge_evidence", "residual_split"]

#: Lanes from left to right.
LANES: Final = ("source", "holder", "intermediary", "issuer", "sink")

#: The node that stands for every holder outside the drawn set.
OTHER_HOLDERS: Final = "other-holders"

#: Evidence basis of each category whose basis does not depend on an address.
#: Issuer-linked edges take the source type of their issuer endpoint instead.
EVIDENCE: Final = {
    "creation": "chain_convention",
    "destruction": "chain_convention",
    "issuer_linked": "documented_address",
    "residual": "default_exclusion",
    "unresolved": "rule_conflict",
}

_STRENGTH: Final = {kind: rank for rank, kind in enumerate(SOURCE_TYPES)}


def edge_evidence(category: str, sender: str, recipient: str, evidence: AssetEvidence) -> str:
    """Return the evidence basis of one classified transfer."""
    if category != "issuer_linked":
        return EVIDENCE[category]
    kinds = [evidence.labels[a].source_type for a in (sender, recipient) if a in evidence.issuer_addresses]
    return min(kinds, key=lambda k: _STRENGTH.get(k, 99)) if kinds else "not_known"


_BOUNDARY_LABEL: Final = {
    ZERO_ADDRESS: "zero address",
    "0x000000000000000000000000000000000000dead": "dead address",
}


def _role(address: str, side: str, evidence: AssetEvidence) -> str:
    if address in BURN_ADDRESSES:
        return side
    if address in evidence.issuer_addresses:
        return "issuer"
    if address in evidence.intermediary_addresses:
        return "intermediary"
    return "holder"


def _node_id(address: str, role: str) -> str:
    return f"{role}:{address}" if role in ("source", "sink") else address


def build_graph(
    transfers: pl.DataFrame,
    evidence: AssetEvidence,
    *,
    balances: Mapping[str, float] | None = None,
    supply: float | None = None,
    max_holders: int = 12,
    max_movers: int = 4,
) -> dict[str, object]:
    """Return the nodes and aggregated edges of one asset-window.

    Args:
        transfers: `TransferEvent` rows of one asset inside one window.
        evidence: The asset's documented issuer and intermediary addresses.
        balances: Closing balance per address, used to rank holders and size nodes.
        supply: The share denominator for node shares.
        max_holders: Holders drawn individually, by closing balance; the rest are
            merged into one node.
        max_movers: Further addresses drawn individually, by volume moved in the
            window, among those not drawn by balance. An address that receives and
            passes on a large amount within the month can close it with no balance.

    Returns:
        `nodes`, `edges` and `merged` (how many holders the merged node stands for).
    """
    balances = {address.lower(): balance for address, balance in (balances or {}).items()}
    frame = categorize(transfers, issuers=evidence.issuer_addresses).with_columns(
        pl.col("from_address").str.to_lowercase(),
        pl.col("to_address").str.to_lowercase(),
    )
    rows = frame.select("from_address", "to_address", "amount", "category").iter_rows()

    flows: list[tuple[str, str, str, str, str, float]] = []
    volume: dict[str, float] = defaultdict(float)
    for sender, recipient, amount, category in rows:
        from_role = _role(sender, "source", evidence)
        to_role = _role(recipient, "sink", evidence)
        flows.append((sender, from_role, recipient, to_role, category, float(amount)))
        volume[sender] += float(amount)
        volume[recipient] += float(amount)

    holders = {address for address in balances if _role(address, "holder", evidence) == "holder"}
    holders |= {f[0] for f in flows if f[1] == "holder"} | {f[2] for f in flows if f[3] == "holder"}
    ranked = sorted(holders, key=lambda a: (balances.get(a, 0.0), volume.get(a, 0.0)), reverse=True)
    drawn = set(ranked[:max_holders])
    movers = sorted((a for a in holders - drawn if volume.get(a, 0.0) > 0), key=lambda a: -volume[a])
    movers = movers[:max_movers]
    drawn |= set(movers)
    merged = [address for address in ranked if address not in drawn]

    def node_of(address: str, role: str) -> str:
        if role == "holder" and address not in drawn:
            return OTHER_HOLDERS
        return _node_id(address, role)

    edges: dict[tuple[str, str, str, str], dict[str, object]] = {}
    nodes: dict[str, dict[str, object]] = {}
    for sender, from_role, recipient, to_role, category, amount in flows:
        source, target = node_of(sender, from_role), node_of(recipient, to_role)
        for address, role, node in ((sender, from_role, source), (recipient, to_role, target)):
            if node not in nodes:
                nodes[node] = _describe(node, address, role, evidence, balances, supply)
            nodes[node]["volume"] = float(nodes[node]["volume"]) + amount  # type: ignore[arg-type]
        basis = edge_evidence(category, sender, recipient, evidence)
        key = (source, target, category, basis)
        if key not in edges:
            via = from_role == "intermediary" or to_role == "intermediary"
            edges[key] = {
                "source": source,
                "target": target,
                "category": category,
                "evidence": basis,
                "via_intermediary": via and category == "residual",
                "amount": 0.0,
                "count": 0,
            }
        edges[key]["amount"] = float(edges[key]["amount"]) + amount  # type: ignore[arg-type]
        edges[key]["count"] = int(edges[key]["count"]) + 1  # type: ignore[call-overload]

    # Holders, issuers and intermediaries that hold a balance but did not move
    # in the window are drawn too: a dormant holder is part of the picture.
    for address in ranked[:max_holders]:
        if address not in nodes:
            nodes[address] = _describe(address, address, "holder", evidence, balances, supply)
    for item in (*evidence.issuers, *evidence.intermediaries):
        role = "issuer" if item in evidence.issuers else "intermediary"
        if item.address not in nodes and balances.get(item.address, 0.0) > 0:
            nodes[item.address] = _describe(item.address, item.address, role, evidence, balances, supply)

    for address in movers:
        nodes[_node_id(address, "holder")]["drawn_for"] = "volume"

    if OTHER_HOLDERS in nodes:
        rest = sum(balances.get(address, 0.0) for address in merged)
        nodes[OTHER_HOLDERS]["balance"] = rest
        nodes[OTHER_HOLDERS]["share"] = rest / supply if supply else None
        nodes[OTHER_HOLDERS]["label"] = f"{len(merged)} other addresses"

    order = {lane: index for index, lane in enumerate(LANES)}
    return {
        "nodes": sorted(
            nodes.values(),
            key=lambda n: (
                order[str(n["role"])],
                n["id"] == OTHER_HOLDERS,
                -float(n["balance"] or 0),
                -float(n["volume"]),
            ),  # type: ignore[arg-type]
        ),
        "edges": sorted(
            edges.values(), key=lambda e: (CATEGORIES.index(str(e["category"])), -float(e["amount"]))
        ),  # type: ignore[arg-type]
        "merged": len(merged),
    }


def _describe(
    node: str,
    address: str,
    role: str,
    evidence: AssetEvidence,
    balances: Mapping[str, float],
    supply: float | None,
) -> dict[str, object]:
    """Return a node with its role, label and the evidence for that label."""
    balance = balances.get(address, 0.0) if role not in ("source", "sink") else None
    if node == OTHER_HOLDERS:
        label, basis, source = "other addresses", "aggregate", "addresses outside the drawn set"
        source_url = None
    elif role in ("source", "sink"):
        label = _BOUNDARY_LABEL.get(address, "burn address")
        basis, source_url = "chain_convention", None
        source = (
            "zero-address convention: EIP-20 says a mint SHOULD emit a Transfer from 0x0"
            if role == "source"
            else "burn convention: a Transfer to the zero or a configured dead address"
        )
    elif address in evidence.labels:
        item = evidence.labels[address]
        label, basis, source, source_url = item.label, item.source_type, item.source, item.source_url
    else:
        label, basis, source = f"{address[:6]}...{address[-4:]}", "no_role_evidence", "no role rule applies"
        source_url = None
    return {
        "id": node,
        "address": address if node != OTHER_HOLDERS else None,
        "role": role,
        "label": label,
        "basis": basis,
        "source": source,
        "source_url": source_url,
        "checked": evidence.labels[address].checked if address in evidence.labels else None,
        "balance": balance,
        "share": balance / supply if (balance is not None and supply) else None,
        "volume": 0.0,
    }


def residual_split(edges: Collection[Mapping[str, object]]) -> dict[str, float]:
    """Split residual volume into holder-to-holder and intermediary-touching parts."""
    split = {"between_holders": 0.0, "via_intermediary": 0.0}
    for edge in edges:
        if edge["category"] != "residual":
            continue
        key = "via_intermediary" if edge["via_intermediary"] else "between_holders"
        split[key] += float(edge["amount"])  # type: ignore[arg-type]
    return split
