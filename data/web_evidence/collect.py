"""Collect Web evidence for the address roles in rwa-liquidity's registry.

Standard library only. For every issuer documentation page cited in the
registry it records (1) the live page now, (2) every Internet Archive capture
listed by the CDX API between 2024-01 and today, and (3) for every capture
whose content digest differs from the previous one, which registry addresses
appear in the archived HTML. It also requests the Etherscan page of each
explorer-labelled address and records the HTTP status and the public name tag
if one is present in the HTML.

Output: out/ (results.json, cdx_*.json, pages/*.html.gz). Run: python3 collect.py
"""

import gzip
import hashlib
import json
import os
import re
import time
import urllib.parse
import urllib.request
from datetime import UTC, datetime

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
os.makedirs(os.path.join(OUT, "pages"), exist_ok=True)

PAGES = {
    "ondo": (
        "https://docs.ondo.finance/addresses",
        "OUSG",
        [
            "0x93358db73b6cd4b98d89c8f5f230e81a95c2643a",
            "0x2826989983e3a66f0622132d019c2ae173eb6a43",
            "0x72be8c14b7564f7a61ba2f6b7e50d18dc1d4b63d",
            "0xf16c188c2d411627d39655a60409ec6707d3d5e8",
            "0x3501883a646f1f8417bcb62162372550954d618f",
        ],
    ),
    "superstate": (
        "https://docs.superstate.com/investors/smart-contracts",
        "USTB",
        ["0x4c21b7577c8fe8b0b0669165ee7c8f67fa1454cf"],
    ),
    "circle": (
        "https://developers.circle.com/tokenized/usyc/smart-contracts",
        "USYC",
        [
            "0xee35f963bfc71b51ec95147f26c030d674ea30e6",
            "0x5dbeccecebcdc2ce3258f6e638373d2923560c7d",
            "0x5c73e1cfdd85b7f1d608f7f7736fc8c653513b7a",
            "0x5575a88bec5b47ce8d270f6a4f2418865f16afd5",
        ],
    ),
    "midas": (
        "https://docs.midas.app/resources/smart-contracts-registry",
        "mTBILL",
        [
            "0x99361435420711723af805f08187c9e6bf796683",
            "0x569d7dccbf6923350521ecbc28a555a500c4f0ec",
            "0x9b2c5e30e3b1f6369fc746a1c1e47277396af15d",
            "0xac14a14f578c143625fc8f54218911e8f634184d",
            "0x0d89c1c4799353f3805a3e6c4e1cbbb83217d123",
        ],
    ),
}
EXPLORER = [
    "0xccadea5cc24204995a98daa056c37bd5207fd0c5",
    "0x151f7c3fb28bc6f858d67a5e298b7b4f57592b54",
    "0x000000000004444c5dc75cb358380d2e3de08a90",
    "0x3154cf16ccdb4c6d922629664174b904d80f2c35",
    "0x6522b05fe48d274f14559e0391be3675e6a1ac91",
    "0x69088d25a635d22dcbe7c4a5c7707b9cc64bd114",
    "0x1dd7950c266fb1be96180a8fdb0591f70200e018",
    "0x57f5e098cad7a3d1eed53991d4d66c45c9af7812",
    "0x569d7dccbf6923350521ecbc28a555a500c4f0ec",
    "0xdd82875f0840aad58a455a70b88eed9f59cec7c7",
    "0xba12222222228d8ba445958a75a0704d566bf2c8",
    "0x5c73e1cfdd85b7f1d608f7f7736fc8c653513b7a",
    "0x5575a88bec5b47ce8d270f6a4f2418865f16afd5",
    "0xdd50c053c096cb04a3e3362e2b622529ec5f2e8a",
]
MAX_SNAPSHOTS = 80


def now():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def get(url, tries=4, timeout=45):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                body = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    body = gzip.decompress(body)
                return r.status, r.geturl(), body
        except urllib.error.HTTPError as e:
            last = (e.code, url, e.read() if hasattr(e, "read") else b"")
            if e.code in (404, 403, 410):
                return last
        except Exception as e:  # network error
            last = (None, url, str(e).encode())
        time.sleep(3 * (i + 1))
    return last


