"""Draw the FYP2 report figures from ml/results/metrics.json.

    python -m ml.figures [--results ml/results]

No retraining: everything comes from the saved metrics, so the figures are
identical on every run.
"""
import argparse
import json
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402

TEXT = "#191919"
TEXT2 = "#666666"
GRID = "#e6e6e6"
SERIES = ["#257de0", "#f47230", "#00b894"]  # categorical slots 1-3, fixed order
BLUE = "#257de0"
SEQ = LinearSegmentedColormap.from_list("seq", ["#ffffff", "#cce3fd", "#84b9f3", "#338ced", "#1b64be", "#0e3d7e"])

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10, "text.color": TEXT, "axes.labelcolor": TEXT2,
    "xtick.color": TEXT2, "ytick.color": TEXT2, "axes.edgecolor": GRID, "axes.spines.top": False,
    "axes.spines.right": False, "figure.dpi": 150,
})

LABEL_NAMES = {"legit": "Legit", "suspicious": "Suspicious", "probable_bot": "Probable bot", "bot": "Bot (honeypot)"}
ACTOR_NAMES = {"human": "Real human", "click_farm_human": "Click-farm human", "simple_bot": "Simple bot",
               "headless_bot": "Headless browser bot", "ad_click_bot": "Ad-click bot",
               "sophisticated_bot": "Sophisticated bot"}


def _finish(fig, path, note):
    fig.text(0.01, 0.01, note, fontsize=7.5, color=TEXT2)
    fig.savefig(path, facecolor="white")
    plt.close(fig)
    print("wrote", path)


def honeypot_comparison(m, out):
    models = [("FYP1 heuristic", m["models"]["fyp1_heuristic"]), ("Logistic regression", m["models"]["logistic_regression"]),
              ("XGBoost", m["models"]["xgboost"])]
    metrics = [("Honeypot bots flagged", "detection_rate_any_flag"),
               ("Legit sessions wrongly flagged", "false_flag_rate_on_legit_any"),
               ("Accuracy on clean subset", "clean_subset_accuracy_any_flag")]
    fig, ax = plt.subplots(figsize=(7.5, 3.8))
    x = np.arange(len(metrics))
    w = 0.26
    for i, (name, mm) in enumerate(models):
        vals = [mm["honeypot"][k] * 100 for _, k in metrics]
        bars = ax.bar(x + (i - 1) * w, vals, w - 0.02, color=SERIES[i], label=name, edgecolor="white", linewidth=1)
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, v + 1.2, f"{v:.1f}", ha="center", fontsize=8, color=TEXT)
    ax.set_xticks(x, [n.replace(" ", "\n", 1) for n, _ in metrics])
    ax.set_ylabel("% of test sessions")
    ax.set_ylim(0, 108)
    ax.yaxis.grid(True, color=GRID)
    ax.set_axisbelow(True)
    ax.legend(frameon=False, ncol=3, loc="upper center", bbox_to_anchor=(0.5, 1.12))
    fig.subplots_adjust(bottom=0.2, top=0.86)
    _finish(fig, os.path.join(out, "fig1_honeypot_comparison.png"),
            "Synthetic test month (Nov 2026). Higher is better except 'wrongly flagged'.")


def confusion(m, out, key="xgboost"):
    cm = np.array(m["models"][key]["weak_labels"]["confusion_matrix"], dtype=float)
    pct = cm / cm.sum(1, keepdims=True) * 100
    names = [LABEL_NAMES[k] for k in ("legit", "suspicious", "probable_bot", "bot")]
    fig, ax = plt.subplots(figsize=(5.6, 4.6))
    ax.imshow(pct, cmap=SEQ, vmin=0, vmax=100)
    for i in range(4):
        for j in range(4):
            ax.text(j, i, f"{pct[i, j]:.1f}%", ha="center", va="center", fontsize=9,
                    color="white" if pct[i, j] > 55 else TEXT)
    ax.set_xticks(range(4), names, rotation=20)
    ax.set_yticks(range(4), names)
    ax.set_xlabel("Model prediction")
    ax.set_ylabel("Weak label (only 'Bot' is ground truth)")
    for s in ax.spines.values():
        s.set_visible(False)
    fig.subplots_adjust(left=0.27, bottom=0.25)
    _finish(fig, os.path.join(out, "fig2_confusion_matrix.png"), "Row-normalised. XGBoost, synthetic test month.")


def importance(m, out, top=15):
    items = m["feature_importance_gain"][:top][::-1]
    fig, ax = plt.subplots(figsize=(6.5, 4.6))
    vals = [d["share"] * 100 for d in items]
    ax.barh([d["feature"] for d in items], vals, color=BLUE, height=0.7)
    for i, v in enumerate(vals):
        ax.text(v + 0.3, i, f"{v:.1f}%", va="center", fontsize=8, color=TEXT)
    ax.set_xlabel("Share of total gain (%)")
    ax.xaxis.grid(True, color=GRID)
    ax.set_axisbelow(True)
    fig.subplots_adjust(left=0.33)
    _finish(fig, os.path.join(out, "fig3_feature_importance.png"), f"Top {top} XGBoost features by gain.")


def per_actor(m, out):
    pa = m["models"]["xgboost"]["synthetic_truth"]["per_actor"]
    order = ["human", "click_farm_human", "sophisticated_bot", "ad_click_bot", "simple_bot", "headless_bot"]
    order = [a for a in order if a in pa]
    vals = [pa[a]["flag_any"] * 100 for a in order]
    fig, ax = plt.subplots(figsize=(6.5, 3.4))
    ax.barh([ACTOR_NAMES.get(a, a) for a in order][::-1], vals[::-1], color=BLUE, height=0.65)
    for i, v in enumerate(vals[::-1]):
        ax.text(v + 1, i, f"{v:.1f}%", va="center", fontsize=8, color=TEXT)
    ax.set_xlim(0, 110)
    ax.set_xlabel("% of sessions flagged (suspicious or worse)")
    ax.xaxis.grid(True, color=GRID)
    ax.set_axisbelow(True)
    fig.subplots_adjust(left=0.3, bottom=0.2)
    _finish(fig, os.path.join(out, "fig4_detection_by_actor.png"),
            "By the simulator's true actor type (only knowable because the data is synthetic). "
            "For real humans, lower is better.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default="ml/results")
    args = ap.parse_args()
    with open(os.path.join(args.results, "metrics.json")) as fh:
        m = json.load(fh)
    out = os.path.join(args.results, "figures")
    os.makedirs(out, exist_ok=True)
    honeypot_comparison(m, out)
    confusion(m, out)
    importance(m, out)
    per_actor(m, out)


if __name__ == "__main__":
    main()
