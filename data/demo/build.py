"""Build the synthetic SYNTH-FUND dataset.

**This data is synthetic. It was constructed, not observed.**

`rwa-liquidity`'s own sample (`data/sample/`) shows creation, destruction,
residual and unresolved transfers, but no documented issuer contract and no
pooling contract. Those are the two mechanisms the lifecycle view is built to
separate, so this script constructs one more asset, in exactly the same CSV
schema, that has both.

SYNTH-FUND is shaped on the redemption mechanics that real issuers document,
without copying any real address or amount:

* subscriptions are minted from the zero address to the investor;
* an instant redemption moves tokens from the investor to a documented manager
  contract and burns them in a second transfer of the same transaction;
* a manual redemption moves tokens to a documented recipient, which burns them;
* a lending pool holds about a quarter of supply on behalf of its depositors,
  and deposits and withdrawals are ordinary (residual) transfers;
* a few investors transfer to each other;
* one transfer runs from the zero address to the dead address, which the
  paper's rules cannot assign and leave unresolved.

The issuer and pool addresses are declared in `demo_addresses.toml`, in
`rwa-liquidity`'s known-addresses schema, with a label and a source beside each.

Run with `python data/demo/build.py`. The output is deterministic.
"""

from __future__ import annotations

import csv
import json
import random
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Final

import polars as pl
from rwa_liquidity.sources.classify import classify_transfers

HERE: Final = Path(__file__).parent

ASSET: Final = "ethereum:0x00000000000000000000000000000000000000f1"
SYMBOL: Final = "SYNTH-FUND"
NAME: Final = "Synthetic tokenized money-market fund"
SOURCE: Final = "synthetic_chain"

WINDOW_START: Final = datetime(2026, 6, 1, tzinfo=UTC)
WINDOW_END: Final = datetime(2026, 7, 1, tzinfo=UTC)
RETRIEVED: Final = WINDOW_END

ZERO: Final = "0x0000000000000000000000000000000000000000"
DEAD: Final = "0x000000000000000000000000000000000000dead"
MANAGER: Final = "0x00000000000000000000000000000000000fb001"
RECIPIENT: Final = "0x00000000000000000000000000000000000fb002"
POOL: Final = "0x00000000000000000000000000000000000fc001"

HOLDERS: Final = 30


def holder(n: int) -> str:
    """Return an obviously synthetic investor address."""
    return f"0x{0xF1000 + n:040x}"


