"""Write the files behind the page's "Check it yourself" and "Evidence registry" sections.

Inputs (all committed):
  data/panel/panel.csv                    the published panel
  data/events_<month>/<SYMBOL>.csv        every Transfer event of an asset-month, exported by the
                                          pipeline with its category column
  data/evidence/address_evidence.csv      the evidence manifest
  data/web_evidence/results.json          live and archived copies of the issuer pages
                                          (written by data/web_evidence/collect.py)

Outputs:
  site/data/events/<SYMBOL>_<month>.csv   copies of the event files, byte for byte
  site/data/checks.json                   panel rows, issuer lists, decimals and SHA-256 per file
  site/data/evidence.json                 manifest rows joined with the archive history
  site/data/address_evidence.csv          copy of the manifest
  site/data/SHA256SUMS                    hashes of every file under site/data

Standard library only. Run from the repository root: python scripts/build_checks.py
"""

from __future__ import annotations

import csv
import hashlib
import json
import shutil
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site" / "data"
BLOCKS = {"2026-08": (25656293, 25878704)}
CATS = ["creation", "destruction", "issuer_linked", "residual", "unresolved"]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def decimals_of(path: Path, fallback: int = 18) -> int:
    """Token decimals implied by the file itself: raw_amount = amount * 10**d."""
    for r in csv.DictReader(open(path)):
        raw, amt = Decimal(r["raw_amount"]), Decimal(r["amount"])
        if amt != 0:
            for d in range(0, 37):
                if amt * (Decimal(10) ** d) == raw:
                    return d
            raise SystemExit(f"{path}: cannot infer decimals")
    return fallback


def num(x: str):
    if x in ("", None):
        return None
    v = float(x)
    return int(v) if v.is_integer() and abs(v) < 2**53 else v


def main() -> None:
    panel = list(csv.DictReader(open(ROOT / "data/panel/panel.csv")))
    manifest = list(csv.DictReader(open(ROOT / "data/evidence/address_evidence.csv")))
    (SITE / "events").mkdir(parents=True, exist_ok=True)
    files, months = {}, []
    for folder in sorted(ROOT.glob("data/events_*")):
        month = folder.name.split("_", 1)[1]
        for src in sorted(folder.glob("*.csv")):
            sym = src.stem
            row = next((r for r in panel if r["symbol"] == sym and r["window_start"].startswith(month)), None)
            if row is None or row["missing"]:
                continue
            dst = SITE / "events" / f"{sym}_{month}.csv"
            shutil.copyfile(src, dst)
            rel = f"events/{dst.name}"
            n_rows = sum(1 for _ in open(dst)) - 1
            files[rel] = {"sha256": sha256(dst), "rows": n_rows, "source": str(src.relative_to(ROOT))}
            roles = [r for r in manifest if r["token_symbol"] == sym]
            months.append(
                {
                    "symbol": sym,
                    "uid": row["asset_uid"],
                    "month": month,
                    "file": rel,
                    "decimals": decimals_of(src),
                    "blocks": list(BLOCKS[month]),
                    "n_all": n_rows,
                    "issuers": [r["role_address"] for r in roles if r["claimed_role"] == "issuer"],
                    "roles": [
                        {"address": r["role_address"], "label": r["label"], "role": r["claimed_role"]}
                        for r in roles
                    ],
                    "panel": {
                        **{f"n_{c}": num(row[f"n_{c}"]) for c in CATS},
                        **{f"v_{c}": row[f"v_{c}"] for c in CATS},
                        "n_all": num(row["n_all"]),
                        "supply": num(row["supply"]),
                        "t_all": num(row["t_all"]),
                        "t_res": num(row["t_res"]),
                    },
                }
            )
    json.dump(
        {
            "note": "Every file listed here is served next to the page; its hash is also in SHA256SUMS.",
            "files": files,
            "event_months": months,
        },
        open(SITE / "checks.json", "w"),
        indent=1,
    )

    web = json.load(open(ROOT / "data/web_evidence/results.json"))
    by_url = {rec["url"]: rec for rec in web["pages"].values()}
    roles = []
    for r in manifest:
        out = dict(r)
        out["last_checked"] = r["accessed_at"]
        rec = by_url.get(r["primary_url"])
        if rec:
            addr = r["role_address"].lower()
            versions = [
                {
                    "timestamp": v["timestamp"],
                    "archive_url": v["archive_url"].replace("id_/", "/"),
                    "present": v.get("present", {}).get(addr) if v.get("status") == 200 else None,
                }
                for v in rec.get("versions", [])
            ]
            readable = [v for v in versions if v["present"] is not None]
            listed = [v for v in readable if v["present"]]
            live = rec.get("live", {})
            if live.get("status") == 200:
                live_txt = (
                    "listed on the live page" if live.get("present", {}).get(addr) else "not on the live page"
                )
            else:
                live_txt = f"live page refused the automated check (HTTP {live.get('status')})"
            if listed:
                first, last = listed[0]["timestamp"], listed[-1]["timestamp"]
                span = (
                    f"{first[:4]}-{first[4:6]}"
                    if first[:6] == last[:6]
                    else f"{first[:4]}-{first[4:6]} to {last[:4]}-{last[4:6]}"
                )
                summary = f"in {len(listed)} of {len(readable)} archived versions ({span}); {live_txt} on {live.get('fetched_at', '')[:10]}"
            else:
                summary = f"in none of {len(readable)} archived versions; {live_txt}"
            out["web_history"] = {
                "versions": versions,
                "summary": summary,
                "n_captures": rec["cdx"]["n_captures"],
            }
        elif r["evidence_type"] == "explorer_label":
            ex = web.get("explorer", {}).get(r["role_address"].lower())
            if ex:
                tag = ex["title"].split(" | ")[0] if ex.get("title") and " | Address" in ex["title"] else None
                out["web_history"] = {
                    "versions": [],
                    "summary": f"Etherscan page title on {ex['fetched_at'][:10]}: "
                    + (f"“{tag}”" if tag else "no name tag"),
                }
        roles.append(out)
    json.dump(
        {
            "collected": [web["collected_at_start"], web["collected_at_end"]],
            "note": "Evidence types follow the manifest. Archive marks come from Internet Archive captures of the cited page "
            "listed by its CDX API since January 2024; a version is a capture whose content digest differs from the previous "
            "capture's. An address counts as listed when its hexadecimal string appears in the captured HTML, ignoring case. "
            "Collected with data/web_evidence/collect.py.",
            "roles": roles,
        },
        open(SITE / "evidence.json", "w"),
        indent=1,
    )
    shutil.copyfile(ROOT / "data/evidence/address_evidence.csv", SITE / "address_evidence.csv")
    sums = [
        f"{sha256(p)}  {p.relative_to(SITE)}"
        for p in sorted(SITE.rglob("*"))
        if p.is_file() and p.name != "SHA256SUMS"
    ]
    (SITE / "SHA256SUMS").write_text("\n".join(sums) + "\n")
    print(f"{len(months)} event files, {len(roles)} registry rows, web history for {len(by_url)} pages")


if __name__ == "__main__":
    main()
