"""Fig. 1 of the ICBDA paper: share of recorded Transfer volume removed by the rules before the
residual, X = 1 - V_res/V_all, for every asset-month of the panel with positive volume."""

import csv
import statistics as st
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs/figures/panel_x.pdf"
rows = [
    r
    for r in csv.DictReader(open(ROOT / "data/panel/panel.csv"))
    if not r["missing"] and r["v_all"] and float(r["v_all"]) > 0
]
by = {}
for r in rows:
    by.setdefault(r["symbol"], []).append(
        (r["window_start"][:7], 1 - float(r["v_residual"]) / float(r["v_all"]))
    )
order = sorted(by, key=lambda s: st.median(x for _, x in by[s]))
plt.rcParams.update({"font.family": "serif", "font.size": 7.5, "axes.linewidth": 0.6})
fig, ax = plt.subplots(figsize=(3.45, 2.35))
for i, s in enumerate(order):
    xs = [x * 100 for _, x in by[s]]
    ax.scatter(xs, [i] * len(xs), s=11, color="#2a78d6", alpha=0.55, linewidths=0, zorder=3)
    m = st.median(xs)
    ax.plot([m, m], [i - 0.32, i + 0.32], color="#0b0b0b", lw=1.4, zorder=4)
    ax.text(104, i, f"{len(xs)}", va="center", ha="left", fontsize=6.5, color="#52514e")
ax.set_yticks(range(len(order)), order)
ax.set_xlim(-2, 100)
ax.set_xlabel("Share of recorded volume removed before the residual (%)")
ax.grid(axis="x", color="#e1e0d9", lw=0.6, zorder=0)
ax.tick_params(length=2, width=0.5)
for sp in ("top", "right"):
    ax.spines[sp].set_visible(False)
ax.text(104, len(order) - 0.2, "months", fontsize=6.5, color="#52514e", ha="left", va="bottom")
fig.tight_layout(pad=0.3)
fig.savefig(out)
fig.savefig(out.with_suffix(".png"), dpi=300)
print(out, len(rows))
