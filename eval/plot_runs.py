"""Every benchmark run per question split: python -m eval.plot_runs  ->  docs/images/accuracy_by_split.png

One group of bars per question group (dev, batch 1, batch 2), one bar per model and prompt. A
single run has a 95% Wilson interval as its whisker; the repeated Qwen2.5-Coder 7B v2 runs show
their mean, with the lowest and highest run as the whisker. Batch 1 is held out for v1 and v2 but
not for v3 (run_eval.HELD_OUT_BATCHES), so the v3 bars there are hatched. Runs whose directories
are missing are left out.
"""

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

from eval import stats  # noqa: E402
from eval.run_eval import HELD_OUT_BATCHES  # noqa: E402
from t2sql.jsonl import read_jsonl  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
QWEN = "qwen2.5-coder-7b"
SPLITS = ("dev", "batch 1", "batch 2")
SPLIT_NOTES = {
    "dev": "",
    "batch 1": "held out for v1 and v2",
    "batch 2": "held out for every prompt",
}
# label, prompt, colour, and the result directories of each run (a run may span two directories)
BARS = [
    ("Llama 3.2 3B, v1", "v1", "#f6a26f", [["v1", "v1_batch2"]]),
    ("Llama 3.2 3B, v2", "v2", "#f47230", [["v2", "v2_batch2"]]),
    ("Llama 3.2 3B, v3 (views)", "v3", "#b4450f", [["v3"]]),
    ("Qwen2.5-Coder 7B, v2", "v2", "#257de0", [[f"{QWEN}/v2_run{s}"] for s in (1, 2, 3)]),
    ("Qwen2.5-Coder 7B, v3 (views)", "v3", "#0f4c99", [[f"{QWEN}/v3"]]),
]
TEXT, MUTED, GRID = "#1f1f1f", "#6b6b6b", "#e6e6e6"


def split_of(record: dict) -> str:
    return "dev" if record["split"] == "dev" else f"batch {record.get('batch', 1)}"


def held_out(split: str, prompt: str) -> bool:
    """Is this question group held out for the prompt (dev never is)?"""
    return split != "dev" and int(split.split()[1]) in HELD_OUT_BATCHES[prompt]


def split_counts(records: list[dict]) -> dict[str, tuple[int, int]]:
    """(correct, n) per split, final answers."""
    out: dict[str, list[int]] = {}
    for r in records:
        c = out.setdefault(split_of(r), [0, 0])
        c[0] += r["final_ok"]
        c[1] += 1
    return {k: (c[0], c[1]) for k, c in out.items()}


def bar_value(runs: list[dict[str, tuple[int, int]]], split: str) -> tuple[float, float, float]:
    """(value, low, high) in percent: one run with its Wilson interval, or the mean of several
    runs with the lowest and highest run."""
    pcts = [100 * r[split][0] / r[split][1] for r in runs]
    if len(runs) == 1:
        low, high = stats.wilson(*runs[0][split])
        return pcts[0], low, high
    return sum(pcts) / len(pcts), min(pcts), max(pcts)


def main() -> None:
    results = ROOT / "results"
    bars = []
    for label, prompt, colour, runs in BARS:
        if all((results / d / "records.jsonl").exists() for run in runs for d in run):
            counts = [
                split_counts([r for d in run for r in read_jsonl(results / d / "records.jsonl")])
                for run in runs
            ]
            bars.append((label, prompt, colour, counts))
    fig, ax = plt.subplots(figsize=(10, 4.6), dpi=150)
    w = 0.8 / len(bars)
    for k, (label, prompt, colour, counts) in enumerate(bars):
        xs = [i + (k - (len(bars) - 1) / 2) * w for i in range(len(SPLITS))]
        vals = [bar_value(counts, s) for s in SPLITS]
        name = label + (f" (mean of {len(counts)} runs)" if len(counts) > 1 else "")
        drawn = ax.bar(xs, [v[0] for v in vals], w * 0.92, color=colour, label=name)
        for bar, s in zip(drawn, SPLITS, strict=True):
            if s != "dev" and not held_out(s, prompt):
                bar.set_hatch("////")
                bar.set_edgecolor("white")
        ax.errorbar(
            xs,
            [v[0] for v in vals],
            yerr=[[v[0] - v[1] for v in vals], [v[2] - v[0] for v in vals]],
            fmt="none",
            ecolor=TEXT,
            elinewidth=0.8,
            capsize=2,
        )
        for x, v in zip(xs, vals, strict=True):
            box = {"facecolor": colour, "edgecolor": "none", "pad": 0.6}
            ax.text(x, 2, f"{v[0]:.1f}", ha="center", fontsize=6.5, color="white", bbox=box)
    n = bars[0][3][0]
    ticks = [f"{s}\n{n[s][1]} questions\n{SPLIT_NOTES[s]}".rstrip() for s in SPLITS]
    ax.set_xticks(range(len(SPLITS)), ticks, fontsize=8)
    ax.set_ylabel("execution accuracy, final (%)", color=TEXT, fontsize=9)
    ax.set_ylim(0, 105)
    ax.spines[["top", "right"]].set_visible(False)
    ax.spines[["left", "bottom"]].set_color(MUTED)
    ax.tick_params(colors=MUTED, labelcolor=TEXT)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    handles, labels = ax.get_legend_handles_labels()
    handles.append(Patch(facecolor=MUTED, edgecolor="white", hatch="////"))
    labels.append("not held out: batch 1 for v3")
    ax.legend(
        handles, labels, frameon=False, fontsize=7.5, loc="upper left", bbox_to_anchor=(1.0, 1.0)
    )
    fig.suptitle(
        "Text-to-SQL execution accuracy per question group, CPU only",
        fontsize=11,
        color=TEXT,
        x=0.01,
        ha="left",
    )
    fig.text(
        0.01,
        0.01,
        "Whiskers: 95% Wilson interval for one run; lowest and highest run for the repeated runs.\n"
        "The v1 failures on dev shaped the v2 rules and the v2 failures on dev and batch 1 the v3 "
        "views; batch 2 was only scored.",
        fontsize=7,
        color=MUTED,
    )
    fig.tight_layout(rect=(0, 0.06, 1, 0.94))
    out = ROOT / "docs" / "images" / "accuracy_by_split.png"
    fig.savefig(out)
    print(out, json.dumps({b[0]: len(b[3]) for b in bars}))


if __name__ == "__main__":
    main()