def build() -> None:
    """Write the three CSVs, the address file and `dataset.json`."""
    rng = random.Random(20260601)

    balances: dict[str, float] = defaultdict(float)
    balances[POOL] = 25_000_000.0
    weights = [rng.paretovariate(1.3) for _ in range(HOLDERS)]
    scale = 75_000_000.0 / sum(weights)
    for n, weight in enumerate(weights, start=1):
        balances[holder(n)] = round(weight * scale, 2)

    events: list[tuple[datetime, str, str, float, int]] = []  # time, from, to, amount, pair id
    times = sorted(WINDOW_START + timedelta(minutes=rng.randrange(1, 29 * 24 * 60)) for _ in range(64))
    clock = iter(times)

    def amount(low: float, high: float) -> float:
        return round(rng.uniform(low, high) / 1_000) * 1_000.0

    def investor() -> str:
        return holder(rng.randint(1, HOLDERS))

    pair = 0
    for _ in range(8):  # subscriptions
        events.append((next(clock), ZERO, investor(), amount(500_000, 4_000_000), 0))
    for _ in range(6):  # instant redemptions: investor -> manager -> burn
        pair += 1
        who, size, when = investor(), amount(300_000, 2_500_000), next(clock)
        events += [(when, who, MANAGER, size, pair), (when, MANAGER, ZERO, size, pair)]
    for _ in range(2):  # manual redemptions: investor -> recipient -> burn
        pair += 1
        who, size, when = investor(), amount(1_000_000, 3_000_000), next(clock)
        events += [
            (when, who, RECIPIENT, size, pair),
            (when + timedelta(hours=20), RECIPIENT, ZERO, size, pair),
        ]
    for _ in range(5):  # deposits into the pool
        events.append((next(clock), investor(), POOL, amount(200_000, 1_500_000), 0))
    for _ in range(3):  # withdrawals from the pool
        events.append((next(clock), POOL, investor(), amount(200_000, 1_000_000), 0))
    for _ in range(6):  # investor-to-investor transfers
        a, b = rng.sample(range(1, HOLDERS + 1), 2)
        events.append((next(clock), holder(a), holder(b), amount(50_000, 600_000), 0))
    events.append((next(clock), ZERO, DEAD, 1_000.0, 0))  # unresolved by construction

    events.sort(key=lambda e: e[0])
    rows = []
    hashes: dict[int, str] = {}
    redeemed: dict[int, float] = {}
    for index, (when, sender, recipient, requested, pair_id) in enumerate(events):
        # An investor cannot send more than it holds, and the burn that completes
        # a redemption burns exactly what the issuer contract received.
        if pair_id and sender in (MANAGER, RECIPIENT):
            size = redeemed[pair_id]
        elif sender not in (ZERO, DEAD):
            size = min(requested, round(balances[sender], 2))
        else:
            size = requested
        if pair_id and sender not in (MANAGER, RECIPIENT):
            redeemed[pair_id] = size
        balances[sender] -= size if sender not in (ZERO, DEAD) else 0.0
        balances[recipient] += size if recipient not in (ZERO, DEAD) else 0.0
        if pair_id:
            tx = hashes.setdefault(pair_id, f"0x{0xF1F000 + pair_id:064x}")
            log = 1 if sender in (MANAGER, RECIPIENT) else 0
        else:
            tx, log = f"0x{0xF1A000 + index:064x}", 0
        rows.append(
            {
                "asset_uid": ASSET,
                "source": SOURCE,
                "retrieved_at": RETRIEVED.isoformat(),
                "block_time": when.isoformat(),
                "tx_hash": tx,
                "log_index": log,
                "from_address": sender,
                "to_address": recipient,
                "amount": size,
                "amount_usd": size,
            }
        )

    frame = classify_transfers(pl.DataFrame(rows), issuer_addresses=[MANAGER, RECIPIENT], asset_uid=ASSET)
    frame.write_csv(HERE / "transfer_events.csv")

    closing = {a: round(b, 2) for a, b in balances.items() if b > 0.005}
    supply = round(sum(closing.values()), 2)
    with (HERE / "holder_balances.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["asset_uid", "source", "retrieved_at", "as_of", "address", "balance", "balance_usd"])
        for address, balance in sorted(closing.items(), key=lambda item: -item[1]):
            writer.writerow(
                [ASSET, SOURCE, RETRIEVED.isoformat(), WINDOW_END.isoformat(), address, balance, balance]
            )

    with (HERE / "asset_snapshots.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "asset_uid",
                "source",
                "symbol",
                "name",
                "total_supply",
                "market_value_usd",
                "price_usd",
                "holder_count",
                "retrieved_at",
                "as_of",
                "decimals",
            ]
        )
        writer.writerow(
            [
                ASSET,
                SOURCE,
                SYMBOL,
                NAME,
                supply,
                supply,
                1.0,
                len(closing),
                RETRIEVED.isoformat(),
                WINDOW_END.isoformat(),
                6,
            ]
        )

    meta = {
        "synthetic": True,
        "window": [WINDOW_START.isoformat(), WINDOW_END.isoformat()],
        "descriptions": {
            SYMBOL: (
                "Constructed to show every mechanism at once: subscriptions, instant and manual "
                "redemptions through documented issuer contracts, a lending pool holding a quarter "
                "of supply, a few investor-to-investor transfers and one unresolved transfer."
            )
        },
    }
    (HERE / "dataset.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    build()
