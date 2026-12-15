"""How much does db.execute's 2-decimal rounding matter?

db.execute rounds every float to 2 decimals before results_match sees it. This reruns the saved
gold and predicted SQL of every recorded query (60-question benchmark, prompts v1 and v2, and the
Spider subset for both models) with the rounding at 2 and at 6 decimals and lists each question
whose gold result, predicted result or match verdict differs. No model is called.

    python -m eval.rounding_check        # writes results/rounding_check/summary.json
"""

import json
from pathlib import Path

from t2sql import db, spider
from t2sql.evaluate import results_match
from t2sql.jsonl import read_jsonl

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "results" / "rounding_check"


def verdicts(gold_sql: str, pred_sqls: dict, run, ordered: bool = False) -> dict:
    gold = run(gold_sql)
    out = {"gold": gold["rows"]}
    for name, sql in pred_sqls.items():
        res = run(sql) if sql else None
        out[name] = {
            "rows": res["rows"] if res else None,
            "match": res is not None and results_match(gold, res, ordered=ordered),
        }
    return out


def compare(a: dict, b: dict) -> dict:
    return {
        "gold_rows_differ": a["gold"] != b["gold"],
        "pred_rows_differ": [k for k in a if k != "gold" and a[k]["rows"] != b[k]["rows"]],
        "verdict_changed": [k for k in a if k != "gold" and a[k]["match"] != b[k]["match"]],
    }


def run_all() -> dict:
    out = {}
    questions = {q["id"]: q for q in read_jsonl(ROOT / "eval" / "questions.jsonl")}
    for prompt in ("v1", "v2"):
        changes, n = [], 0
        recs = read_jsonl(ROOT / "results" / prompt / "records.jsonl")
        for r in recs:
            per = {}
            for d in (2, 6):
                db.FLOAT_DECIMALS = d
                per[d] = verdicts(
                    r["gold_sql"],
                    {"final": r["pred_sql"] if r["executable"] else None},
                    lambda s: db.run_query(db.validate(s)),
                    questions[r["id"]].get("ordered", False),
                )
            n += 1
            c = compare(per[2], per[6])
            if c["gold_rows_differ"] or c["pred_rows_differ"] or c["verdict_changed"]:
                changes.append({"id": r["id"], **c})
        out[f"benchmark_{prompt}"] = {
            "questions": n,
            "questions_with_any_difference": len(changes),
            "verdicts_changed": sum(bool(c["verdict_changed"]) for c in changes),
            "details": changes,
        }
    for tag in ("llama-3.2-3b", "qwen2.5-coder-7b"):
        recs = read_jsonl(ROOT / "results" / "spider" / tag / "records.jsonl")
        changes, checked = [], 0
        dbs = {}
        for r in recs:
            sdb = dbs.setdefault(r["db_id"], spider.SpiderDB(spider.db_path(r["db_id"])))
            sqls = {name: st["sql"] for name, st in r["stages"].items() if st["executable"]}
            per = {}
            for d in (2, 6):
                db.FLOAT_DECIMALS = d
                per[d] = verdicts(r["gold_sql"], sqls, sdb.run)
            checked += 1
            c = compare(per[2], per[6])
            if c["gold_rows_differ"] or c["pred_rows_differ"] or c["verdict_changed"]:
                changes.append({"dev_index": r["dev_index"], "db_id": r["db_id"], **c})
        for sdb in dbs.values():
            sdb.close()
        out[f"spider_{tag}"] = {
            "questions": checked,
            "questions_with_any_difference": len(changes),
            "verdicts_changed": sum(bool(c["verdict_changed"]) for c in changes),
            "details": changes,
        }
    db.FLOAT_DECIMALS = 2
    return out


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    res = run_all()
    (OUT / "summary.json").write_text(json.dumps(res, indent=2) + "\n")
    for k, v in res.items():
        print(
            f"{k}: {v['questions']} questions, {v['questions_with_any_difference']} with a result "
            f"difference, {v['verdicts_changed']} verdicts changed"
        )


if __name__ == "__main__":
    main()
