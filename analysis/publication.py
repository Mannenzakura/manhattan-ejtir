"""Render TRB/journal-grade vector (PDF) and 600-dpi raster (PNG) figures."""
from pathlib import Path
import csv
import math
import re

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
from matplotlib.colors import SymLogNorm
from mpl_toolkits.axes_grid1.inset_locator import inset_axes, mark_inset

R = Path(__file__).resolve().parents[1]
A = R / "analysis"
P = R / "paper_materials"
F = P / "figures"
F.mkdir(exist_ok=True)


def rows(p):
    with p.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def save(fig, name):
    for ext, dpi in (("pdf", 600), ("png", 450)):
        fig.savefig(F / f"{name}.{ext}", dpi=dpi, bbox_inches="tight", facecolor="white")
    plt.close(fig)


plt.rcParams.update({
    "font.family": "sans-serif",
    "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
    "font.size": 9.5,
    "axes.titlesize": 10.5,
    "axes.titleweight": "bold",
    "axes.labelsize": 9.5,
    "xtick.labelsize": 8.5,
    "ytick.labelsize": 8.5,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.linewidth": 0.85,
    "axes.edgecolor": "#334155",
    "xtick.color": "#334155",
    "ytick.color": "#334155",
    "text.color": "#0F172A",
    "pdf.fonttype": 42,
    "ps.fonttype": 42,
})

BLUE = "#1F4E6C"
RUST = "#B24C24"
SLATE = "#64748B"
GRID = "#CBD5E1"

# --- Figure 1: Gateway reachability ---
aud = [rows(A / p) for p in ("gateway_connectivity_audit.csv", "gateway_connectivity_fixed.csv")]
fig, ax = plt.subplots(figsize=(7.2, 3.1), layout="constrained")
labels = ["At least one same-bank\nexternal terminal", "Every same-bank\nexternal terminal"]
ys = [1, 0]
for j, data in enumerate(aud):
    values = [
        sum(int(r["full"]) for r in data),
        sum(int(r["all_same_bank_external"]) and int(r["core_count"]) == 47 for r in data),
    ]
    dy = 0.17 if j == 0 else -0.17
    col = BLUE if j == 0 else RUST
    ax.barh([y + dy for y in ys], values, height=0.29, color=col, edgecolor="white", linewidth=0.6,
            label=["Baseline network", "Topology-repaired"][j], zorder=3)
    for y, v in zip(ys, values):
        ax.text(v + 0.6, y + dy, f"{v} / 40 ({v*100/40:.0f}%)", va="center", fontsize=8.5, fontweight="bold", color=col)
ax.axvline(40, color="#94A3B8", ls="--", lw=0.9, zorder=2)
ax.text(40.3, 1.36, "Full inventory (40)", fontsize=7.8, color="#475569")
ax.grid(axis="x", linestyle=":", color=GRID, alpha=0.8, zorder=0)
ax.set(yticks=ys, yticklabels=labels, xlim=(0, 49), ylim=(-0.48, 1.48),
       xlabel="Supported directional river-crossing landings (count)",
       title="Directional gateway reachability under two external-access criteria")
ax.legend(loc="lower right", frameon=True, facecolor="white", edgecolor="#E2E8F0", fontsize=8.5)
save(fig, "01_gateway_reach")

# --- Figure 2: Spatial flow reassignment with Harlem River inset ---
rr = rows(A / "flow_changes.csv")
roads, val = [], []
for r in rr:
    if r["facility"] == "connector":
        continue
    geom = [tuple(map(float, s.split())) for s in re.search(r"\(([^()]+)\)", r["geometry"]).group(1).split(",")]
    roads.append(geom)
    val.append(float(r["delta"]))

fig, ax = plt.subplots(figsize=(6.8, 6.4), layout="constrained")
ax.add_collection(LineCollection(roads, colors="#DCE3E8", linewidths=0.35, zorder=1))
mx = max(map(abs, val))
norm = SymLogNorm(linthresh=10, vmin=-mx, vmax=mx)
sel = sorted((i for i, v in enumerate(val) if abs(v) >= 1), key=lambda i: abs(val[i]))
coll = LineCollection([roads[i] for i in sel], cmap="RdBu_r", norm=norm, linewidths=1.05, zorder=2)
coll.set_array([val[i] for i in sel])
ax.add_collection(coll)
ax.autoscale()
ax.set_aspect(1 / math.cos(math.radians(40.75)))
ax.set(xlabel="Longitude", ylabel="Latitude", title="AM physical-road flow reassignment (repaired minus baseline)")
ax.set_xticks([-74.025, -73.975, -73.925], labels=["74.025°W", "73.975°W", "73.925°W"])
ax.grid(True, linestyle=":", color="#E2E8F0", alpha=0.7, zorder=0)

