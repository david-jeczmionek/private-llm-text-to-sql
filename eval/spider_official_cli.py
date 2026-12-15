"""Cross-check: run the official Spider evaluation end to end on the saved predictions.

    python -m eval.spider_official_cli --tag llama-3.2-3b

run_spider.py scores every question with the official execution-match function. This script
instead writes the predictions and gold queries in the official file format and calls the
official evaluate() (the same code path as `python evaluation.py --etype all`), which also reports
exact set match. Its output is saved to results/spider/<tag>/official_cli.txt and the parsed
numbers to official_cli.json, together with any difference from run_spider's per-question counts.

The CLI prints totals only. To compare question by question, the script also runs the official
parser, execution match and exact match on each of the same one-line strings, and saves the
questions where execution match disagrees with run_spider, the predictions the official parser
cannot read (it scores those as an empty query, so they always fail exact match), and why.

Two known reasons the counts can differ: the official script replaces the word "value" with "1"
in every prediction (meant for models that predict value placeholders), and predictions that
timed out on the read-only connection are replaced by a query that returns nothing useful,
because the official executor has no working timeout.
"""

import argparse
import contextlib
import io
import json
import re
import traceback
from collections import Counter
from pathlib import Path

from t2sql import spider
from t2sql.jsonl import read_jsonl

ROOT = Path(__file__).resolve().parent.parent
LEVELS = ("easy", "medium", "hard", "extra", "all")
PLACEHOLDER = "SELECT 'no runnable query'"


def _one_line(sql: str) -> str:
    """The official files hold one query per line; spaces inside literals are kept."""
    return re.sub(r"[\r\n\t]+", " ", sql).strip()


def parse_failure(e: Exception) -> str:
    """Why the official parser (process_sql.get_sql) rejected a query, in words."""
    msg = str(e).strip("'\"")
    where = traceback.extract_tb(e.__traceback__)[-1].name if e.__traceback__ else ""
    if isinstance(e, KeyError):
        if msg == "left":
            return "LEFT JOIN"
        return "column not in that table" if "." in msg else "table alias without AS"
    if isinstance(e, AssertionError):
        if msg == "Error col: as":
            return "column alias (AS name)"
        if msg.startswith("Error col:"):
            return "unknown column or keyword"
        if "'select' not found" in str(e):
            return "WITH clause"
        if not msg and where == "parse_value":
            return "IN list of literal values"
    return f"other ({type(e).__name__})"


def per_question(off, kmaps: dict, db_id: str, g_str: str, p_str: str) -> dict:
    """Official parse, execution match and exact match of one prediction, as evaluate() does."""
    db = str(spider.db_path(db_id))
    with contextlib.redirect_stdout(io.StringIO()):
        schema = off.process_sql.Schema(off.process_sql.get_schema(db))
        g_sql = off.process_sql.get_sql(schema, g_str)
        try:
            p_sql, failure = off.process_sql.get_sql(schema, p_str), None
        except Exception as e:  # noqa: BLE001 - the official script catches everything here too
            p_sql, failure = None, parse_failure(e)
        exec_ok = bool(
            off.exec_eval.eval_exec_match(
                db=db,
                p_str=p_str,
                g_str=g_str,
                plug_value=False,
                keep_distinct=False,
                progress_bar_for_each_datapoint=False,
            )
        )
        exact = False
        if p_sql is not None:
            ev, kmap = off.evaluation, kmaps[db_id]
            g_sql = ev.rebuild_sql_col(
                ev.build_valid_col_units(g_sql["from"]["table_units"], schema),
                ev.rebuild_sql_val(g_sql),
                kmap,
            )
            p_sql = ev.rebuild_sql_col(
                ev.build_valid_col_units(p_sql["from"]["table_units"], schema),
                ev.rebuild_sql_val(p_sql),
                kmap,
            )
            exact = bool(ev.Evaluator().eval_exact_match(p_sql, g_sql))
    return {"parse_failure": failure, "exec": exec_ok, "exact": exact}


