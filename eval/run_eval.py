"""Execution-accuracy evaluation of the text-to-SQL pipeline against a local model.

    python -m eval.run_eval --prompt v1           # the initial prompt
    python -m eval.run_eval --prompt v2           # after the error analysis (default)
    python -m eval.run_eval --limit 5 --no-explain
    python -m eval.run_eval --prompt v2 --rescore # rescore saved records, no model
    python -m eval.run_eval --prompt v2 --shuffle 1 --out results/qwen2.5-coder-7b/v2_run1
    python -m eval.plot                           # compare the versions

Results go to results/<prompt>/ (or --out). Questions are split into "dev" (45, used for the error
analysis that produced v2) and "holdout" (55, not used to write v1 or v2): h01-h15 were written
after the v1 error analysis (batch 1, with the dev questions the 60 questions of the v1 and v2
runs), h16-h55 later, before any model was run on them (batch 2). The v3 views were designed from
the v2 failures on the 60 questions, batch 1 included, so for v3 only batch 2 is held out and
summaries label batch 1 "batch 1" instead (split_of). --batch 1 runs the 60 questions only.
--shuffle SEED asks the questions in a random order (records are still written in file order), to
measure how much a run changes when only the order of the requests changes.

For every question in eval/questions.jsonl the model writes SQL (with up to 3 self-correction
attempts), the query runs read-only, and its result is compared with the gold query's result
(see t2sql/evaluate.py). Reported:

  first-attempt EX   the first query the model wrote returns the gold answer
  final EX           the answer after self-correction from database errors
  strict EX          final, and no extra columns
  executable         some attempt produced a query that ran
  answer checks      the one-to-three-sentence answer: numbers that could not be traced to the
                     result, and (for one-row results) whether it states the value

--rescore re-runs the saved gold and predicted SQL from results/<prompt>/records.jsonl on
data/company.db and recomputes the match flags and states_result with the current rules. The
model is not called; its SQL and answers stay as recorded.
"""

import argparse
import json
import platform
import random
import re
import statistics
import time
from collections import defaultdict
from pathlib import Path

from eval import stats
from t2sql import db, pipeline, seed
from t2sql.evaluate import results_match
from t2sql.jsonl import read_jsonl
from t2sql.llm import LLMClient

ROOT = Path(__file__).resolve().parent.parent


def states_result(answer: str, row: list) -> bool:
    """Does a one-row answer state the result?

    If the row has a number, the answer must show one of the row's numbers at the precision it
    is written with, the same test as pipeline.unverified_numbers: "EUR 9.7 million" states
    9,737,370.3, "EUR 1,288,656.87" does not state 1,287,656.87, and a correct name next to a
    wrong total does not count. A row without numbers is stated when one of its text values
    appears in the answer.
    """
    numbers = [v for v in row if isinstance(v, (int, float)) and not isinstance(v, bool)]
    if numbers:
        return any(
            pipeline.written_as(text, value, scale, k)
            for text, value, scale, _ in pipeline.numbers_in(answer)
            for v in numbers
            for k in pipeline.readings(v)
        )
    lowered = answer.lower()
    return any(isinstance(v, str) and v.strip() and v.strip().lower() in lowered for v in row)


def evaluate_one(llm: LLMClient, q: dict, explain: bool, attempts: int, version: str) -> dict:
    gold = db.run_query(db.validate(q["gold_sql"]))
    started = time.monotonic()
    out = pipeline.write_and_run(
        llm, q["question"], q.get("history"), max_attempts=attempts, version=version
    )
    sql_seconds = time.monotonic() - started
    pred = out["result"]
    ordered = q.get("ordered", False)
    final_ok = pred is not None and results_match(gold, pred, ordered=ordered)
    rec = {
        "id": q["id"],
        "split": q.get("split", "dev"),
        "batch": q.get("batch", 1),
        "category": q["category"],
        "question": q["question"],
        "gold_sql": q["gold_sql"],
        "pred_sql": out["sql"],
        "attempts": out["attempts"],
        "n_attempts": len(out["attempts"]),
        "executable": pred is not None,
        "first_attempt_ok": final_ok and out["attempts"][0]["error"] is None,
        "final_ok": final_ok,
        "strict_ok": pred is not None and results_match(gold, pred, ordered=ordered, strict=True),
        "gold_rows": gold["rows"][:5],
        "pred_rows": (pred or {}).get("rows", [])[:5],
        "sql_seconds": round(sql_seconds, 2),
    }
    if explain and pred is not None:
        ans = pipeline.explain(llm, q["question"], out["sql"], pred, version)
        rec.update(
            answer=ans["answer"], unverified=ans["unverified"], answer_seconds=ans["llm_seconds"]
        )
        if len(pred["rows"]) == 1:
            rec["states_result"] = states_result(ans["answer"], pred["rows"][0])
    rec["total_seconds"] = round(time.monotonic() - started, 2)
    return rec