# Inset zooming into Harlem River crossings (Bronx boundary)
axins = inset_axes(ax, width="43%", height="37%", loc="upper left", borderpad=1.2)
axins.add_collection(LineCollection(roads, colors="#DCE3E8", linewidths=0.45, zorder=1))
coll_ins = LineCollection([roads[i] for i in sel], cmap="RdBu_r", norm=norm, linewidths=1.35, zorder=2)
coll_ins.set_array([val[i] for i in sel])
axins.add_collection(coll_ins)
axins.set_xlim(-73.952, -73.922)
axins.set_ylim(40.798, 40.862)
axins.set_aspect(1 / math.cos(math.radians(40.83)))
axins.set_xticks([])
axins.set_yticks([])
for sp in axins.spines.values():
    sp.set_edgecolor("#475569")
    sp.set_linewidth(0.9)
axins.set_title("Harlem River crossings", fontsize=8.3, pad=3, fontweight="bold")
mark_inset(ax, axins, loc1=1, loc2=4, fc="none", ec="#64748B", lw=0.7, ls="--")

annots = [
    ((-73.930, 40.803), (-73.948, 40.804), "Willis Ave Br.\n(0 → 0)"),
    ((-73.934, 40.813), (-73.950, 40.817), "Madison Ave Br.\n(0 → +124)"),
    ((-73.929, 40.847), (-73.949, 40.840), "Washington Br.\n(+180 out / +169 in)"),
]
for xy, xytext, txt in annots:
    axins.annotate(txt, xy=xy, xytext=xytext, fontsize=6.8, fontweight="bold", color="#0F172A",
                   bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="#CBD5E1", alpha=0.92, lw=0.6),
                   arrowprops=dict(arrowstyle="->", color="#334155", lw=0.75))

cbar = fig.colorbar(coll, ax=ax, shrink=0.58, pad=0.03)
cbar.set_label("Flow change: repaired minus baseline (veh/h, sym-log)", fontsize=8.8)
ax.text(0.0, -0.095, "Grey: |Δflow| < 1 veh/h. Virtual centroid connectors excluded from map and VKT/VHT totals.",
        transform=ax.transAxes, fontsize=8, color="#475569")
save(fig, "02_flow_change")

# --- Figure 3: Diagnostic count comparisons ---
ad = rows(A / "site_admission_final.csv")
groups = [
    [r for r in ad if r["source"].startswith(prefix) and r["model_link"] and r["observed_vph"]]
    for prefix in [("MTA", "NYC DOT ATR"), ("NYC ATR request",)]
]
fig, axs = plt.subplots(1, 2, figsize=(7.6, 3.6), layout="constrained")
titles = ["(a) Historical re-matched sites (n = 10)", "(b) 2024 bridge counts (n = 8)"]
for idx, (ax, ss, t) in enumerate(zip(axs, groups, titles)):
    mx = max(float(r[k]) for r in ss for k in ("observed_vph", "fixed", "baseline")) * 1.07
    ax.plot([0, mx], [0, mx], color="#94A3B8", ls="--", lw=1.0, label="1:1 equality" if idx == 1 else None, zorder=1)
    for r in ss:
        ax.plot([float(r["observed_vph"])] * 2, [float(r[k]) for k in ("baseline", "fixed")],
                color="#94A3B8", lw=1.0, alpha=0.8, zorder=2)
    for k, c, m, s in [("baseline", BLUE, "o", 34), ("fixed", RUST, "D", 28)]:
        ax.scatter([float(r["observed_vph"]) for r in ss], [float(r[k]) for r in ss],
                   label="Baseline" if k == "baseline" else "Repaired",
                   color=c, marker=m, s=s, edgecolors="white", linewidths=0.5, zorder=3)
    ax.grid(True, linestyle=":", color=GRID, alpha=0.8, zorder=0)
    ax.set(title=t, xlabel="Observed all-vehicle count (veh/h)", xlim=(-mx * 0.03, mx), ylim=(-mx * 0.03, mx))
