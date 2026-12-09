"""Command line: `rwa-lens build` writes the bundle, `rwa-lens fetch` collects real events."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

from rwa_lens.bundle import build_bundle, write_bundle

ROOT = Path.cwd()


def _build(args: argparse.Namespace) -> None:
    event_dirs = []
    for spec in args.events:
        directory, _, name = spec.partition("=")
        event_dirs.append((Path(directory), name or Path(directory).name))
    bundle = build_bundle(
        panel=None if args.no_panel else Path(args.panel),
        event_dirs=event_dirs,
        addresses=[Path(p) for p in args.addresses],
        manifest=None if args.no_manifest or not Path(args.manifest).exists() else Path(args.manifest),
        max_holders=args.max_holders,
    )
    write_bundle(bundle, Path(args.out))
    kinds: dict[str, int] = {}
    for asset in bundle["assets"]:
        kinds[asset["dataset"]] = kinds.get(asset["dataset"], 0) + 1
    summary = ", ".join(f"{n} from {k}" for k, n in kinds.items())
    attached = [
        f"{asset['symbol']} {month}"
        for asset in bundle["assets"]
        for month in sorted(asset.get("graphs", {}))
    ]
    note = f"; event data attached to {', '.join(attached)}" if attached else ""
    print(f"wrote {args.out}: {len(bundle['assets'])} assets ({summary}){note}")


def _fetch(args: argparse.Namespace) -> None:
    """Collect one asset-month of real transfers and balances through rwa-liquidity."""
    from rwa_liquidity.paper import months
    from rwa_liquidity.schema.asset import AssetRef
    from rwa_liquidity.sources import (
        EvmRpcSource,
        issuer_addresses,
        load_known_addresses,
    )

    window = months(args.month, args.month)[0]
    asset = AssetRef.parse(args.asset)
    source = EvmRpcSource(issuer_addresses=issuer_addresses(load_known_addresses()))
    try:
        snapshots = source.fetch_asset_snapshots([asset])
        transfers = source.fetch_transfers(asset, start=window.start, end=window.end)
        holders = source.fetch_holders(asset, as_of=window.end)
        reconciled = source.reconciliation_status().get(asset.uid)
    finally:
        source.close()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    snapshots.write_csv(out / "asset_snapshots.csv")
    transfers.write_csv(out / "transfer_events.csv")
    holders.write_csv(out / "holder_balances.csv")
    meta = {
        "synthetic": False,
        "window": [window.start.isoformat(), window.end.isoformat()],
        "asset": asset.uid,
        "reconciled": reconciled,
        "collected_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    (out / "dataset.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"wrote {transfers.height} transfers and {holders.height} balances to {out}")


def main(argv: list[str] | None = None) -> None:
    """Run the command line."""
    parser = argparse.ArgumentParser(prog="rwa-lens", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    build = commands.add_parser("build", help="write the page's data bundle")
    build.add_argument("--panel", default="data/panel/panel.csv", help="rwa-liquidity paper/panel.csv")
    build.add_argument("--no-panel", action="store_true", help="leave the panel out")
    build.add_argument(
        "--events",
        action="append",
        default=[],
        metavar="DIR[=NAME]",
        help="event-level directory in rwa-liquidity's sample schema (repeatable)",
    )
    build.add_argument(
        "--addresses",
        action="append",
        default=[],
        metavar="TOML",
        help="extra known-addresses file in rwa-liquidity's schema (repeatable)",
    )
    build.add_argument(
        "--manifest",
        default="data/evidence/address_evidence.csv",
        help="provenance manifest that overrides evidence read from registry comments (used if present)",
    )
    build.add_argument("--no-manifest", action="store_true", help="use registry comments only")
    build.add_argument("--max-holders", type=int, default=12)
    build.add_argument("--out", default="site/data/bundle.json")
    build.set_defaults(handler=_build)

    fetch = commands.add_parser("fetch", help="collect one real asset-month from an Ethereum node")
    fetch.add_argument("--asset", required=True, help="asset uid, e.g. ethereum:0x1b19...ee92")
    fetch.add_argument("--month", required=True, help="calendar month, YYYY-MM")
    fetch.add_argument("--out", required=True, help="directory to write the three CSVs to")
    fetch.set_defaults(handler=_fetch)

    args = parser.parse_args(argv)
    args.handler(args)


if __name__ == "__main__":
    main()
