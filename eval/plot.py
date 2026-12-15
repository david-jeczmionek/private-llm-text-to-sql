"""Compares prompt versions: python -m eval.plot  ->  docs/images/accuracy_v1_v2.png"""

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
COLORS = {"v1": "#f47230", "v2": "#257de0"}
LABELS = {"v1": "v1: initial prompt", "v2": "v2: after error analysis"}
TEXT, MUTED, GRID = "#1f1f1f", "#6b6b6b", "#e6e6e6"


def main() -> None:
    runs = {
        v: json.loads((ROOT / "results" / v / "summary.json").read_text()) for v in ("v1", "v2")
    }
    cats = list(runs["v1"]["by_category_dev"])
    fig, (ax1, ax2) = plt.subplots(
        1, 2, figsize=(10, 4.4), dpi=150, sharey=True, gridspec_kw={"width_ratios": [3.2, 1]}
    )
    w = 0.36
    for k, v in enumerate(("v1", "v2")):
        off = (k - 0.5) * (w + 0.04)
        vals = [runs[v]["by_category_dev"][c]["final_ex"] for c in cats]
        ax1.bar([i + off for i in range(len(cats))], vals, w, color=COLORS[v], label=LABELS[v])
        splits = [
            runs[v]["by_split"]["dev"]["final_ex"],
            runs[v]["by_split"]["holdout"]["final_ex"],
        ]
        bars = ax2.bar([i + off for i in range(2)], splits, w, color=COLORS[v])
        for b, s in zip(bars, splits, strict=False):
            ax2.text(
                b.get_x() + b.get_width() / 2,
                s + 1.5,
                f"{s:.0f}",
                ha="center",
                fontsize=8,
                color=TEXT,
            )
    n = runs["v1"]["by_category_dev"]
    ax1.set_xticks(
        range(len(cats)), [f"{c.replace('_', ' ')}\n{n[c]['n']}" for c in cats], fontsize=7.5
    )
    dev_n, ho_n = runs["v1"]["by_split"]["dev"]["n"], runs["v1"]["by_split"]["holdout"]["n"]
    ax2.set_xticks([0, 1], [f"dev\n{dev_n}", f"held-out\n{ho_n}"], fontsize=7.5)
    ax1.set_ylabel("execution accuracy (%)", color=TEXT, fontsize=9)
    ax1.set_title("By category, dev questions", fontsize=9, color=TEXT, loc="left")
    ax2.set_title("Overall", fontsize=9, color=TEXT, loc="left")
    for ax in (ax1, ax2):
        ax.set_ylim(0, 108)
        ax.spines[["top", "right"]].set_visible(False)
        ax.spines[["left", "bottom"]].set_color(MUTED)
        ax.tick_params(colors=MUTED, labelcolor=TEXT)
        ax.grid(axis="y", color=GRID, linewidth=0.8)
        ax.set_axisbelow(True)
    fig.legend(
        *ax1.get_legend_handles_labels(),
        frameon=False,
        fontsize=8,
        loc="upper right",
        ncol=2,
        bbox_to_anchor=(0.995, 0.995),
    )
    model = runs["v2"]["model"]
    fig.suptitle(
        f"Text-to-SQL execution accuracy, {model} on a CPU",
        fontsize=11,
        color=TEXT,
        x=0.01,
        ha="left",
    )
    fig.text(
        0.01,
        0.01,
        "Numbers under the bars are question counts. v2's rules were written from the dev failures; "
        "the held-out questions were written afterwards. Small n: one question is 2 points on dev, 7 on held-out.",
        fontsize=7,
        color=MUTED,
    )
    fig.tight_layout(rect=(0, 0.04, 1, 0.93))
    out = ROOT / "docs" / "images" / "accuracy_v1_v2.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out)
    print(out)


if __name__ == "__main__":
    main()