axs[0].set_ylabel("Assigned household-car flow (veh/h)")
axs[1].legend(loc="upper left", frameon=True, facecolor="white", edgecolor="#E2E8F0", fontsize=8.2)
fig.suptitle("Morning diagnostic count agreement at previously exposed locations", fontsize=11, fontweight="bold")
save(fig, "03_diagnostic_agreement")

# --- Figure 4: Sensitivity to diagnostic sample ---
counts = {r["metric"]: r for r in rows(P / "ablation_comparison.csv")}
fig, axs = plt.subplots(1, 3, figsize=(8.2, 3.2), layout="constrained")
specs = [
    ("Spearman", "(a) Spearman ρ", False),
    ("NMAE", "(b) NMAE", False),
    ("GEH_median", "(c) Median GEH", True),
]
for ax, (metric, title, show_geh) in zip(axs, specs):
    for t, c, m, lab, off in [
        ("historical_diagnostic", BLUE, "o", "Historical (n = 10)", (-0.06, -0.02)),
        ("published_bridge_diagnostic", RUST, "D", "2024 Bridges (n = 8)", (0.06, 0.02)),
    ]:
        rec = counts[t + "_" + metric]
        y0, y1 = float(rec["baseline"]), float(rec["fixed"])
        ax.plot([0, 1], [y0, y1], marker=m, color=c, lw=1.8, ms=5.5, label=lab, zorder=3)
        fmt = "{:.3f}" if metric != "GEH_median" else "{:.2f}"
        ax.text(-0.05, y0, fmt.format(y0), ha="right", va="center", fontsize=7.8, fontweight="bold", color=c)
        ax.text(1.05, y1, fmt.format(y1), ha="left", va="center", fontsize=7.8, fontweight="bold", color=c)
    if show_geh:
        ax.axhline(5.0, color="#475569", ls="--", lw=0.9, zorder=1)
        ax.text(0.5, 5.7, "GEH = 5 threshold", ha="center", fontsize=7.4, color="#475569")
        ax.set_ylim(0, 32)
    else:
        ax.margins(y=0.25)
    ax.grid(axis="y", linestyle=":", color=GRID, alpha=0.8, zorder=0)
    ax.set(xticks=[0, 1], xticklabels=["Baseline", "Repaired"], xlim=(-0.38, 1.38), title=title)
axs[2].legend(loc="lower left", bbox_to_anchor=(0.03, 0.24), frameon=True, facecolor="white", edgecolor="#E2E8F0", fontsize=7.6)
fig.suptitle("Sensitivity of morning agreement metrics across diagnostic samples", fontsize=11, fontweight="bold")
save(fig, "04_sample_sensitivity")

# --- Figure 5: AM vs PM crossing deltas ---
cross = [k for k in counts if k.startswith("PM ") and "BRIDGE" in k]
fig, ax = plt.subplots(figsize=(7.5, 4.3), layout="constrained")
for i, k in enumerate(cross):
    name, direction = k[3:].rsplit(" ", 1)
    for j, (period, key, col) in enumerate([("AM peak (07:00–10:00)", "landing_flow_" + name + "_" + direction, BLUE),
                                            ("PM peak (16:00–19:00)", k, RUST)]):
        v = float(counts[key]["delta"])
        y = i + (j - 0.5) * 0.36
        ax.barh(y, v, height=0.33, color=col, edgecolor="white", linewidth=0.5, label=period if i == 0 else None, zorder=3)
        ax.text(v + 3.0, y, f"{v:+.1f}" if abs(v) >= 0.05 else "0.0", va="center", fontsize=7.6, fontweight="bold", color=col)
ax.axvline(0, color="#475569", lw=0.85, zorder=2)
ax.grid(axis="x", linestyle=":", color=GRID, alpha=0.8, zorder=0)
ax.set_yticks(range(len(cross)), [k[3:].title() for k in cross])
ax.set_xlim(-8, 252)
ax.set(xlabel="Flow change at directional landing: repaired minus baseline (veh/h)",
       title="Morning vs. evening landing flow changes across deficient Bronx crossings")
ax.legend(loc="upper right", frameon=True, facecolor="white", edgecolor="#E2E8F0", fontsize=8.5)
save(fig, "05_am_pm_crossings")

print("Rendered", len(list(F.glob("*.pdf"))), "TRB-grade vector figures")
