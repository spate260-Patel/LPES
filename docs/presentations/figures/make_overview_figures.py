"""Figures for the method overview deck. Aggregate numbers only (sources in comments). Output: PNG next to this file."""
import json, os
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt, numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
BLUE, GREY, DARK = "#1F3864", "#9A9A9A", "#222222"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 12, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.edgecolor": "#555555", "axes.labelcolor": DARK, "xtick.color": DARK, "ytick.color": DARK,
                     "legend.frameon": False, "savefig.dpi": 220, "savefig.bbox": "tight"})
def save(f, name): f.savefig(os.path.join(HERE, name)); plt.close(f)

# Fig 1: per-task test AUROC, MiGHT-EHR leak-free (README results table) vs ours (v2, 3 seeds, gnn_baselines.csv)
tasks = ["Mortality", "Readmission", "Length of stay", "Drug rec."]
base = [77.20, 63.36, 78.31, 94.85]; ours = [80.22, 67.63, 81.97, 96.07]; sd = [0.38, 0.39, 0.29, 0.23]
f, ax = plt.subplots(figsize=(7.2, 4.2)); x = np.arange(4); w = 0.36
ax.bar(x - w/2, base, w, color=GREY, label="MiGHT-EHR (leak-free)")
ax.bar(x + w/2, ours, w, yerr=sd, capsize=4, color=BLUE, label="Ours (mean ± SD, 3 seeds)")
for i in range(4): ax.text(x[i] + w/2, ours[i] + 0.9, f"+{ours[i]-base[i]:.1f}", ha="center", fontsize=11, color=BLUE, fontweight="bold")
ax.set_xticks(x, tasks); ax.set_ylim(55, 100); ax.set_ylabel("Test AUROC (%)"); ax.legend(loc="upper left", ncol=2, fontsize=10)
save(f, "fig1_per_task.png")

# Fig 2: feature-group ablations (change in mean AUROC when removed; results_summary ablation table), noise band ±0.18
abl = [("All 63 clinical features", -3.35), ("Labs (16 tests)", -1.15), ("History features", -0.54), ("Larger cohort", -0.50),
       ("Admission type + location", -0.21), ("Demographics", -0.14), ("Code counts", -0.06)]
f, ax = plt.subplots(figsize=(6.4, 4.2)); y = np.arange(len(abl))[::-1]
ax.axvspan(-0.18, 0.18, color="#EEEEEE", label="seed noise (±0.18)")
ax.barh(y, [a[1] for a in abl], color=BLUE, height=0.6)
ax.set_yticks(y, [a[0] for a in abl]); ax.axvline(0, color="#555555", lw=0.8)
ax.set_xlabel("Change in mean AUROC when removed (points)"); ax.legend(loc="lower left", fontsize=10)
save(f, "fig2_ablation.png")

# Fig 3: encoder comparison, mean AUROC ± SD over 3 seeds (results_summary/gnn_baselines/gnn_baselines.csv)
enc = [("Relation-aware graph\ntransformer (default)", 81.47, 0.08), ("GraphSAGE", 81.77, 0.06), ("R-GCN", 81.36, 0.03), ("GAT", 81.35, 0.35), ("GCN", 81.15, 0.29)]
f, ax = plt.subplots(figsize=(6.0, 4.2)); y = np.arange(len(enc))[::-1]
ax.errorbar([e[1] for e in enc], y, xerr=[e[2] for e in enc], fmt="o", color=BLUE, capsize=4, ms=7)
ax.axvline(78.43, color=GREY, ls="--", lw=1.2); ax.text(78.5, len(enc) - 0.55, "MiGHT-EHR\n(leak-free) 78.4", color="#666666", fontsize=10, va="top")
ax.set_yticks(y, [e[0] for e in enc]); ax.set_xlim(78, 82.5); ax.set_xlabel("Mean test AUROC over 4 tasks (%)")
save(f, "fig3_encoders.png")

