"""Why did each Spider query fail? Rule-based first pass, then a manual check of a sample.

    python -m eval.spider_taxonomy        # results/spider/taxonomy.csv + taxonomy_summary.json

A failure is a question whose final query (after retries and repair) fails the official Spider
execution match. The rules compare the parsed predicted query with the parsed gold query
(sqlglot, SQLite dialect) and take the first difference in this order, roughly from the most to
the least fundamental:

  syntax/execution error   no attempt produced a query that ran
  schema linking           uses a table instead of a gold table, or selects/filters a column
                           the gold query does not use at all
  nesting/set ops          INTERSECT/UNION/EXCEPT on one side only, or the gold query needs a
                           subquery and the prediction has none
  join path                missing or extra join, or different join keys, on the right tables
  aggregation/grouping     different aggregate functions, GROUP BY or HAVING
  filter/value             different WHERE columns, operators or literal values
  ordering/limit           different ORDER BY or LIMIT
  output shape             right rows with extra columns, or same query logic with missing
                           columns or rounded values
  other                    no structural difference found (read by hand)

"gold ambiguity" (the question allows the predicted reading, or the gold query is wrong) cannot
be detected by rules; it comes only from the manual check in eval/spider_taxonomy_manual.csv.
That file has two kinds of rows (column "source"):

  sample     a seeded random draw of MANUAL_PER_MODEL failures per model; only these measure
             how often the rules agree with a human reading
  targeted   the other model's failure on a question whose gold query a hand check found to be
             wrong, and failures with the rule label "other": each is read against that model's
             own prediction, so a gold problem is not counted for one model and missed for the other

gold_empty marks failures whose gold query returns no rows (mostly flight_2, where stored codes
and names carry stray spaces). It is a flag, not a label: several of those predictions are wrong
on their own.
"""

import csv
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

import sqlglot
from sqlglot import exp

from t2sql.jsonl import read_jsonl

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results" / "spider"
MANUAL = ROOT / "eval" / "spider_taxonomy_manual.csv"
LABELS = (
    "schema linking",
    "join path",
    "aggregation/grouping",
    "filter/value",
    "ordering/limit",
    "nesting/set ops",
    "syntax/execution error",
    "output shape",
    "gold ambiguity",
    "other",
)


def _cols(node) -> set[str]:
    return (
        {c.name.lower() for c in node.find_all(exp.Column) if c.name} if node is not None else set()
    )


def _literal(node: exp.Literal) -> str:
    if node.is_string:
        return node.this.strip().lower()
    try:
        return repr(float(node.this))
    except ValueError:
        return node.this


def features(sql: str) -> dict:
    tree = sqlglot.parse_one(sql, read="sqlite")
    ctes = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    top = tree if isinstance(tree, exp.Select) else next(tree.find_all(exp.Select))
    setops = {type(n).__name__.lower() for n in tree.find_all(exp.Union, exp.Intersect, exp.Except)}
    n_selects = len(list(tree.find_all(exp.Select)))
    branches = len(list(tree.find_all(exp.Union, exp.Intersect, exp.Except))) + 1
    wheres = list(tree.find_all(exp.Where))
    groups = list(tree.find_all(exp.Group))
    havings = list(tree.find_all(exp.Having))
    order, limit = top.args.get("order"), top.args.get("limit")
    joins = list(tree.find_all(exp.Join))
    return {
        "tables": {t.name.lower() for t in tree.find_all(exp.Table)} - ctes,
        "columns": _cols(tree),
        "select_cols": set().union(*(_cols(p) for p in top.expressions))
        if top.expressions
        else set(),
        "n_proj": len(top.expressions),
        "aggs": sorted(type(a).__name__ for p in top.expressions for a in p.find_all(exp.AggFunc)),
        "rounded": any(
            isinstance(f, exp.Round) for p in top.expressions for f in p.find_all(exp.Round)
        ),
        "group": set().union(*(_cols(g) for g in groups)) if groups else set(),
        "having": bool(havings),
        "having_aggs": sorted(type(a).__name__ for h in havings for a in h.find_all(exp.AggFunc)),
        "where_cols": set().union(*(_cols(w) for w in wheres)) if wheres else set(),
        "where_ops": sorted(
            {
                type(n).__name__
                for w in wheres
                for n in w.find_all(
                    exp.EQ,
                    exp.NEQ,
                    exp.GT,
                    exp.GTE,
                    exp.LT,
                    exp.LTE,
                    exp.Like,
                    exp.In,
                    exp.Between,
                    exp.Is,
                    exp.Not,
                )
            }
        ),
        "literals": {_literal(lit) for w in wheres + havings for lit in w.find_all(exp.Literal)},
        "order": [
            (
                sorted(_cols(o)),
                bool(o.args.get("desc")),
                sorted(type(a).__name__ for a in o.find_all(exp.AggFunc)),
            )
            for o in order.expressions
        ]
        if order
        else [],
        "limit": limit.expression.sql()
        if limit is not None and limit.expression is not None
        else None,
        "setops": setops,
        "nested": n_selects - branches,
        "n_joins": len(joins),
        "join_keys": sorted(
            sorted(_cols(j.args.get("on"))) for j in joins if j.args.get("on") is not None
        ),
    }


