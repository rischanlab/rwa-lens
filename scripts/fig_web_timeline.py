"""Journal paper figure: which issuer addresses each archived version of the issuer pages lists."""

import csv
import json
import sys
from datetime import date
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
out = Path(sys.argv[1])
web = json.load(open(ROOT / "data/web_evidence/results.json"))
man = list(csv.DictReader(open(ROOT / "data/evidence/address_evidence.csv")))
label = {(r["token_symbol"], r["role_address"].lower()): r["label"] for r in man}
d = lambda ts: date(int(ts[:4]), int(ts[4:6]), int(ts[6:8]))
plt.rcParams.update({"font.family": "serif", "font.size": 7.5, "axes.linewidth": 0.6})
rows = []
for key in ["ondo", "superstate", "circle", "midas"]:
    p = web["pages"][key]
    for a in p["addresses"]:
        rows.append((p["asset"], a, p))
fig, ax = plt.subplots(figsize=(6.6, 3.3))
for i, (asset, a, p) in enumerate(rows):
    y = len(rows) - 1 - i
    for v in p["versions"]:
        if v.get("status") != 200:
            continue
        on = v["present"][a]
        ax.scatter(
            [d(v["timestamp"])],
            [y],
            s=16,
            marker="o",
            facecolor="#0b0b0b" if on else "white",
            edgecolor="#0b0b0b",
            linewidth=0.7,
            zorder=3,
        )
    live = p["live"]
    ld = date(2026, 11, 30)
    if live["status"] == 200:
        ax.scatter(
            [ld],
            [y],
            s=26,
            marker="s",
            facecolor="#0b0b0b" if live["present"][a] else "white",
            edgecolor="#0b0b0b",
            linewidth=0.7,
            zorder=3,
        )
    else:
        ax.scatter([ld], [y], s=26, marker="x", color="#52514e", linewidth=0.9, zorder=3)
    lab = label.get((asset, a), a)
    ax.text(date(2023, 12, 20), y, f"{asset}  {a[:6]}…{a[-4:]}  {lab}", ha="right", va="center", fontsize=6.6)
ax.axvspan(date(2025, 12, 1), date(2026, 9, 1), color="#2a78d6", alpha=0.10, zorder=0, lw=0)
ax.text(
    date(2026, 4, 15),
    len(rows) - 0.35,
    "panel window",
    ha="center",
    va="bottom",
    fontsize=6.6,
    color="#1c5cab",
)
for b in [9.5, 8.5, 4.5]:
    ax.axhline(b, color="#e1e0d9", lw=0.6, zorder=1)
ax.set_ylim(-0.7, len(rows) - 0.1)
ax.set_xlim(date(2024, 1, 1), date(2026, 12, 31))
ax.set_yticks([])
ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 7]))
ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
for sp in ("top", "right", "left"):
    ax.spines[sp].set_visible(False)
ax.tick_params(length=2, width=0.5)
fig.subplots_adjust(left=0.47, right=0.99, top=0.95, bottom=0.1)
fig.savefig(out)
fig.savefig(out.with_suffix(".png"), dpi=300)
print(out, len(rows))
