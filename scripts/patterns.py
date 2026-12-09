"""Event-level patterns that inflate recorded turnover, for every asset-month with an event file.

For each data/events_<month>/<SYMBOL>.csv (pipeline export with its category column):

  round_trip       a creation to address x and a destruction from x of the same raw amount later in
                   the same transaction (a mint that is burned before the transaction ends)
  double_redeem    an issuer-linked transfer into issuer address i followed by a destruction from i of
                   the same raw amount, in the same transaction or later in the month; a second pass
                   also accepts one destruction equal to the exact sum of two to four earlier deposits
                   (one redemption logged twice)
  residual_to_exit a residual transfer of amount a to address y, followed within WINDOW by a transfer
                   from y of the same raw amount to the zero/dead address or to an issuer address; a
                   second pass accepts one exit equal to the exact sum of two to four residual inflows
                   (residual volume that leaves supply within minutes). The exit transfer may itself be
                   part of another match.

Each event joins at most one match of each kind. Output: docs/patterns_<month>.json and a table on
stdout. Standard library only; amounts are exact integers.
"""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ZERO = "0x0000000000000000000000000000000000000000"
DEAD = "0x000000000000000000000000000000000000dead"
B = {ZERO, DEAD}
WINDOW = timedelta(hours=1)


def ts(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ")


def key(r: dict) -> tuple[int, int]:
    return int(r["block_number"]), int(r["log_index"])


def analyse(path: Path, issuers: set[str], supply: Decimal) -> dict:
    rows = list(csv.DictReader(open(path)))
    if not rows:
        return {"n_all": 0}
    scale = None
    for i, r in enumerate(rows):
        r["i"], r["raw"], r["f"], r["to"], r["t"] = (
            i,
            int(r["raw_amount"]),
            r["from_address"].lower(),
            r["to_address"].lower(),
            ts(r["block_time"]),
        )
        if scale is None and Decimal(r["amount"]) != 0:
            scale = Decimal(r["raw_amount"]) / Decimal(r["amount"])
    order = sorted(rows, key=key)
    used_pair: set[int] = set()  # events consumed by round_trip / double_redeem
    used_res: set[int] = set()  # residual events consumed by residual_to_exit
    out = {"round_trip": [], "double_redeem": [], "residual_to_exit": []}

    by_tx = defaultdict(list)
    for r in order:
        by_tx[r["tx_hash"]].append(r)
    for tx, evs in by_tx.items():
        for c in evs:
            if c["category"] != "creation" or c["i"] in used_pair:
                continue
            for d in evs:
                if (
                    d["category"] == "destruction"
                    and d["i"] not in used_pair
                    and d["f"] == c["to"]
                    and d["raw"] == c["raw"]
                    and key(d) > key(c)
                ):
                    used_pair |= {c["i"], d["i"]}
                    out["round_trip"].append({"tx": tx, "address": c["to"], "raw": c["raw"]})
                    break

    for d in order:
        if d["category"] != "destruction" or d["i"] in used_pair or d["f"] not in issuers:
            continue
        cands = [
            r
            for r in order
            if r["category"] == "issuer_linked"
            and r["i"] not in used_pair
            and r["to"] == d["f"]
            and r["raw"] == d["raw"]
            and key(r) < key(d)
        ]
        if cands:
            dep = cands[-1]
            used_pair |= {dep["i"], d["i"]}
            out["double_redeem"].append(
                {
                    "deposit_tx": [dep["tx_hash"]],
                    "burn_tx": d["tx_hash"],
                    "issuer": d["f"],
                    "raw": d["raw"],
                    "same_tx": dep["tx_hash"] == d["tx_hash"],
                    "lag_s": (d["t"] - dep["t"]).total_seconds(),
                    "summed": 1,
                }
            )

    def exits_from(y):
        return [e for e in order if e["f"] == y and (e["to"] in B or e["to"] in issuers)]

    for r in order:
        if r["category"] != "residual" or r["i"] in used_res:
            continue
        for e in exits_from(r["to"]):
            if e["raw"] == r["raw"] and key(e) > key(r) and e["t"] - r["t"] <= WINDOW:
                used_res.add(r["i"])
                out["residual_to_exit"].append(
                    {
                        "tx": [r["tx_hash"]],
                        "exit_tx": e["tx_hash"],
                        "via": r["to"],
                        "raw": r["raw"],
                        "exit": "burn" if e["to"] in B else "issuer",
                        "lag_s": (e["t"] - r["t"]).total_seconds(),
                        "summed": 1,
                    }
                )
                break

    def subset(cands, target):
        for k in range(2, 5):
            for combo in combinations(cands, k):
                if sum(c["raw"] for c in combo) == target:
                    return combo
        return None

    for e in order:
        if e["category"] == "destruction" and e["f"] in issuers and e["i"] not in used_pair:
            cands = [
                r
                for r in order
                if r["i"] not in used_pair
                and r["category"] == "issuer_linked"
                and r["to"] == e["f"]
                and key(r) < key(e)
            ][-12:]
            hit = subset(cands, e["raw"])
            if hit:
                used_pair |= {c["i"] for c in hit} | {e["i"]}
                out["double_redeem"].append(
                    {
                        "deposit_tx": [c["tx_hash"] for c in hit],
                        "burn_tx": e["tx_hash"],
                        "issuer": e["f"],
                        "raw": e["raw"],
                        "same_tx": False,
                        "lag_s": (e["t"] - hit[0]["t"]).total_seconds(),
                        "summed": len(hit),
                    }
                )
        if e["to"] in B or e["to"] in issuers:
            cands = [
                r
                for r in order
                if r["i"] not in used_res
                and r["category"] == "residual"
                and r["to"] == e["f"]
                and key(r) < key(e)
                and e["t"] - r["t"] <= WINDOW
            ][-12:]
            hit = subset(cands, e["raw"])
            if hit:
                used_res |= {c["i"] for c in hit}
                out["residual_to_exit"].append(
                    {
                        "tx": [c["tx_hash"] for c in hit],
                        "exit_tx": e["tx_hash"],
                        "via": e["f"],
                        "raw": e["raw"],
                        "exit": "burn" if e["to"] in B else "issuer",
                        "lag_s": (e["t"] - hit[0]["t"]).total_seconds(),
                        "summed": len(hit),
                    }
                )

    vol = defaultdict(int)
    for r in rows:
        vol[r["category"]] += r["raw"]
    vall = sum(vol.values())
    rt = sum(x["raw"] for x in out["round_trip"])
    dr = sum(x["raw"] for x in out["double_redeem"])
    rx = sum(x["raw"] for x in out["residual_to_exit"])
    d = lambda raw: Decimal(raw) / scale
    res = {
        "n_all": len(rows),
        "v_all": str(d(vall)),
        "v_res": str(d(vol["residual"])),
        "v_creation": str(d(vol["creation"])),
        "t_all": float(d(vall) / supply),
        "t_res": float(d(vol["residual"]) / supply),
        "round_trip": {
            "n": len(out["round_trip"]),
            "volume_one_leg": str(d(rt)),
            "share_of_v_all": float(2 * rt / vall),
            "share_of_creation": float(rt / vol["creation"]) if vol["creation"] else None,
            "points": float(2 * d(rt) / supply * 100),
            "addresses": sorted({x["address"] for x in out["round_trip"]}),
        },
        "double_redeem": {
            "n": len(out["double_redeem"]),
            "n_deposits": sum(x["summed"] for x in out["double_redeem"]),
            "same_tx": sum(x["same_tx"] for x in out["double_redeem"]),
            "volume_one_leg": str(d(dr)),
            "share_of_v_all": float(2 * dr / vall),
            "points": float(d(dr) / supply * 100),
            "max_lag_h": max([x["lag_s"] for x in out["double_redeem"]], default=0) / 3600,
        },
        "residual_to_exit": {
            "n_exits": len(out["residual_to_exit"]),
            "n_events": sum(x["summed"] for x in out["residual_to_exit"]),
            "volume": str(d(rx)),
            "share_of_v_res": float(rx / vol["residual"]) if vol["residual"] else None,
            "receivers": sorted({x["via"] for x in out["residual_to_exit"]}),
            "max_lag_min": max([x["lag_s"] for x in out["residual_to_exit"]], default=0) / 60,
        },
    }
    res["t_all_once"] = float((d(vall) - d(rt) - d(dr)) / supply)
    res["t_res_net"] = float((d(vol["residual"]) - d(rx)) / supply)
    res["matches"] = out
    return res


def main() -> None:
    panel = list(csv.DictReader(open(ROOT / "data/panel/panel.csv")))
    manifest = list(csv.DictReader(open(ROOT / "data/evidence/address_evidence.csv")))
    for folder in sorted(ROOT.glob("data/events_*")):
        month = folder.name.split("_", 1)[1]
        result = {}
        for src in sorted(folder.glob("*.csv")):
            sym = src.stem
            row = next((r for r in panel if r["symbol"] == sym and r["window_start"].startswith(month)), None)
            if row is None or row["missing"]:
                continue
            issuers = {
                r["role_address"].lower()
                for r in manifest
                if r["token_symbol"] == sym and r["claimed_role"] == "issuer"
            }
            result[sym] = analyse(src, issuers, Decimal(row["supply"]))
        (ROOT / "docs").mkdir(exist_ok=True)
        json.dump(result, open(ROOT / f"docs/patterns_{month}.json", "w"), indent=1)
        print(
            f"{'asset':7} {'n':>5} {'T_all':>9} {'T_once':>9} {'RT':>3} {'RT%Vall':>7} {'DR':>3} {'DR%Vall':>7} {'T_res':>8} {'RXev':>4} {'RX%Vres':>7} {'T_resnet':>8}"
        )
        for s, r in result.items():
            if not r["n_all"]:
                print(f"{s:7} {0:>5}")
                continue
            rx = r["residual_to_exit"]["share_of_v_res"]
            print(
                f"{s:7} {r['n_all']:>5} {100 * r['t_all']:>8.2f}% {100 * r['t_all_once']:>8.2f}% {r['round_trip']['n']:>3} {100 * r['round_trip']['share_of_v_all']:>6.1f}% "
                f"{r['double_redeem']['n']:>3} {100 * r['double_redeem']['share_of_v_all']:>6.1f}% {100 * r['t_res']:>7.2f}% {r['residual_to_exit']['n_events']:>4} "
                f"{(100 * rx if rx is not None else float('nan')):>6.1f}% {100 * r['t_res_net']:>7.2f}%"
            )


if __name__ == "__main__":
    main()
