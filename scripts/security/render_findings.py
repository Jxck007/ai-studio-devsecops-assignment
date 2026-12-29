#!/usr/bin/env python3
"""Renders docs/security/findings.json into the findings register (markdown) and a before/after risk heatmap."""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[2]
F = json.loads((ROOT / "docs/security/findings.json").read_text())

rows = ["| ID | Finding | Asset | Severity | Evidence (before) | Business impact | Fix | Owner | Retest |", "|---|---|---|---|---|---|---|---|---|"]
for f in F:
    rows.append("| {id} | {title} | {asset} | {severity} | {evidence} | {business_impact} | {fix} | {owner} | {retest} |".format(**f))
(ROOT / "docs/security/findings-register.md").write_text(
    "# Findings register\n\nScope: the local demo stack in this repository only (synthetic users and data). "
    "Likelihood and impact are scored 1-5; the heatmap shows each finding before and after its fix.\n\n"
    "![Risk heatmap](risk-heatmap.png)\n\n" + "\n".join(rows) + "\n")

def grid(ax, key_l, key_i, title):
    colors = [[(l * i) for l in range(1, 6)] for i in range(1, 6)]
    ax.imshow(colors, cmap="RdYlGn_r", origin="lower", extent=(0.5, 5.5, 0.5, 5.5), vmin=1, vmax=25, alpha=0.55)
    cells = {}
    for f in F:
        cells.setdefault((f[key_l], f[key_i]), []).append(f["id"])
    for (l, i), ids in cells.items():
        ax.text(l, i, "\n".join(ids), ha="center", va="center", fontsize=8, fontweight="bold")
    ax.set_xticks(range(1, 6)); ax.set_yticks(range(1, 6))
    ax.set_xlabel("Likelihood"); ax.set_ylabel("Impact"); ax.set_title(title)
    ax.set_xlim(0.5, 5.5); ax.set_ylim(0.5, 5.5)
    for v in range(1, 5):
        ax.axhline(v + 0.5, color="white", lw=1); ax.axvline(v + 0.5, color="white", lw=1)

fig, axes = plt.subplots(1, 2, figsize=(12, 5.6))
grid(axes[0], "likelihood", "impact", "Before fixes (baseline commit)")
grid(axes[1], "res_likelihood", "res_impact", "After fixes (residual risk, retested)")
fig.suptitle("Risk heatmap - AI content studio demo (fictional)", fontsize=13)
fig.tight_layout()
fig.savefig(ROOT / "docs/security/risk-heatmap.png", dpi=130)
print("written")
