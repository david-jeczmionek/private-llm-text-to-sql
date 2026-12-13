"""Execution-accuracy evaluation of the text-to-SQL pipeline against a local model.

    python -m eval.run_eval --prompt v1           # the prompt as originally deployed
    python -m eval.run_eval --prompt v2           # after the error analysis (default)
    python -m eval.run_eval --limit 5 --no-explain
    python -m eval.plot                           # compare the versions

Results go to results/<prompt>/. Questions are split into "dev" (45, used for the error analysis
that produced v2) and "holdout" (15, written afterwards and only used to score).

For every question in eval/questions.jsonl the model writes SQL (with up to 3 self-correction
attempts), the query runs read-only, and its result is compared with the gold query's result
(see t2sql/evaluate.py). Reported:

  first-attempt EX   the first query the model wrote returns the gold answer
  final EX           the answer after self-correction from database errors
  strict EX          final, and no extra columns
  executable         some attempt produced a query that ran
  answer checks      the one-to-three-sentence answer: numbers that could not be traced to the
                     result, and (for one-row results) whether it states the value at all
"""
import argparse
import json
import platform
import statistics
import time
from collections import defaultdict
from pathlib import Path

from t2sql import db, pipeline
from t2sql.evaluate import results_match
from t2sql.llm import LLMClient

ROOT = Path(__file__).resolve().parent.parent


def states_result(answer: str, row: list) -> bool:
    """Does a one-row answer mention one of the row's values (number at its precision, or text)?"""
    text = answer.lower()
    numbers = [pipeline._to_float(n) for n in pipeline._NUMBER.findall(answer)]
    numbers += [pipeline._to_float(raw) * pipeline._SCALE[unit.lower()]
                for raw, unit in pipeline._SCALED.findall(answer) if pipeline._to_float(raw) is not None]
    for v in row:
        if isinstance(v, str) and v.strip() and v.strip().lower() in text:
            return True
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            if any(x is not None and abs(x - v) <= max(0.051, 0.01 * abs(v)) for x in numbers):
                return True
    return False


def evaluate_one(llm: LLMClient, q: dict, explain: bool, attempts: int, version: str) -> dict:
    gold = db.run_query(db.validate(q["gold_sql"]))
    started = time.monotonic()
    out = pipeline.write_and_run(llm, q["question"], q.get("history"), max_attempts=attempts, version=version)
    sql_seconds = time.monotonic() - started
    pred = out["result"]
    ordered = q.get("ordered", False)
    final_ok = pred is not None and results_match(gold, pred, ordered=ordered)
    rec = {
        "id": q["id"], "split": q.get("split", "dev"), "category": q["category"], "question": q["question"],
        "gold_sql": q["gold_sql"], "pred_sql": out["sql"],
        "attempts": out["attempts"], "n_attempts": len(out["attempts"]),
        "executable": pred is not None,
        "first_attempt_ok": final_ok and out["attempts"][0]["error"] is None,
        "final_ok": final_ok,
        "strict_ok": pred is not None and results_match(gold, pred, ordered=ordered, strict=True),
        "gold_rows": gold["rows"][:5], "pred_rows": (pred or {}).get("rows", [])[:5],
        "sql_seconds": round(sql_seconds, 2),
    }
    if explain and pred is not None:
        ans = pipeline.explain(llm, q["question"], out["sql"], pred, version)
        rec.update(answer=ans["answer"], unverified=ans["unverified"], answer_seconds=ans["llm_seconds"])
        if len(pred["rows"]) == 1:
            rec["states_result"] = states_result(ans["answer"], pred["rows"][0])
    rec["total_seconds"] = round(time.monotonic() - started, 2)
    return rec


def pct(xs) -> float:
    xs = list(xs)
    return round(100.0 * sum(xs) / len(xs), 1) if xs else float("nan")


def scores(records: list[dict]) -> dict:
    return {"n": len(records),
            "first_attempt_ex": pct(r["first_attempt_ok"] for r in records),
            "final_ex": pct(r["final_ok"] for r in records),
            "strict_ex": pct(r["strict_ok"] for r in records)}


