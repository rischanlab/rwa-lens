"""The turnover decomposition as an ordered ladder of rule steps.

The paper reports total turnover `T_all` and residual turnover `T_res` for the
same asset, window and supply denominator, and summarises the gap as the
classification factor `F = V_all / V_res` and the excluded share
`X = 1 - V_res / V_all`. A reader shown only the two ends cannot tell which
rule moved the number. The ladder keeps every step: it starts from all recorded
transfers and removes one event category at a time, in the paper's order, so
each rung is the turnover that remains once that rule is applied.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

__all__ = ["CATEGORIES", "LADDER_ORDER", "decompose", "ladder"]

#: The paper's five event categories, in its order.
CATEGORIES: Final = ("creation", "destruction", "issuer_linked", "residual", "unresolved")

#: The order in which the ladder removes categories. Creation and destruction
#: follow the ERC-20 boundary convention and come first; issuer-linked depends
#: on documentation and comes next; unresolved records conflicts and comes last.
LADDER_ORDER: Final = ("creation", "destruction", "issuer_linked", "unresolved")


def _ratio(numerator: float, denominator: float | None) -> float | None:
    if denominator is None or denominator <= 0:
        return None
    return numerator / denominator


def decompose(volumes: Mapping[str, float], supply: float | None) -> dict[str, float | None]:
    """Return `T_all`, `T_res`, `F` and `X` from category volumes (the paper's eqs 1-5).

    Undefined quantities are `None`, never zero: `F` needs positive residual
    volume, `X` positive total volume, and both turnovers a positive supply.
    """
    v_all = sum(float(volumes.get(category, 0.0)) for category in CATEGORIES)
    v_res = float(volumes.get("residual", 0.0))
    return {
        "v_all": v_all,
        "v_res": v_res,
        "t_all": _ratio(v_all, supply),
        "t_res": _ratio(v_res, supply),
        "f": _ratio(v_all, v_res),
        "x": 1 - v_res / v_all if v_all > 0 else None,
    }


def ladder(volumes: Mapping[str, float], supply: float | None) -> list[dict[str, object]]:
    """Return the rungs from total to residual turnover, one per removed category.

    Each rung records the category removed, the turnover it accounted for, and
    the turnover left after it. The first rung is the total and the last equals
    `T_res`, so the rungs always add up. Without a positive supply there is no
    turnover to decompose and the ladder is empty.
    """
    if supply is None or supply <= 0:
        return []
    remaining = sum(float(volumes.get(category, 0.0)) for category in CATEGORIES) / supply
    rungs: list[dict[str, object]] = [
        {"step": "all", "removed": 0.0, "remaining": remaining},
    ]
    for category in LADDER_ORDER:
        removed = float(volumes.get(category, 0.0)) / supply
        remaining -= removed
        rungs.append({"step": category, "removed": removed, "remaining": max(remaining, 0.0)})
    return rungs
