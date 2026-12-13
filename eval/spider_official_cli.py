"""Cross-check: run the official Spider evaluation end to end on the saved predictions.

    python -m eval.spider_official_cli --tag llama-3.2-3b

run_spider.py scores every question with the official execution-match function. This script
instead writes the predictions and gold queries in the official file format and calls the
official evaluate() (the same code path as `python evaluation.py --etype all`), which also reports
exact set match. Its output is saved to results/spider/<tag>/official_cli.txt and the parsed
numbers to official_cli.json, together with any difference from run_spider's per-question counts.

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
from pathlib import Path

from t2sql import spider

ROOT = Path(__file__).resolve().parent.parent
LEVELS = ("easy", "medium", "hard", "extra", "all")
PLACEHOLDER = "SELECT 'no runnable query'"


def _one_line(sql: str) -> str:
    """The official files hold one query per line; spaces inside literals are kept."""
    return re.sub(r"[\r\n\t]+", " ", sql).strip()


def parse_scores(text: str) -> dict:
    out = {}
    for key, label in (("count", "count"), ("execution", "execution"), ("exact", "exact match")):
        for line in text.splitlines():
            if re.match(rf"^{label}\s", line):
                vals = line[len(label):].split()
                out[key] = dict(zip(LEVELS, [float(v) for v in vals[:len(LEVELS)]]))
                break
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tag", required=True)
    ap.add_argument("--stage", default="repair", choices=("first", "retry", "repair"))
    args = ap.parse_args()

    out_dir = ROOT / "results" / "spider" / args.tag
    records = [json.loads(line) for line in open(out_dir / "records.jsonl")]
    work = spider.DATA_DIR / "official_cli" / args.tag
    work.mkdir(parents=True, exist_ok=True)
    replaced = 0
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

    off = spider.load_official()
    kmaps = off.evaluation.build_foreign_key_map_from_json(str(spider.SPIDER_DIR / "tables.json"))
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        off.evaluation.evaluate(str(work / "gold.txt"), str(work / "pred.txt"), str(spider.SPIDER_DIR / "database"),
                                "all", kmaps, False, False, False)
    text = buf.getvalue()
    text = "\n".join(line for line in text.splitlines() if not line.startswith("Evaluating ")) + "\n"
    (out_dir / "official_cli.txt").write_text(text)
    parsed = parse_scores(text)
    mine = {h: sum(r["stages"][args.stage]["official"] for r in records if r["hardness"] == h) for h in LEVELS[:4]}
    mine["all"] = sum(mine.values())
    cli = {h: round(parsed["execution"][h] * parsed["count"][h]) for h in LEVELS}
    with_value = sum("value" in r["stages"][args.stage]["sql"].lower() for r in records)
    result = {"stage": args.stage, "official_cli": parsed, "cli_exec_correct": cli,
              "run_spider_official_correct": mine, "difference": {h: cli[h] - mine[h] for h in LEVELS},
              "predictions_replaced_timeout_or_empty": replaced,
              "predictions_containing_word_value": with_value}
    (out_dir / "official_cli.json").write_text(json.dumps(result, indent=2) + "\n")
    print(text)
    print(json.dumps({k: v for k, v in result.items() if k != "official_cli"}, indent=1))


if __name__ == "__main__":
    main()
