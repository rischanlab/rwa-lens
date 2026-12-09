"""Closing balances at the end of August 2026 for one asset, rebuilt from the full
Transfer history that EvmRpcSource scans (same scan, decode and plausibility path as
export_events.py, pinned at head 26086416). Exact decimals.

Usage: uv run python paper_aug2026_check/export_balances.py <asset_uid> <out.csv>
"""

from __future__ import annotations

import sys
from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal, getcontext

from rwa_liquidity.sources import (
    EvmRpcSource,
    issuer_addresses,
    load_defillama_registry,
    load_known_addresses,
)

HEAD = 26086416
END = datetime(2026, 9, 1, tzinfo=UTC)
ZERO = "0x0000000000000000000000000000000000000000"
getcontext().prec = 80


def main(uid: str, out: str) -> None:
    entry = next(e for e in load_defillama_registry() if e.ref.uid == uid)
    asset = entry.ref
    source = EvmRpcSource(head=HEAD, issuer_addresses=issuer_addresses(load_known_addresses()))
    try:
        head = source.head_block()
        decimals = int(source._token_facts(asset, refresh=False, block=head)["decimals"])
        logs = source._scan_logs(asset.address, head, refresh=False)
        records = source._drop_implausible(source._decode_logs(logs, refresh=False), asset)
    finally:
        source.close()
    bal = defaultdict(int)
    n = 0
    first = None
    for r in records:
        if r["block_time"] >= END:
            continue
        n += 1
        first = r["block"] if first is None else min(first, int(r["block"]))
        amt = int(r["raw_amount"])
        bal[r["from_address"].lower()] -= amt
        bal[r["to_address"].lower()] += amt
    scale = Decimal(10) ** decimals
    rows = sorted(((a, v) for a, v in bal.items() if a != ZERO and v != 0), key=lambda x: -x[1])
    neg = [a for a, v in rows if v < 0]
    with open(out, "w") as f:
        f.write("address,balance\n")
        for a, v in rows:
            f.write(f"{a},{format(Decimal(v) / scale, 'f')}\n")
    supply = sum(v for a, v in rows if v > 0)
    print(
        f"{entry.symbol} events_to_end={n} first_block={first} holders={len(rows)} negative={len(neg)} "
        f"sum_positive={format(Decimal(supply) / scale, 'f')} -> {out}"
    )


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
