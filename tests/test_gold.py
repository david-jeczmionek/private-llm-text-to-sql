"""Every gold query runs and returns rows, and the seeded database gives the gold answers recorded
with the committed results."""

import json
from pathlib import Path

from t2sql import db, seed
from t2sql.jsonl import read_jsonl

ROOT = Path(__file__).resolve().parent.parent
QUESTIONS = read_jsonl(ROOT / "eval" / "questions.jsonl")


def test_gold_queries_run_and_return_rows():
    for q in QUESTIONS:
        r = db.run_query(db.validate(q["gold_sql"]))
        assert r["rows"] and not r["truncated"], q["id"]


# Every committed benchmark run: results/<prompt>/ and the runs written with --out.
RUNS = sorted(
    p.parent
    for p in (ROOT / "results").rglob("records.jsonl")
    if "spider" not in p.parts and "rounding_check" not in p.parts
)


def test_gold_answers_match_the_committed_runs():
    """A change to seed.py that moves a gold answer fails here, not only in `make rescore`. Each
    run covers the questions of the batch it was run on (summary.json), and v1 and v2 in
    results/<prompt>/ were run before the second batch of held-out questions was written."""
    gold_sql = {q["id"]: q["gold_sql"] for q in QUESTIONS}
    assert {ROOT / "results" / "v1", ROOT / "results" / "v2"} <= set(RUNS)
    for run in RUNS:
        batch = json.loads((run / "summary.json").read_text()).get("batch", 1)
        if run.name in ("v1", "v2"):
            assert batch == 1
        expected = sorted(
            q["id"] for q in QUESTIONS if batch == "all" or q.get("batch", 1) == batch
        )
        records = read_jsonl(run / "records.jsonl")
        assert sorted(r["id"] for r in records) == expected, run.name
        for r in records:
            assert r["gold_sql"] == gold_sql[r["id"]], (run.name, r["id"])
            rows = db.run_query(db.validate(r["gold_sql"]))["rows"][:5]
            assert rows == r["gold_rows"], (run.name, r["id"])


def test_ids_unique():
    assert len({q["id"] for q in QUESTIONS}) == len(QUESTIONS)


def test_data_is_deterministic():
    a, b = seed.generate(seed.END), seed.generate(seed.END)
    assert a["order_items"] == b["order_items"]
    assert db.date_range() == ("2024-01-01", seed.END.isoformat())


def test_held_out_questions_cover_the_categories_and_are_new():
    holdout = [q for q in QUESTIONS if q["split"] == "holdout"]
    second = [q for q in holdout if q.get("batch") == 2]
    assert len(holdout) >= 50 and len(second) == 40
    assert {q["category"] for q in second} == {q["category"] for q in holdout}
    texts = [q["question"].strip().lower() for q in QUESTIONS]
    assert len(set(texts)) == len(texts)
