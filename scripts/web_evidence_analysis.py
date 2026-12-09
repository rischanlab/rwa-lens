"""Numbers for the journal paper's Web-evidence analysis.

1. Temporal attestation: for every issuer role documented on an issuer page, the panel months
   (Dec 2025 to Aug 2026) that Internet Archive captures bracket: a capture on or before the first
   day of the month lists the address, the first capture after the month's last day lists it too,
   and no capture in between omits it.
2. Evidence policies: residual turnover for August 2026 when the issuer list keeps only roles that
   meet a given evidence standard (events reclassified with the pipeline's precedence).

Writes docs/web_evidence_2026-08.json and prints tables. Standard library only.
"""

import csv
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ZERO, DEAD = "0x0000000000000000000000000000000000000000", "0x000000000000000000000000000000000000dead"
MONTHS = ["2025-12", "2026-01", "2026-02", "2026-03", "2026-04", "2026-05", "2026-06", "2026-07", "2026-08"]


def month_bounds(m):
    y, mo = int(m[:4]), int(m[5:])
    start = date(y, mo, 1)
    end = date(y + (mo == 12), mo % 12 + 1, 1)  # first day of next month
    return start, end


def d(ts):
    return date(int(ts[:4]), int(ts[4:6]), int(ts[6:8]))


def attested_months(versions, addr):
    caps = [(d(v["timestamp"]), v["present"][addr]) for v in versions if v.get("status") == 200]
    caps.sort()
    out = []
    for m in MONTHS:
        s, e = month_bounds(m)
        before = [p for t, p in caps if t <= s]
        after = [p for t, p in caps if t >= e]
        inside = [p for t, p in caps if s < t < e]
        if before and after and before[-1] and after[0] and all(inside):
            out.append(m)
    return out


def classify(f, t, issuers):
    fb, tb = f in (ZERO, DEAD), t in (ZERO, DEAD)
    if fb and tb:
        return "unresolved"
    if fb:
        return "creation"
    if tb:
        return "destruction"
    if f in issuers or t in issuers:
        return "issuer_linked"
    return "residual"


def main():
    web = json.load(open(ROOT / "data/web_evidence/results.json"))
    manifest = list(csv.DictReader(open(ROOT / "data/evidence/address_evidence.csv")))
    by_url = {p["url"]: p for p in web["pages"].values()}
    att = {}
    print("Temporal attestation of issuer roles on issuer pages (months of 9)")
    for r in manifest:
        if r["claimed_role"] != "issuer" or r["primary_url"] not in by_url:
            continue
        page = by_url[r["primary_url"]]
        a = r["role_address"].lower()
        ms = attested_months(page["versions"], a)
        listed = [v["timestamp"][:8] for v in page["versions"] if v.get("status") == 200 and v["present"][a]]
        att[(r["token_symbol"], a)] = {
            "months": ms,
            "first_listed": listed[0] if listed else None,
            "last_listed": listed[-1] if listed else None,
            "live": page["live"]["present"].get(a) if page["live"]["status"] == 200 else None,
            "evidence_type": r["evidence_type"],
            "label": r["label"],
        }
        print(
            f"  {r['token_symbol']:6} {a[:10]} {r['evidence_type']:27} months={len(ms)} first={listed[0] if listed else '-'} last={listed[-1] if listed else '-'} live={att[(r['token_symbol'], a)]['live']}"
        )

    panel = {
        r["symbol"]: r
        for r in csv.DictReader(open(ROOT / "data/panel/panel.csv"))
        if r["window_start"].startswith("2026-08")
    }
    policies = {
        "registry": lambda r, a: True,
        "issuer_page_live_or_archived": lambda r, a: r["evidence_type"].startswith("official_issuer"),
        "attested_in_month": lambda r, a: "2026-08" in att.get((r["token_symbol"], a), {}).get("months", []),
        "none": lambda r, a: False,
    }
    res = {}
    print("\nResidual turnover, August 2026, by evidence policy for the issuer list (%)")
    print(f"  {'asset':7}" + "".join(f"{k:>30}" for k in policies) + "   issuer-linked share of V_all")
    for f in sorted((ROOT / "data/events_2026-08").glob("*.csv")):
        sym = f.stem
        rows = list(csv.DictReader(open(f)))
        if not rows:
            continue
        S = Decimal(panel[sym]["supply"])
        dec = None
        for x in rows:
            if Decimal(x["amount"]):
                dec = Decimal(x["raw_amount"]) / Decimal(x["amount"])
                break
        roles = [r for r in manifest if r["token_symbol"] == sym and r["claimed_role"] == "issuer"]
        out = {}
        for name, keep in policies.items():
            iss = {r["role_address"].lower() for r in roles if keep(r, r["role_address"].lower())}
            vres = sum(
                int(x["raw_amount"])
                for x in rows
                if classify(x["from_address"].lower(), x["to_address"].lower(), iss) == "residual"
            )
            out[name] = float(Decimal(vres) / dec / S)
        vall = sum(int(x["raw_amount"]) for x in rows)
        vil = sum(int(x["raw_amount"]) for x in rows if x["category"] == "issuer_linked")
        # issuer-linked volume by the evidence type of the issuer address involved
        by_type = {}
        for x in rows:
            if x["category"] != "issuer_linked":
                continue
            for r in roles:
                a = r["role_address"].lower()
                if a in (x["from_address"].lower(), x["to_address"].lower()):
                    by_type[r["evidence_type"]] = by_type.get(r["evidence_type"], 0) + int(x["raw_amount"])
                    break
        res[sym] = {
            "t_res": out,
            "issuer_linked_share": vil / vall,
            "issuer_linked_by_type": {k: v / vall for k, v in by_type.items()},
        }
        print(
            f"  {sym:7}"
            + "".join(f"{100 * out[k]:>30.2f}" for k in policies)
            + f"   {100 * vil / vall:.1f}%  {', '.join(f'{k}={100 * v / vall:.1f}%' for k, v in by_type.items())}"
        )
    json.dump(
        {"attestation": {f"{k[0]}:{k[1]}": v for k, v in att.items()}, "policies": res},
        open(ROOT / "docs/web_evidence_2026-08.json", "w"),
        indent=1,
    )


if __name__ == "__main__":
    main()