def classify(
    gold_sql: str,
    pred_sql: str,
    executable: bool,
    repo_ok: bool = False,
    repo_strict_ok: bool = False,
) -> tuple[str, str]:
    """(label, reason) for one failed prediction. repo_ok / repo_strict_ok: whether the repository's
    matcher accepts it (with or without extra columns), which pins down output-shape failures."""
    if not executable:
        return "syntax/execution error", "no attempt ran"
    try:
        g, p = features(gold_sql), features(pred_sql)
    except (sqlglot.errors.ParseError, StopIteration, AttributeError) as e:
        return "other", f"could not parse: {type(e).__name__}"
    if repo_ok and not repo_strict_ok:
        return "output shape", "right rows, extra columns"
    if repo_strict_ok:
        if "order by" in gold_sql.lower():
            return "ordering/limit", "same rows as gold, different row order"
        return "output shape", "same rows as gold within tolerance/case: value format"
    wrong_t, missing_t = p["tables"] - g["tables"], g["tables"] - p["tables"]
    if wrong_t and missing_t:
        return "schema linking", f"uses {sorted(wrong_t)} instead of {sorted(missing_t)}"
    # A subquery where the gold query joins is just another formulation; only a missing one counts.
    if p["setops"] != g["setops"] or (g["nested"] > 0 and p["nested"] == 0):
        return (
            "nesting/set ops",
            f"set ops {sorted(g['setops'])} -> {sorted(p['setops'])}, subqueries {g['nested']} -> {p['nested']}",
        )
    if wrong_t or missing_t or p["n_joins"] != g["n_joins"]:
        return "join path", f"tables {sorted(g['tables'])} -> {sorted(p['tables'])}"
    if p["join_keys"] != g["join_keys"]:
        return "join path", f"join keys {g['join_keys']} -> {p['join_keys']}"
    for clause in ("where_cols", "group"):
        foreign = p[clause] - g["columns"]
        if foreign and g[clause] - p[clause]:
            return (
                "schema linking",
                f"{clause}: {sorted(foreign)} instead of {sorted(g[clause] - p[clause])}",
            )
    if g["select_cols"] - p["select_cols"] and p["select_cols"] - g["columns"]:
        return (
            "schema linking",
            f"selects {sorted(p['select_cols'] - g['columns'])} instead of {sorted(g['select_cols'] - p['select_cols'])}",
        )
    if (
        p["aggs"] != g["aggs"]
        or p["group"] != g["group"]
        or p["having"] != g["having"]
        or p["having_aggs"] != g["having_aggs"]
    ):
        return (
            "aggregation/grouping",
            f"aggs {g['aggs']} -> {p['aggs']}, group {sorted(g['group'])} -> {sorted(p['group'])}",
        )
    if (
        p["where_cols"] != g["where_cols"]
        or p["where_ops"] != g["where_ops"]
        or p["literals"] != g["literals"]
    ):
        diff = sorted(p["literals"] ^ g["literals"])
        return (
            "filter/value",
            f"where {sorted(g['where_cols'])} {g['where_ops']} -> {sorted(p['where_cols'])} {p['where_ops']}; values differ: {diff}",
        )
    if p["order"] != g["order"] or p["limit"] != g["limit"]:
        return (
            "ordering/limit",
            f"order {g['order']} limit {g['limit']} -> {p['order']} limit {p['limit']}",
        )
    if p["n_proj"] != g["n_proj"] or p["rounded"] != g["rounded"]:
        return "output shape", f"{g['n_proj']} -> {p['n_proj']} output columns" + (
            ", ROUND added" if p["rounded"] else ""
        )
    return "other", "no structural difference found"


def failures(tag: str) -> list[dict]:
    out = []
    for r in read_jsonl(RESULTS / tag / "records.jsonl"):
        st = r["stages"]["repair"]
        if not st["official"]:
            label, reason = classify(
                r["gold_sql"], st["sql"], st["executable"], st["repo"], st["strict"]
            )
            out.append(
                {
                    "tag": tag,
                    "dev_index": r["dev_index"],
                    "db_id": r["db_id"],
                    "hardness": r["hardness"],
                    "gold_empty": r["gold_n_rows"] == 0,
                    "rule_label": label,
                    "rule_reason": reason,
                    "question": r["question"],
                    "gold_sql": r["gold_sql"],
                    "pred_sql": " ".join(st["sql"].split()),
                }
            )
    return out


