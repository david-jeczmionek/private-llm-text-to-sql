"""Paired comparison of benchmark runs on the questions they share.

    python -m eval.compare            # results/comparisons.json

For each pair in PAIRS (a list of result directories on each side; a side may combine a 60-
question run with its batch-2 run), per split: questions answered correctly by each side (as a
count and as final execution accuracy in percent, and as strict execution accuracy, which allows
no extra columns: a_strict_ex, b_strict_ex), the questions fixed (wrong in A, right in B)
and broken (right in A, wrong in B), the two-sided exact McNemar p-value, i.e. the binomial
test on the fixed and broken questions, and how many of B's queries for the fixed questions name
each v3 view. A pair whose directories are not all present is skipped.

The splits are those of B's prompt (run_eval.split_of): "holdout" holds the questions held out for
it, so for a v3 run only batch 2, with batch 1 as "batch 1".
"""

import argparse
import json
import math
from pathlib import Path

from eval.run_eval import HELD_OUT_BATCHES, queries_using, split_of
from t2sql import seed
from t2sql.jsonl import read_jsonl

ROOT = Path(__file__).resolve().parent.parent
QWEN = "qwen2.5-coder-7b"
PAIRS = [
    ("Llama 3.2 3B: v1 -> v2", ["v1", "v1_batch2"], ["v2", "v2_batch2"]),
    ("Llama 3.2 3B: v2 -> v3", ["v2", "v2_batch2"], ["v3"]),
    *[
        (f"Qwen2.5-Coder 7B: v2 run {s} -> v3", [f"{QWEN}/v2_run{s}"], [f"{QWEN}/v3"])
        for s in (1, 2, 3)
    ],
    ("v2: Llama 3.2 3B -> Qwen2.5-Coder 7B run 1", ["v2", "v2_batch2"], [f"{QWEN}/v2_run1"]),
]


def mcnemar_exact(fixed: int, broken: int) -> float:
    """Two-sided exact McNemar test: P(a split at least this uneven) under a fair coin."""
    n = fixed + broken
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(min(fixed, broken) + 1)) / 2**n
    return round(min(1.0, 2 * tail), 4)


def _splits(r: dict, prompt: str) -> list[str]:
    split = split_of(r, prompt)
    if split == "holdout" and len(HELD_OUT_BATCHES[prompt]) > 1:
        return ["all", split, f"holdout batch {r.get('batch', 1)}"]
    return ["all", split]


def compare(a: list[dict], b: list[dict], prompt: str) -> dict:
    """Per split of B's prompt, on the questions both sides answered."""
    a_by, b_by = {r["id"]: r for r in a}, {r["id"]: r for r in b}
    out: dict = {}
    for qid in sorted(a_by.keys() & b_by.keys()):
        ra, rb = a_by[qid], b_by[qid]
        for split in _splits(rb, prompt):
            counts = dict.fromkeys(("n", "a_correct", "b_correct", "a_strict", "b_strict"), 0)
            s = out.setdefault(split, {**counts, "fixed": [], "broken": []})
            s["n"] += 1
            s["a_correct"] += ra["final_ok"]
            s["b_correct"] += rb["final_ok"]
            s["a_strict"] += ra["strict_ok"]
            s["b_strict"] += rb["strict_ok"]
            if rb["final_ok"] and not ra["final_ok"]:
                s["fixed"].append(qid)
            if ra["final_ok"] and not rb["final_ok"]:
                s["broken"].append(qid)
    for s in out.values():
        s["a_final_ex"] = round(100 * s["a_correct"] / s["n"], 1)
        s["b_final_ex"] = round(100 * s["b_correct"] / s["n"], 1)
        s["a_strict_ex"] = round(100 * s.pop("a_strict") / s["n"], 1)
        s["b_strict_ex"] = round(100 * s.pop("b_strict") / s["n"], 1)
        s["mcnemar_p"] = mcnemar_exact(len(s["fixed"]), len(s["broken"]))
        used = queries_using([b_by[q] for q in s["fixed"]])
        s["fixed_queries_using_v3_views"] = {v: used[v] for v in seed.V3_VIEWS}
    order = ["all", "dev", "batch 1", "holdout", "holdout batch 1", "holdout batch 2"]
    return {k: out[k] for k in order if k in out}


def _records(dirs: list[str], results: Path) -> list[dict] | None:
    if not all((results / d / "records.jsonl").exists() for d in dirs):
        return None
    return [r for d in dirs for r in read_jsonl(results / d / "records.jsonl")]


def _prompt(dirs: list[str], results: Path) -> str:
    """The prompt version of the runs in dirs, from their summary.json (one version per side)."""
    (prompt,) = {json.loads((results / d / "summary.json").read_text())["prompt"] for d in dirs}
    return prompt


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--results", default=str(ROOT / "results"))
    ap.add_argument("--out", default=str(ROOT / "results" / "comparisons.json"))
    args = ap.parse_args()
    results = Path(args.results)
    report = {}
    for name, a_dirs, b_dirs in PAIRS:
        a, b = _records(a_dirs, results), _records(b_dirs, results)
        if a is not None and b is not None:
            prompt = _prompt(b_dirs, results)
            report[name] = {"a": a_dirs, "b": b_dirs, "by_split": compare(a, b, prompt)}
    Path(args.out).write_text(json.dumps(report, indent=2) + "\n")
    for name, r in report.items():
        cells = [
            f"{k} {v['a_correct']}->{v['b_correct']}/{v['n']} (+{len(v['fixed'])} -{len(v['broken'])}, p={v['mcnemar_p']})"
            for k, v in r["by_split"].items()
        ]
        print(f"{name}: " + "; ".join(cells))


if __name__ == "__main__":
    main()