# Fig 4: validation MIMIC-IV mortality AUROC, protocol v2 vs v3, mean ± SD over 3 seeds (data/mort_val_curves_p2_p3.json)
C = json.load(open(os.path.join(HERE, "..", "data", "mort_val_curves_p2_p3.json")))
f, ax = plt.subplots(figsize=(6.4, 4.2))
for k, col, lab in [("p2", GREY, "Selection on pooled datasets (v2)"), ("p3", BLUE, "Selection on MIMIC-IV (v3)")]:
    m, s = np.array(C[k]["mean"]), np.array(C[k]["sd"]); e = np.arange(1, len(m) + 1)
    ax.plot(e, m, color=col, lw=2, label=lab); ax.fill_between(e, m - s, m + s, color=col, alpha=0.2, lw=0)
ax.scatter([1, 3, 1], [0.7433, 0.7748, 0.7667], marker="v", color=GREY, zorder=3, s=40)
ax.scatter([7, 8, 8], [0.7934, 0.8019, 0.7983], marker="v", color=BLUE, zorder=3, s=40)
ax.set_xlabel("Epoch"); ax.set_ylabel("Validation AUROC"); ax.set_ylim(0.70, 0.82); ax.legend(loc="lower right", fontsize=10)
ax.text(0.02, 0.97, "▼ selected checkpoints", transform=ax.transAxes, fontsize=10, va="top", color="#555555")
save(f, "fig4_mort_curves.png")

# Fig 5: forest plot, MIMIC-IV mortality test AUROC difference, four-dataset model vs single-dataset model
# (results_summary/combined_v3/p3_test_summary.json, paired patient-level bootstrap, 1000 resamples)
rows = [("3-seed ensemble (pre-declared)", 1.10, 0.37, 1.82), ("3-seed ensemble (best overall)", 1.04, 0.19, 1.84),
        ("Seed 612", 1.26, 0.22, 2.27), ("Seed 613", 1.28, 0.30, 2.24), ("Seed 614", 0.96, 0.20, 1.71)]
f, ax = plt.subplots(figsize=(6.4, 3.6)); y = np.arange(len(rows))[::-1]
for yi, (lab, d, lo, hi) in zip(y, rows):
    ax.plot([lo, hi], [yi, yi], color=BLUE, lw=2); ax.plot(d, yi, "s", color=BLUE, ms=8 if yi == y[0] else 6)
    ax.text(2.55, yi, f"{d:+.1f} [{lo:+.1f}, {hi:+.1f}]", va="center", fontsize=10)
ax.axvline(0, color="#555555", lw=1, ls="--"); ax.set_yticks(y, [r[0] for r in rows]); ax.set_xlim(-0.5, 3.6)
ax.set_xlabel("Δ test AUROC vs single-dataset model (points, 95% CI)")
save(f, "fig5_forest.png")

# Fig 6: drug recommendation on 465 shared ATC-4 classes, 35,192 test visits (p3_task_drug_test_summary.json)
f, axs = plt.subplots(1, 2, figsize=(6.4, 3.6))
for ax, (name, a, b, lo) in zip(axs, [("Per-visit AP", 0.627, 0.734, 0.5), ("Per-visit AUROC", 0.959, 0.974, 0.9)]):
    ax.bar([0, 1], [a, b], color=[GREY, BLUE], width=0.6); ax.set_xticks([0, 1], ["Single-dataset\nmodel", "Four-dataset\nmodel"])
    ax.set_ylim(lo, 1.0); ax.set_title(name, fontsize=12)
    for i, v in enumerate([a, b]): ax.text(i, v + (1 - lo) * 0.02, f"{v:.3f}", ha="center", fontsize=11)
f.tight_layout(); save(f, "fig6_drug.png")

# Fig 7: zero-shot transfer (trained on MIMIC-IV only), mean AUROC over 4 tasks, 3 seeds (results_summary/external)
f, ax = plt.subplots(figsize=(6.4, 3.9)); lab = ["MIMIC-IV\n(training)", "MIMIC-III\nall years\n(unseen)", "MIMIC-III\nCareVue 2001-08\n(unseen)"]
v = [80.74, 77.42, 76.78]; ax.bar(range(3), v, color=[BLUE, "#4A6A9B", "#4A6A9B"], width=0.6)
for i, val in enumerate(v): ax.text(i, val + 0.4, f"{val:.1f}", ha="center", fontsize=11)
ax.set_xticks(range(3), lab); ax.set_ylim(70, 84); ax.set_ylabel("Mean AUROC (%)")
save(f, "fig7_zero_shot.png")
print("figures written")
