"""How much does db.execute's 2-decimal rounding matter?

db.execute rounds every float to 2 decimals before results_match sees it. This reruns the saved
gold and predicted SQL of every committed run, with the rounding at 2 and at 6 decimals, and lists
each question whose gold result, predicted result or verdict (lenient or strict matcher) differs.
The runs are every results/**/records.jsonl: the benchmark runs (every directory outside
results/spider, each final query) and the Spider subset for both models (every executable
stage). No model is called.

    python -m eval.rounding_check                   # writes results/rounding_check/summary.json
    python -m eval.rounding_check --benchmark-only  # no Spider data needed: recomputes the
                                                    # benchmark entries, keeps the Spider ones
"""

import argparse
import json
from pathlib import Path

from t2sql import db, spider
from t2sql.evaluate import results_match
from t2sql.jsonl import read_jsonl

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
OUT = RESULTS / "rounding_check"
SPIDER_TAGS = ("llama-3.2-3b", "qwen2.5-coder-7b")


def verdicts(gold_sql: str, pred_sqls: dict, run, ordered: bool = False) -> dict:
    gold = run(gold_sql)
    out = {"gold": gold["rows"]}
    for name, sql in pred_sqls.items():
        res = run(sql) if sql else None
        out[name] = {
            "rows": res["rows"] if res else None,
            "match": res is not None and results_match(gold, res, ordered=ordered),
            "strict": res is not None and results_match(gold, res, ordered=ordered, strict=True),
        }
    return out


def compare(a: dict, b: dict) -> dict:
    preds = [k for k in a if k != "gold"]
    return {
        "gold_rows_differ": a["gold"] != b["gold"],
        "pred_rows_differ": [k for k in preds if a[k]["rows"] != b[k]["rows"]],
        "verdict_changed": [
            k for k in preds if (a[k]["match"], a[k]["strict"]) != (b[k]["match"], b[k]["strict"])
        ],
    }


def benchmark_runs() -> list[Path]:
    """Every committed benchmark run: a directory under results/ with a records.jsonl, outside
    results/spider. Top-level runs first."""
    runs = [p.parent for p in RESULTS.rglob("records.jsonl")]
    runs = [r for r in runs if r.relative_to(RESULTS).parts[0] != "spider"]
    return sorted(runs, key=lambda r: (len(r.relative_to(RESULTS).parts), r.as_posix()))


def _entry(questions: int, changes: list[dict]) -> dict:
    return {
        "questions": questions,
        "questions_with_any_difference": len(changes),
        "verdicts_changed": sum(bool(c["verdict_changed"]) for c in changes),
        "details": changes,
    }


def check_at_both_precisions(gold_sql: str, pred_sqls: dict, run, ordered: bool) -> dict:
    per = {}
    for d in (2, 6):
        db.FLOAT_DECIMALS = d
        per[d] = verdicts(gold_sql, pred_sqls, run, ordered)
    db.FLOAT_DECIMALS = 2
    return compare(per[2], per[6])


def _changed(c: dict) -> bool:
    return bool(c["gold_rows_differ"] or c["pred_rows_differ"] or c["verdict_changed"])


def check_benchmark(run_dir: Path, questions: dict) -> dict:
    changes, n = [], 0
    for r in read_jsonl(run_dir / "records.jsonl"):
        c = check_at_both_precisions(
            r["gold_sql"],
            {"final": r["pred_sql"] if r["executable"] else None},
            lambda s: db.run_query(db.validate(s)),
            questions[r["id"]].get("ordered", False),
        )
        n += 1
        if _changed(c):
            changes.append({"id": r["id"], **c})
    return _entry(n, changes)


def check_spider(tag: str) -> dict:
    changes, n, dbs = [], 0, {}
    for r in read_jsonl(RESULTS / "spider" / tag / "records.jsonl"):
        sdb = dbs.setdefault(r["db_id"], spider.SpiderDB(spider.db_path(r["db_id"])))
        sqls = {name: st["sql"] for name, st in r["stages"].items() if st["executable"]}
        c = check_at_both_precisions(r["gold_sql"], sqls, sdb.run, False)
        n += 1
        if _changed(c):
            changes.append({"dev_index": r["dev_index"], "db_id": r["db_id"], **c})
    for sdb in dbs.values():
        sdb.close()
    return _entry(n, changes)


def run_all(benchmark_only: bool = False, previous: dict | None = None) -> dict:
    """Every benchmark run, then both Spider runs; with benchmark_only the Spider entries are
    taken from previous (the committed summary) instead of recomputed."""
    questions = {q["id"]: q for q in read_jsonl(ROOT / "eval" / "questions.jsonl")}
    out = {
        f"benchmark_{run.relative_to(RESULTS).as_posix()}": check_benchmark(run, questions)
        for run in benchmark_runs()
    }
    for tag in SPIDER_TAGS:
        key = f"spider_{tag}"
        if not benchmark_only:
            out[key] = check_spider(tag)
        elif previous and key in previous:
            out[key] = previous[key]
    return out


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "--benchmark-only",
        action="store_true",
        help="recompute the benchmark entries only and keep the Spider ones (no Spider data)",
    )
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / "summary.json"
    previous = json.loads(path.read_text()) if path.exists() else None
    res = run_all(args.benchmark_only, previous)
    path.write_text(json.dumps(res, indent=2) + "\n")
    for k, v in res.items():
        print(
            f"{k}: {v['questions']} questions, {v['questions_with_any_difference']} with a result "
            f"difference, {v['verdicts_changed']} verdicts changed"
        )


if __name__ == "__main__":
    main()
