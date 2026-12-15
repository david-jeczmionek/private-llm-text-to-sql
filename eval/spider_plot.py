"""Spider figures (python -m eval.spider_plot).

Writes docs/images/spider_by_hardness.png and docs/images/spider_errors.png.
"""

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results" / "spider"
MODELS = [
    ("llama-3.2-3b", "Llama 3.2 3B", "#f47230"),
    ("qwen2.5-coder-7b", "Qwen2.5-Coder 7B", "#257de0"),
]
LEVELS = ("easy", "medium", "hard", "extra")
TEXT, MUTED, GRID = "#1f1f1f", "#6b6b6b", "#e6e6e6"


def _style(ax) -> None:
    ax.spines[["top", "right"]].set_visible(False)
    ax.spines[["left", "bottom"]].set_color(MUTED)
    ax.tick_params(colors=MUTED, labelcolor=TEXT, labelsize=8)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def by_hardness() -> Path:
    runs = {
        tag: json.loads((RESULTS / tag / "summary.json").read_text())
        for tag, _, _ in MODELS
        if (RESULTS / tag / "summary.json").exists()
    }
    fig, (ax1, ax2) = plt.subplots(
        1, 2, figsize=(10, 4.8), dpi=150, gridspec_kw={"width_ratios": [2.6, 1]}
    )
    w = 0.19
    for mi, (tag, label, color) in enumerate(MODELS):
        if tag not in runs:
            continue
        acc = runs[tag]["accuracy"]
        for si, (stage, alpha) in enumerate((("first", 0.45), ("retry", 1.0))):
            v = acc[f"{stage}/official"]
            xs = [i + (mi - 0.5) * 2.2 * w + (si - 0.5) * w for i in range(len(LEVELS) + 1)]
            vals = [v["by_hardness"][h]["pct"] for h in LEVELS] + [v["dev_weighted"]["estimate"]]
            lo = [v["by_hardness"][h]["ci95"][0] for h in LEVELS] + [v["dev_weighted"]["ci95"][0]]
            hi = [v["by_hardness"][h]["ci95"][1] for h in LEVELS] + [v["dev_weighted"]["ci95"][1]]
            ax1.bar(
                xs,
                vals,
                w * 0.92,
                color=color,
                alpha=alpha,
                label=f"{label}, {'first attempt' if stage == 'first' else 'after retries'}",
            )
            ax1.errorbar(
                xs,
                vals,
                yerr=[
                    [a - b for a, b in zip(vals, lo, strict=False)],
                    [b - a for a, b in zip(vals, hi, strict=False)],
                ],
                fmt="none",
                ecolor=TEXT,
                elinewidth=0.7,
                capsize=1.5,
            )
        # panel 2: the three scoring rules on the final queries, dev-weighted
        metrics = [("official", "official"), ("strict", "repo, strict"), ("repo", "repo")]
        vals = [acc[f"repair/{m}"]["dev_weighted"]["estimate"] for m, _ in metrics]
        xs = [i + (mi - 0.5) * 0.38 for i in range(len(metrics))]
        bars = ax2.bar(xs, vals, 0.36, color=color)
        for b, v in zip(bars, vals, strict=False):
            ax2.text(
                b.get_x() + b.get_width() / 2,
                v + 1.2,
                f"{v:.0f}",
                ha="center",
                fontsize=7,
                color=TEXT,
            )
    ax1.set_xticks(
        range(len(LEVELS) + 1),
        [f"{h}\n(50)" for h in LEVELS] + ["all, weighted\nto dev mix"],
        fontsize=8,
    )
    ax1.set_ylabel("execution accuracy (%)", fontsize=9, color=TEXT)
    ax1.set_ylim(0, 105)
    ax1.set_title(
        "Official execution match by hardness level (95 % CI)", fontsize=9, color=TEXT, loc="left"
    )
    fig.legend(
        *ax1.get_legend_handles_labels(),
        frameon=False,
        fontsize=7.5,
        loc="lower center",
        ncol=4,
        bbox_to_anchor=(0.5, 0.045),
    )
    ax2.set_xticks(range(3), ["official", "repo,\nstrict", "repo"], fontsize=8)
    ax2.set_ylim(0, 105)
    ax2.set_title(
        "Final queries, dev-weighted,\nthree scoring rules", fontsize=9, color=TEXT, loc="left"
    )
    for ax in (ax1, ax2):
        _style(ax)
    fig.suptitle(
        "Spider 1.0 dev, 200-question stratified subset, CPU-only 4-bit models, temperature 0",
        fontsize=10.5,
        color=TEXT,
        x=0.01,
        ha="left",
    )
    fig.text(
        0.01,
        0.01,
        "'all' weights each level by its share of the 1,034 dev questions. Repo matcher: extra columns "
        "allowed, numbers at the coarser printed precision, case-insensitive, row order ignored.",
        fontsize=7,
        color=MUTED,
    )
    fig.tight_layout(rect=(0, 0.1, 1, 0.94))
    out = ROOT / "docs" / "images" / "spider_by_hardness.png"
    fig.savefig(out)
    plt.close(fig)
    return out


def errors() -> Path:
    summary = json.loads((RESULTS / "taxonomy_summary.json").read_text())
    labels = [label for label in summary["table"] if any(summary["table"][label].values())]
    fig, ax = plt.subplots(figsize=(8, 4), dpi=150)
    h = 0.38
    for mi, (tag, label, color) in enumerate(MODELS):
        counts = [summary["table"][lab].get(tag, 0) for lab in labels]
        ys = [i + (mi - 0.5) * h for i in range(len(labels))]
        ax.barh(
            ys,
            counts,
            h * 0.92,
            color=color,
            label=f"{label} ({summary['failures'].get(tag, 0)} failures)",
        )
        for y, c in zip(ys, counts, strict=False):
            if c:
                ax.text(c + 0.3, y, str(c), va="center", fontsize=7, color=TEXT)
    ax.set_yticks(range(len(labels)), labels, fontsize=8)
    ax.set_xlim(0, 1.1 * max(max(v.values()) for v in summary["table"].values()) + 1)
    ax.invert_yaxis()
    ax.set_xlabel("failed questions (of 200)", fontsize=9, color=TEXT)
    _style(ax)
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    ax.grid(axis="y", visible=False)
    ax.legend(frameon=False, fontsize=8, loc="lower right")
    ax.set_title(
        "Why the final query failed the official match (rule labels, hand labels where read)",
        fontsize=9,
        color=TEXT,
        loc="left",
    )
    fig.tight_layout()
    out = ROOT / "docs" / "images" / "spider_errors.png"
    fig.savefig(out)
    plt.close(fig)
    return out


if __name__ == "__main__":
    print(by_hardness())
    print(errors())
