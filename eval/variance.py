"""Run-to-run variance: the same model and prompt run several times, each in its own order.

    python -m eval.variance results/qwen2.5-coder-7b/v2_run1 results/qwen2.5-coder-7b/v2_run2 \\
        results/qwen2.5-coder-7b/v2_run3 --out results/qwen2.5-coder-7b/variance_v2.json

Reads records.jsonl of every run (eval.run_eval --shuffle SEED --out DIR) and reports, per split,
the final execution accuracy of each run with the mean, standard deviation (n - 1) and range, the
same for the strict execution accuracy (no extra columns), the questions whose verdict is not the
same in every run, and the share of questions for which every run wrote the same SQL. All runs
must cover the same questions.
"""

import argparse
import json
import statistics
from pathlib import Path

from t2sql.jsonl import read_jsonl


def _pct(xs: list[bool]) -> float:
    return round(100.0 * sum(xs) / len(xs), 1)


def variance(runs: dict[str, list[dict]]) -> dict:
    """runs: run name -> records. Returns the report described in the module docstring."""
    by_run = {name: {r["id"]: r for r in recs} for name, recs in runs.items()}
    ids = sorted(next(iter(by_run.values())))
    if any(sorted(recs) != ids for recs in by_run.values()):
        raise SystemExit("the runs do not cover the same questions")
    first = next(iter(by_run.values()))
    splits = {"all": ids}
    for i in ids:
        splits.setdefault(first[i]["split"], []).append(i)
        if first[i]["split"] == "holdout":
            splits.setdefault(f"holdout batch {first[i].get('batch', 1)}", []).append(i)
    out: dict = {"runs": list(runs), "n_questions": len(ids), "final_ex": {}, "strict_ex": {}}
    for key, flag in (("final_ex", "final_ok"), ("strict_ex", "strict_ok")):
        for split, qs in splits.items():
            values = [_pct([recs[i][flag] for i in qs]) for recs in by_run.values()]
            out[key][split] = {
                "n": len(qs),
                "per_run": values,
                "mean": round(statistics.mean(values), 1),
                "sd": round(statistics.stdev(values), 1) if len(values) > 1 else 0.0,
                "min": min(values),
                "max": max(values),
            }
    flips = [i for i in ids if len({recs[i]["final_ok"] for recs in by_run.values()}) > 1]
    out["questions_with_different_verdicts"] = flips
    out["same_sql_in_every_run_pct"] = _pct(
        [len({recs[i]["pred_sql"] for recs in by_run.values()}) == 1 for i in ids]
    )
    out["correct_in_every_run"] = sum(
        all(recs[i]["final_ok"] for recs in by_run.values()) for i in ids
    )
    out["correct_in_some_run"] = sum(
        any(recs[i]["final_ok"] for recs in by_run.values()) for i in ids
    )
    return out


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("runs", nargs="+", help="result directories with records.jsonl")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    report = variance({Path(d).name: read_jsonl(Path(d) / "records.jsonl") for d in args.runs})
    Path(args.out).write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