def pct(xs) -> float:
    xs = list(xs)
    return round(100.0 * sum(xs) / len(xs), 1) if xs else float("nan")


def scores(records: list[dict]) -> dict:
    """Accuracies in percent; final_ex_wilson95 is the 95% Wilson interval of final_ex."""
    return {
        "n": len(records),
        "first_attempt_ex": pct(r["first_attempt_ok"] for r in records),
        "final_ex": pct(r["final_ok"] for r in records),
        "final_ex_wilson95": list(stats.wilson(sum(r["final_ok"] for r in records), len(records))),
        "strict_ex": pct(r["strict_ok"] for r in records),
    }


SCHEMA_OBJECTS = (*seed.TABLES, seed.VIEW_NAME, *seed.V3_VIEWS)

# The held-out batches of each prompt: the batches whose results were not used to write it. The v2
# rules come from the v1 failures on the dev questions. The v3 views come from the v2 failures on
# the dev questions and batch 1 (docs/V2_FAILURES.md, results/v2/failures.csv), so batch 1 is not
# held out for v3.
HELD_OUT_BATCHES = {"v1": (1, 2), "v2": (1, 2), "v3": (2,)}


def split_of(record: dict, prompt: str) -> str:
    """The split label of a question for a prompt: dev, holdout (held out for this prompt), or
    batch <n> for a batch the prompt was designed on."""
    if record["split"] == "dev":
        return "dev"
    batch = record.get("batch", 1)
    return "holdout" if batch in HELD_OUT_BATCHES[prompt] else f"batch {batch}"


def queries_using(records: list[dict]) -> dict[str, int]:
    """Number of final queries that name each table or view (as a whole word)."""
    sqls = [r["pred_sql"].lower() for r in records if r.get("pred_sql")]
    return {
        name: sum(bool(re.search(rf"\b{name}\b", sql)) for sql in sqls) for name in SCHEMA_OBJECTS
    }


def summarise(records: list[dict], meta: dict) -> dict:
    by_cat, by_split = defaultdict(list), defaultdict(list)
    for r in records:
        by_split[split_of(r, meta["prompt"])].append(r)
        if r["split"] == "dev":
            by_cat[r["category"]].append(r)
    explained = [r for r in records if "answer" in r]
    one_row = [r for r in explained if "states_result" in r]
    one_row_non_null = [r for r in one_row if any(v is not None for v in r["pred_rows"][0])]
    seconds = sorted(r["sql_seconds"] for r in records)
    return {
        **meta,
        "n_questions": len(records),
        "first_attempt_ex": pct(r["first_attempt_ok"] for r in records),
        "final_ex": pct(r["final_ok"] for r in records),
        "final_ex_wilson95": list(stats.wilson(sum(r["final_ok"] for r in records), len(records))),
        "strict_ex": pct(r["strict_ok"] for r in records),
        "executable": pct(r["executable"] for r in records),
        "fixed_by_self_correction": sum(
            r["final_ok"] and not r["first_attempt_ok"] for r in records
        ),
        "answers_with_untraced_numbers": sum(bool(r["unverified"]) for r in explained),
        "answers_explained": len(explained),
        "one_row_answers_stating_value": f"{sum(r['states_result'] for r in one_row)}/{len(one_row)}",
        "one_row_non_null_answers_stating_value": f"{sum(r['states_result'] for r in one_row_non_null)}/{len(one_row_non_null)}",
        "sql_seconds_median": round(statistics.median(seconds), 1),
        "sql_seconds_p90": round(seconds[int(0.9 * (len(seconds) - 1))], 1),
        "total_seconds_median": round(statistics.median(r["total_seconds"] for r in records), 1),
        "final_queries_using": queries_using(records),
        "held_out_batches": list(HELD_OUT_BATCHES[meta["prompt"]]),
        "by_split": {k: scores(rs) for k, rs in by_split.items()},
        **(
            {
                "holdout_by_batch": {
                    f"batch {b}": scores([r for r in by_split["holdout"] if r.get("batch", 1) == b])
                    for b in sorted({r.get("batch", 1) for r in by_split["holdout"]})
                }
            }
            if len({r.get("batch", 1) for r in by_split.get("holdout", [])}) > 1
            else {}
        ),
        "by_category_dev": {c: scores(rs) for c, rs in by_cat.items()},
    }