MANUAL_SEED = 7
MANUAL_PER_MODEL = 20


def manual_sample(rows: list[dict]) -> list[dict]:
    """The failures that are read by hand: a seeded random draw, so the choice is not mine."""
    rng = random.Random(MANUAL_SEED)
    rows = sorted(rows, key=lambda r: r["dev_index"])
    return sorted(rng.sample(rows, min(MANUAL_PER_MODEL, len(rows))), key=lambda r: r["dev_index"])


def main() -> None:
    if len(sys.argv) == 3 and sys.argv[1] == "--show-sample":
        for r in manual_sample(failures(sys.argv[2])):
            print(
                f"#{r['dev_index']} [{r['hardness']}] {r['db_id']}: {r['question']}\n  gold: {r['gold_sql']}\n"
                f"  pred: {r['pred_sql']}\n  rule: {r['rule_label']} ({r['rule_reason']})\n"
            )
        return
    tags = sorted(p.name for p in RESULTS.iterdir() if (p / "records.jsonl").exists())
    rows = [f for t in tags for f in failures(t)]
    manual = {}
    if MANUAL.exists():
        with open(MANUAL) as f:
            for m in csv.DictReader(f):
                manual[(m["tag"], int(m["dev_index"]))] = m
    for r in rows:
        m = manual.get((r["tag"], r["dev_index"]))
        r["manual_label"] = m["manual_label"] if m else ""
        r["manual_source"] = m["source"] if m else ""
        r["manual_note"] = m["note"] if m else ""
        r["final_label"] = r["manual_label"] or r["rule_label"]
    with open(RESULTS / "taxonomy.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    sampled = {
        (r["tag"], r["dev_index"])
        for t in tags
        for r in manual_sample([x for x in rows if x["tag"] == t])
    }
    checked = [r for r in rows if r["manual_label"] and (r["tag"], r["dev_index"]) in sampled]
    targeted = [r for r in rows if r["manual_source"] == "targeted"]
    missing = sampled - {(r["tag"], r["dev_index"]) for r in checked}
    if missing:
        print(
            f"warning: {len(missing)} sampled failures have no manual label yet: {sorted(missing)[:5]}"
        )
    wrong_source = [
        (r["tag"], r["dev_index"])
        for r in rows
        if r["manual_label"]
        and (r["manual_source"] == "sample") != ((r["tag"], r["dev_index"]) in sampled)
    ]
    if wrong_source:
        print(f"warning: manual rows whose source does not match the seeded sample: {wrong_source}")
    summary = {
        "manual_seed": MANUAL_SEED,
        "manual_per_model": MANUAL_PER_MODEL,
        "manual_by_model": {
            t: dict(Counter(r["manual_label"] for r in checked if r["tag"] == t)) for t in tags
        },
        "targeted_by_model": {
            t: dict(Counter(r["manual_label"] for r in targeted if r["tag"] == t)) for t in tags
        },
        "failures": {t: sum(r["tag"] == t for r in rows) for t in tags},
        "failures_with_empty_gold": {
            t: sum(r["tag"] == t and r["gold_empty"] for r in rows) for t in tags
        },
        "hand_checked": {
            t: sum(r["tag"] == t and bool(r["manual_label"]) for r in rows) for t in tags
        },
        "rule_counts": {
            t: dict(Counter(r["rule_label"] for r in rows if r["tag"] == t)) for t in tags
        },
        "final_counts": {
            t: dict(Counter(r["final_label"] for r in rows if r["tag"] == t)) for t in tags
        },
        "manual_checked": len(checked),
        "rule_agrees_with_manual": sum(r["manual_label"] == r["rule_label"] for r in checked),
        "confusions": dict(
            Counter(
                f"{r['rule_label']} -> {r['manual_label']}"
                for r in checked
                if r["manual_label"] != r["rule_label"]
            )
        ),
    }
    by_label = defaultdict(dict)
    for t in tags:
        for label in LABELS:
            by_label[label][t] = summary["final_counts"][t].get(label, 0)
    summary["table"] = by_label
    (RESULTS / "taxonomy_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({k: v for k, v in summary.items() if k != "table"}, indent=1))
    print("label".ljust(24) + "".join(t.rjust(22) for t in tags))
    for label in LABELS:
        print(label.ljust(24) + "".join(str(by_label[label][t]).rjust(22) for t in tags))


if __name__ == "__main__":
    main()