def present(body, addrs):
    text = body.decode("utf-8", "replace").lower()
    return {a: (a in text) for a in addrs}


def save(name, body):
    path = os.path.join(OUT, "pages", name + ".html.gz")
    with gzip.open(path, "wb") as f:
        f.write(body)
    return os.path.relpath(path, OUT)


results = {"collected_at_start": now(), "user_agent": UA, "pages": {}, "explorer": {}}
for key, (url, asset, addrs) in PAGES.items():
    rec = {"url": url, "asset": asset, "addresses": addrs}
    st, final, body = get(url)
    rec["live"] = {
        "fetched_at": now(),
        "status": st,
        "final_url": final,
        "bytes": len(body),
        "sha256": hashlib.sha256(body).hexdigest(),
        "present": present(body, addrs),
        "file": save(f"{key}_live", body),
    }
    print(key, "live", st, len(body), sum(rec["live"]["present"].values()), "of", len(addrs), flush=True)
    bare = re.sub(r"^https?://", "", url)
    cdx_url = "https://web.archive.org/cdx/search/cdx?" + urllib.parse.urlencode(
        {"url": bare, "output": "json", "from": "2024", "fl": "timestamp,original,statuscode,digest,length"}
    )
    st, _, cbody = get(cdx_url, timeout=90)
    rows = []
    if st == 200:
        data = json.loads(cbody.decode() or "[]")
        rows = [dict(zip(data[0], r)) for r in data[1:]] if data else []
    with open(os.path.join(OUT, f"cdx_{key}.json"), "w") as f:
        json.dump({"query": cdx_url, "status": st, "fetched_at": now(), "rows": rows}, f, indent=1)
    rec["cdx"] = {"status": st, "n_captures": len(rows)}
    print(key, "cdx", st, len(rows), flush=True)
    snaps, prev = [], None
    for r in rows:
        if r.get("statuscode") != "200" or r["digest"] == prev:
            continue
        prev = r["digest"]
        snaps.append(r)
    rec["n_distinct_versions"] = len(snaps)
    if len(snaps) > MAX_SNAPSHOTS:  # keep first, last and evenly spaced ones
        step = len(snaps) / MAX_SNAPSHOTS
        snaps = [snaps[int(i * step)] for i in range(MAX_SNAPSHOTS)] + [snaps[-1]]
    rec["versions"] = []
    for r in snaps:
        surl = f"https://web.archive.org/web/{r['timestamp']}id_/{r['original']}"
        st, final, body = get(surl, timeout=60)
        v = {
            "timestamp": r["timestamp"],
            "digest": r["digest"],
            "archive_url": surl,
            "status": st,
            "bytes": len(body) if body else 0,
        }
        if st == 200:
            v["present"] = present(body, addrs)
            v["file"] = save(f"{key}_{r['timestamp']}", body)
        rec["versions"].append(v)
        print(key, r["timestamp"], st, sum(v.get("present", {}).values()) if st == 200 else "-", flush=True)
        time.sleep(1.5)
    results["pages"][key] = rec
    with open(os.path.join(OUT, "results.json"), "w") as f:
        json.dump(results, f, indent=1)

for a in EXPLORER:
    st, final, body = get(f"https://etherscan.io/address/{a}", tries=2)
    tag = None
    if st == 200:
        m = re.search(rb"<title>\s*([^<]*?)\s*</title>", body)
        tag = m.group(1).decode("utf-8", "replace") if m else None
    results["explorer"][a] = {"fetched_at": now(), "status": st, "title": tag}
    print("etherscan", a, st, tag, flush=True)
    time.sleep(2)

results["collected_at_end"] = now()
with open(os.path.join(OUT, "results.json"), "w") as f:
    json.dump(results, f, indent=1)
print("done", OUT)
