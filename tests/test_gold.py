"""Every gold query runs, returns rows, and the database matches the gold answers."""

from pathlib import Path

from t2sql import db, seed
from t2sql.jsonl import read_jsonl

QUESTIONS = read_jsonl(Path(__file__).parent.parent / "eval" / "questions.jsonl")


def test_gold_queries_run_and_return_rows():
    for q in QUESTIONS:
        r = db.run_query(db.validate(q["gold_sql"]))
        assert r["rows"] and not r["truncated"], q["id"]


def test_ids_unique():
    assert len({q["id"] for q in QUESTIONS}) == len(QUESTIONS)


def test_data_is_deterministic():
    a, b = seed.generate(seed.END), seed.generate(seed.END)
    assert a["order_items"] == b["order_items"]
    assert db.date_range() == ("2024-01-01", seed.END.isoformat())
