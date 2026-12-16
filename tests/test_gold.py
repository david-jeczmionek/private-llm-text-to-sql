"""Every gold query runs and returns rows, and the seeded database gives the gold answers recorded
with the committed results."""

from pathlib import Path

from t2sql import db, seed
from t2sql.jsonl import read_jsonl

ROOT = Path(__file__).resolve().parent.parent
QUESTIONS = read_jsonl(ROOT / "eval" / "questions.jsonl")


def test_gold_queries_run_and_return_rows():
    for q in QUESTIONS:
        r = db.run_query(db.validate(q["gold_sql"]))
        assert r["rows"] and not r["truncated"], q["id"]


def test_gold_answers_match_the_committed_runs():
    """A change to seed.py that moves a gold answer fails here, not only in `make rescore`."""
    gold_sql = {q["id"]: q["gold_sql"] for q in QUESTIONS}
    first_batch = sorted(q["id"] for q in QUESTIONS if q.get("batch", 1) == 1)
    for version in ("v1", "v2"):  # run before the second batch of held-out questions was written
        records = read_jsonl(ROOT / "results" / version / "records.jsonl")
        assert sorted(r["id"] for r in records) == first_batch, version
        for r in records:
            assert r["gold_sql"] == gold_sql[r["id"]], (version, r["id"])
            rows = db.run_query(db.validate(r["gold_sql"]))["rows"][:5]
            assert rows == r["gold_rows"], (version, r["id"])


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