def summarise(records: list[dict], meta: dict) -> dict:
    by_cat, by_split = defaultdict(list), defaultdict(list)
    for r in records:
        by_split[r["split"]].append(r)
        if r["split"] == "dev":
            by_cat[r["category"]].append(r)
    explained = [r for r in records if "answer" in r]
    one_row = [r for r in explained if "states_result" in r]
    seconds = sorted(r["sql_seconds"] for r in records)
    return {
        **meta,
        "n_questions": len(records),
        "first_attempt_ex": pct(r["first_attempt_ok"] for r in records),
        "final_ex": pct(r["final_ok"] for r in records),
        "strict_ex": pct(r["strict_ok"] for r in records),
        "executable": pct(r["executable"] for r in records),
        "fixed_by_self_correction": sum(r["final_ok"] and not r["first_attempt_ok"] for r in records),
        "answers_with_untraced_numbers": sum(bool(r["unverified"]) for r in explained),
        "answers_explained": len(explained),
        "one_row_answers_stating_value": f"{sum(r['states_result'] for r in one_row)}/{len(one_row)}",
        "sql_seconds_median": round(statistics.median(seconds), 1),
        "sql_seconds_p90": round(seconds[int(0.9 * (len(seconds) - 1))], 1),
        "total_seconds_median": round(statistics.median(r["total_seconds"] for r in records), 1),
        "by_split": {k: scores(rs) for k, rs in by_split.items()},
        "by_category_dev": {c: scores(rs) for c, rs in by_cat.items()},
    }


def markdown(summary: dict, records: list[dict]) -> str:
    s = summary
    lines = [
        f"# Evaluation: {s['model']}, prompt {s['prompt']}, on {s['hardware']}", "",
        f"{s['n_questions']} questions, run {s['date']}. Temperature 0.", "",
        "| Split | n | First attempt | Final | Strict |", "|---|---|---|---|---|",
        *[f"| {k} | {v['n']} | {v['first_attempt_ex']} % | {v['final_ex']} % | {v['strict_ex']} % |"
          for k, v in s["by_split"].items()],
        "", "All questions:", "",
        "| Metric | Value |", "|---|---|",
        f"| Execution accuracy, first attempt | {s['first_attempt_ex']} % |",
        f"| Execution accuracy, after self-correction | {s['final_ex']} % |",
        f"| Execution accuracy, strict (no extra columns) | {s['strict_ex']} % |",
        f"| Questions with a query that runs | {s['executable']} % |",
        f"| Fixed by feeding back the database error | {s['fixed_by_self_correction']} |",
        f"| Answers with a number not found in the result | {s['answers_with_untraced_numbers']} of {s['answers_explained']} |",
        f"| One-row answers that state the value | {s['one_row_answers_stating_value']} |",
        f"| SQL time per question, median / p90 | {s['sql_seconds_median']} s / {s['sql_seconds_p90']} s |",
        f"| Question to answer, median | {s['total_seconds_median']} s |",
        "", "## By category (dev split)", "", "| Category | n | First attempt | Final |", "|---|---|---|---|",
    ]
    for c, v in s["by_category_dev"].items():
        lines.append(f"| {c} | {v['n']} | {v['first_attempt_ex']} % | {v['final_ex']} % |")
    lines += ["", "## Failures", ""]
    for r in records:
        if not r["final_ok"]:
            err = r["attempts"][-1]["error"]
            lines += [f"**{r['id']} ({r['split']}, {r['category']})** {r['question']}", "",
                      "```sql", r["pred_sql"], "```",
                      f"Error: {err}" if err else f"Returned {r['pred_rows'][:3]}, expected {r['gold_rows'][:3]}", ""]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--questions", default=str(ROOT / "eval" / "questions.jsonl"))
    ap.add_argument("--prompt", choices=pipeline.VERSIONS, default=pipeline.DEFAULT_VERSION)
    ap.add_argument("--out", default="", help="default: results/<prompt>")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--attempts", type=int, default=pipeline.MAX_SQL_ATTEMPTS)
    ap.add_argument("--no-explain", action="store_true", help="skip the answer sentence (SQL only)")
    ap.add_argument("--model-label", default="Llama 3.2 3B Instruct (Q4_K_M)")
    ap.add_argument("--hardware", default=f"{platform.machine()} CPU")
    args = ap.parse_args()

    questions = [json.loads(line) for line in open(args.questions) if line.strip()]
    if args.limit:
        questions = questions[:args.limit]
    llm = LLMClient()
    llm.wait_ready()
    records = []
    for q in questions:
        rec = evaluate_one(llm, q, explain=not args.no_explain, attempts=args.attempts, version=args.prompt)
        records.append(rec)
        mark = "ok " if rec["final_ok"] else "FAIL"
        print(f"{mark} {rec['id']} {rec['category']:13s} {rec['n_attempts']} att {rec['total_seconds']:5.1f} s  {q['question']}",
              flush=True)

    meta = {"model": args.model_label, "prompt": args.prompt, "hardware": args.hardware,
            "date": time.strftime("%Y-%m-%d"),
            "attempts_allowed": args.attempts}
    summary = summarise(records, meta)
    out = Path(args.out or ROOT / "results" / args.prompt)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "records.jsonl", "w") as f:
        for r in records:
            f.write(json.dumps(r, default=str) + "\n")
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    (out / "report.md").write_text(markdown(summary, records))
    print(json.dumps({k: v for k, v in summary.items() if k != "by_category_dev"}, indent=2))


if __name__ == "__main__":
    main()