def parse_scores(text: str) -> dict:
    out = {}
    for key, label in (("count", "count"), ("execution", "execution"), ("exact", "exact match")):
        for line in text.splitlines():
            if re.match(rf"^{label}\s", line):
                vals = line[len(label) :].split()
                out[key] = dict(zip(LEVELS, [float(v) for v in vals[: len(LEVELS)]], strict=False))
                break
    return out


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--tag", required=True)
    ap.add_argument("--stage", default="repair", choices=("first", "retry", "repair"))
    args = ap.parse_args()

    out_dir = ROOT / "results" / "spider" / args.tag
    records = read_jsonl(out_dir / "records.jsonl")
    work = spider.DATA_DIR / "official_cli" / args.tag
    work.mkdir(parents=True, exist_ok=True)
    replaced = 0
    pairs = []
    with open(work / "gold.txt", "w") as g, open(work / "pred.txt", "w") as p:
        for r in records:
            st = r["stages"][args.stage]
            errors = [a["error"] or "" for a in r["attempts"]]
            timed_out = not st["executable"] and any("longer than" in e for e in errors)
            sql = _one_line(st["sql"])
            if timed_out or not sql:
                sql, replaced = PLACEHOLDER, replaced + 1
            g.write(f"{_one_line(r['gold_sql'])}\t{r['db_id']}\n")
            p.write(sql + "\n")
            pairs.append(
                (_one_line(r["gold_sql"]), sql.replace("value", "1"))
            )  # what evaluate() reads

    off = spider.load_official()
    kmaps = off.evaluation.build_foreign_key_map_from_json(str(spider.SPIDER_DIR / "tables.json"))
    each = [
        per_question(off, kmaps, r["db_id"], g_str, p_str)
        for r, (g_str, p_str) in zip(records, pairs, strict=False)
    ]
    unparsable = [(r, q) for r, q in zip(records, each, strict=False) if q["parse_failure"]]
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        off.evaluation.evaluate(
            str(work / "gold.txt"),
            str(work / "pred.txt"),
            str(spider.SPIDER_DIR / "database"),
            "all",
            kmaps,
            False,
            False,
            False,
        )
    text = buf.getvalue()
    text = (
        "\n".join(line for line in text.splitlines() if not line.startswith("Evaluating ")) + "\n"
    )
    (out_dir / "official_cli.txt").write_text(text)
    parsed = parse_scores(text)
    mine = {
        h: sum(r["stages"][args.stage]["official"] for r in records if r["hardness"] == h)
        for h in LEVELS[:4]
    }
    mine["all"] = sum(mine.values())
    cli = {h: round(parsed["execution"][h] * parsed["count"][h]) for h in LEVELS}
    with_value = sum("value" in r["stages"][args.stage]["sql"].lower() for r in records)
    exec_correct = [q["exec"] for q in each]
    result = {
        "stage": args.stage,
        "official_cli": parsed,
        "cli_exec_correct": cli,
        "run_spider_official_correct": mine,
        "difference": {h: cli[h] - mine[h] for h in LEVELS},
        "per_question_exec_correct": sum(exec_correct),
        "per_question_exact_correct": sum(q["exact"] for q in each),
        "per_question_disagreements_with_run_spider": [
            r["dev_index"]
            for r, q in zip(records, each, strict=False)
            if q["exec"] != r["stages"][args.stage]["official"]
        ],
        "predictions_unparsable": len(unparsable),
        "unparsable_but_exec_correct": sum(q["exec"] for _, q in unparsable),
        "exec_correct_but_exact_wrong": sum(q["exec"] and not q["exact"] for q in each),
        "unparsable_causes": dict(Counter(q["parse_failure"] for _, q in unparsable).most_common()),
        "unparsable_but_exec_correct_causes": dict(
            Counter(q["parse_failure"] for _, q in unparsable if q["exec"]).most_common()
        ),
        "predictions_replaced_timeout_or_empty": replaced,
        "predictions_containing_word_value": with_value,
    }
    (out_dir / "official_cli.json").write_text(json.dumps(result, indent=2) + "\n")
    print(text)
    print(json.dumps({k: v for k, v in result.items() if k != "official_cli"}, indent=1))


if __name__ == "__main__":
    main()
