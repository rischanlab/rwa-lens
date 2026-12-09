"""Export the address evidence manifest in the reviewers' column layout.

    python scripts/export_evidence.py

Reads `data/evidence/address_evidence.csv` and writes
`docs/ADDRESS_EVIDENCE_EXPORT.csv`. `manifest_hash` is the SHA-256 of the
manifest file the row came from, so a reader can tell which version was used.
`affected_transfer_volume` is `unknown` for every row: the monthly panel gives
category totals only, so the volume that touched a particular address is not
observed. Empty dates are written as `unknown`, never guessed.
"""

from __future__ import annotations

import csv
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "data/evidence/address_evidence.csv"
OUT = ROOT / "docs/ADDRESS_EVIDENCE_EXPORT.csv"
COLUMNS = [
    "chain",
    "token_contract",
    "token_symbol",
    "role_address",
    "claimed_role",
    "label",
    "evidence_type",
    "primary_url",
    "archived_url",
    "accessed_at",
    "valid_from",
    "valid_to",
    "manifest_hash",
    "verification_status",
    "affected_transfer_volume",
    "notes",
]


def main() -> None:
    digest = hashlib.sha256(MANIFEST.read_bytes()).hexdigest()
    rows = list(csv.DictReader(MANIFEST.open(newline="")))
    with OUT.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=COLUMNS)
        writer.writeheader()
        for row in rows:
            out = {k: (row.get(k) or "unknown") for k in COLUMNS}
            out["manifest_hash"] = f"sha256:{digest}"
            out["affected_transfer_volume"] = "unknown"
            out["notes"] = row.get("notes", "")
            writer.writerow(out)
    print(f"{len(rows)} rows -> {OUT.relative_to(ROOT)} (manifest sha256 {digest[:12]}...)")


if __name__ == "__main__":
    main()
