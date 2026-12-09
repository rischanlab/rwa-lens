"""Ownership coverage: how much of the supply the retained holders represent.

Address concentration is computed against total supply. When a pooling
contract is excluded, the remaining shares no longer sum to one: they sum to
the retained coverage `C`, and

    HHI_ret = C^2 * HHI_cond

so a falling full-supply figure can come from a growing pool rather than from
more dispersed holders (the paper's Proposition 1). The view draws the excluded
contracts as containers whose contents are unknown, so this module returns the
supply split into those parts as well as the statistics.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from typing import Final

from rwa_liquidity.schema.types import BURN_ADDRESSES

__all__ = ["COVERAGE_FLOOR", "TOP_K", "coverage"]

#: Retained coverage below which conditional figures are withheld, as in the paper.
COVERAGE_FLOOR: Final = 0.5

#: How many of the largest retained balances the top-k shares sum.
TOP_K: Final = 10

_HHI_SCALE: Final = 10_000


def coverage(
    balances: Mapping[str, float],
    *,
    supply: float,
    exclude: Collection[str] = (),
    labels: Mapping[str, str] | None = None,
) -> dict[str, object]:
    """Return the coverage decomposition and the supply split for the coverage view.

    Args:
        balances: Closing balance per address.
        supply: The share denominator, normally total supply at the window end.
        exclude: Intermediary contracts to leave out of the retained population.
        labels: Display label per excluded address.

    Returns:
        `C`, the full, retained and conditional HHI and top-k shares, the
        `assessable` flag, and `parts`: the excluded contracts, the top-k retained
        holders and the rest of the retained supply, each as a share of supply.
    """
    if supply <= 0:
        raise ValueError(f"supply must be positive, got {supply}")
    labels = labels or {}
    excluded = {address.lower() for address in exclude}
    shares = {
        address.lower(): balance / supply
        for address, balance in balances.items()
        if balance > 0 and address.lower() not in BURN_ADDRESSES
    }
    retained = {address: share for address, share in shares.items() if address not in excluded}

    covered = sum(retained.values())
    assessable = covered >= COVERAGE_FLOOR
    h_ret = _HHI_SCALE * sum(share**2 for share in retained.values())
    ranked = sorted(retained.items(), key=lambda item: item[1], reverse=True)
    k_ret = sum(share for _, share in ranked[:TOP_K])

    parts: list[dict[str, object]] = [
        {
            "kind": "intermediary",
            "address": address,
            "label": labels.get(address, "excluded contract"),
            "share": share,
        }
        for address, share in sorted(shares.items(), key=lambda item: -item[1])
        if address in excluded
    ]
    parts += [
        {"kind": "top", "address": address, "rank": rank, "share": share}
        for rank, (address, share) in enumerate(ranked[:TOP_K], start=1)
    ]
    rest = sum(share for _, share in ranked[TOP_K:])
    if rest > 0:
        parts.append({"kind": "rest", "holders": len(ranked) - TOP_K, "share": rest})

    return {
        "holders": len(shares),
        "retained_holders": len(retained),
        "coverage": covered,
        "h_all": _HHI_SCALE * sum(share**2 for share in shares.values()),
        "h_ret": h_ret,
        "h_cond": h_ret / covered**2 if assessable else None,
        "k_all": sum(sorted(shares.values(), reverse=True)[:TOP_K]),
        "k_ret": k_ret,
        "k_cond": k_ret / covered if assessable else None,
        "assessable": assessable,
        "parts": parts,
    }