_V1_V2_NOTE = (
    "holdout: questions written after the v1 error analysis (h01-h55), not used to write the v1 "
    "or v2 prompt."
)
HELD_OUT_NOTE = {
    "v1": _V1_V2_NOTE,
    "v2": _V1_V2_NOTE,
    "v3": (
        "holdout: batch 2 (h16-h55), the only questions not used to design the v3 views. Batch 1 "
        "(h01-h15) is held out for v1 and v2 only: the v3 views were designed from the v2 "
        "failures on the dev questions and batch 1."
    ),
}


def markdown(summary: dict, records: list[dict]) -> str:
    s = summary
    lines = [
        f"# Evaluation: {s['model']}, prompt {s['prompt']}, on {s['hardware']}",
        "",
        f"{s['n_questions']} questions, run {s['date']}. Temperature 0.",
        "",
        HELD_OUT_NOTE[s["prompt"]],
        "",
        "| Split | n | First attempt | Final | Strict |",
        "|---|---|---|---|---|",
        *[
            f"| {k} | {v['n']} | {v['first_attempt_ex']} % | {v['final_ex']} % | {v['strict_ex']} % |"
            for k, v in s["by_split"].items()
        ],
        "",
        "All questions:",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Execution accuracy, first attempt | {s['first_attempt_ex']} % |",
        f"| Execution accuracy, after self-correction | {s['final_ex']} % |",
        f"| Execution accuracy, strict (no extra columns) | {s['strict_ex']} % |",
        f"| Questions with a query that runs | {s['executable']} % |",
        f"| Fixed by feeding back the database error | {s['fixed_by_self_correction']} |",
        f"| Answers with a number not found in the result | {s['answers_with_untraced_numbers']} of {s['answers_explained']} |",
        f"| One-row answers that state the value | {s['one_row_answers_stating_value']} |",
        f"| Same, results that are not all NULL | {s['one_row_non_null_answers_stating_value']} |",
        f"| SQL time per question, median / p90 | {s['sql_seconds_median']} s / {s['sql_seconds_p90']} s |",
        f"| Question to answer, median | {s['total_seconds_median']} s |",
        "",
        "## By category (dev split)",
        "",
        "| Category | n | First attempt | Final |",
        "|---|---|---|---|",
    ]
    for c, v in s["by_category_dev"].items():
        lines.append(f"| {c} | {v['n']} | {v['first_attempt_ex']} % | {v['final_ex']} % |")
    lines += ["", "## Failures", ""]
    for r in records:
        if not r["final_ok"]:
            err = r["attempts"][-1]["error"]
            lines += [
                f"**{r['id']} ({split_of(r, s['prompt'])}, {r['category']})** {r['question']}",
                "",
                "```sql",
                r["pred_sql"],
                "```",
                f"Error: {err}"
                if err
                else f"Returned {r['pred_rows'][:3]}, expected {r['gold_rows'][:3]}",
                "",
            ]
    return "\n".join(lines) + "\n"


def rescore(records: list[dict], questions: list[dict]) -> list[dict]:
    """Recomputes the match flags, states_result and the number check (unverified) of saved
    records without the model."""
    by_id = {q["id"]: q for q in questions}
    out = []
    for r in records:
        gold = db.run_query(db.validate(r["gold_sql"]))
        pred = db.run_query(db.validate(r["pred_sql"])) if r["executable"] else None
        if gold["rows"][:5] != r["gold_rows"] or (pred or {}).get("rows", [])[:5] != r["pred_rows"]:
            raise SystemExit(
                f"{r['id']}: results differ from the recorded run; rebuild data/company.db with t2sql.seed"
            )
        ordered = by_id[r["id"]].get("ordered", False)
        final_ok = pred is not None and results_match(gold, pred, ordered=ordered)
        r = {
            **r,
            "first_attempt_ok": final_ok and r["attempts"][0]["error"] is None,
            "final_ok": final_ok,
            "strict_ok": pred is not None
            and results_match(gold, pred, ordered=ordered, strict=True),
        }
        if "states_result" in r:
            r["states_result"] = states_result(r["answer"], pred["rows"][0])
        if "answer" in r:
            facts = pipeline.computed_facts(pred, r["pred_sql"])
            r["unverified"] = pipeline.unverified_numbers(r["answer"], pred, facts, r["question"])
        out.append(r)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--questions", default=str(ROOT / "eval" / "questions.jsonl"))
    ap.add_argument("--prompt", choices=pipeline.VERSIONS, default=pipeline.DEFAULT_VERSION)
    ap.add_argument("--out", default="", help="default: results/<prompt>")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--batch", type=int, default=0, help="only questions of this batch (1 or 2)")
    ap.add_argument("--shuffle", type=int, default=None, metavar="SEED", help="random order")
    ap.add_argument("--attempts", type=int, default=pipeline.MAX_SQL_ATTEMPTS)
    ap.add_argument("--no-explain", action="store_true", help="skip the answer sentence (SQL only)")
    ap.add_argument("--model-label", default="Llama 3.2 3B Instruct (Q4_K_M)")
    ap.add_argument("--hardware", default=f"{platform.machine()} CPU")
    ap.add_argument(
        "--rescore",
        action="store_true",
        help="rescore results/<prompt>/records.jsonl without the model",
    )
    args = ap.parse_args()

    questions = read_jsonl(args.questions)
    out = Path(args.out or ROOT / "results" / args.prompt)
    if args.rescore:
        old = read_jsonl(out / "records.jsonl")
        records = rescore(old, questions)
        for a, b in zip(old, records, strict=False):
            changed = [
                k
                for k in (
                    "first_attempt_ok",
                    "final_ok",
                    "strict_ok",
                    "states_result",
                    "unverified",
                )
                if a.get(k) != b.get(k)
            ]
            if changed:
                print(f"{b['id']}: " + ", ".join(f"{k} {a.get(k)} -> {b.get(k)}" for k in changed))
        meta = json.loads((out / "summary.json").read_text())
        keys = ("model", "prompt", "hardware", "date", "attempts_allowed", "order_seed", "batch")
        meta = {k: meta[k] for k in keys if k in meta}
    else:
        if args.batch:
            questions = [q for q in questions if q.get("batch", 1) == args.batch]
        if args.limit:
            questions = questions[: args.limit]
        order = list(questions)
        if args.shuffle is not None:
            random.Random(args.shuffle).shuffle(order)
        llm = LLMClient()
        llm.wait_ready()
        records = []
        for q in order:
            rec = evaluate_one(
                llm, q, explain=not args.no_explain, attempts=args.attempts, version=args.prompt
            )
            records.append(rec)
            mark = "ok " if rec["final_ok"] else "FAIL"
            print(
                f"{mark} {rec['id']} {rec['category']:13s} {rec['n_attempts']} att {rec['total_seconds']:5.1f} s  "
                f"{q['question']}",
                flush=True,
            )
        meta = {
            "model": args.model_label,
            "prompt": args.prompt,
            "hardware": args.hardware,
            "date": time.strftime("%Y-%m-%d"),
            "attempts_allowed": args.attempts,
            "order_seed": args.shuffle,
            "batch": args.batch or "all",
        }
        position = {q["id"]: i for i, q in enumerate(questions)}
        records.sort(key=lambda r: position[r["id"]])
    summary = summarise(records, meta)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "records.jsonl", "w") as f:
        for r in records:
            f.write(json.dumps(r, default=str) + "\n")
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    (out / "report.md").write_text(markdown(summary, records))
    print(json.dumps({k: v for k, v in summary.items() if k != "by_category_dev"}, indent=2))


if __name__ == "__main__":
    main()
