"""eval.variance on synthetic records (no model needed)."""

from eval.variance import variance


def rec(i, ok, sql="SELECT 1", split="dev", batch=1):
    return {"id": i, "final_ok": ok, "pred_sql": sql, "split": split, "batch": batch}


def test_variance_reports_spread_and_flips():
    runs = {
        "run1": [rec("q1", True), rec("q2", True), rec("h1", False, split="holdout")],
        "run2": [rec("q1", True), rec("q2", False, "SELECT 2"), rec("h1", False, split="holdout")],
    }
    out = variance(runs)
    assert out["final_ex"]["all"]["per_run"] == [66.7, 33.3]
    assert out["final_ex"]["dev"] == {
        "n": 2,
        "per_run": [100.0, 50.0],
        "mean": 75.0,
        "sd": 35.4,
        "min": 50.0,
        "max": 100.0,
    }
    assert out["final_ex"]["holdout batch 1"]["n"] == 1
    assert out["questions_with_different_verdicts"] == ["q2"]
    assert out["same_sql_in_every_run_pct"] == 66.7
    assert out["correct_in_every_run"] == 1 and out["correct_in_some_run"] == 2


def test_shuffle_changes_the_order_asked_not_the_order_written(tmp_path, monkeypatch):
    import json
    import sys
    from types import SimpleNamespace

    from eval import run_eval
    from t2sql.jsonl import read_jsonl

    asked = []

    def fake_one(llm, q, explain, attempts, version):
        asked.append(q["id"])
        return {"id": q["id"], "final_ok": True, "category": q["category"], "n_attempts": 1,
                "total_seconds": 0.0}  # fmt: skip

    monkeypatch.setattr(run_eval, "LLMClient", lambda: SimpleNamespace(wait_ready=lambda: None))
    monkeypatch.setattr(run_eval, "evaluate_one", fake_one)
    monkeypatch.setattr(run_eval, "summarise", lambda records, meta: meta)
    monkeypatch.setattr(run_eval, "markdown", lambda summary, records: "")
    questions = read_jsonl(run_eval.ROOT / "eval" / "questions.jsonl")
    for batch, seed in ((1, 3), (2, None)):
        asked.clear()
        argv = ["run_eval", "--batch", str(batch), "--out", str(tmp_path)]
        argv += ["--shuffle", str(seed)] if seed is not None else []
        monkeypatch.setattr(sys, "argv", argv)
        run_eval.main()
        in_file = [q["id"] for q in questions if q.get("batch", 1) == batch]
        assert len(in_file) == (60 if batch == 1 else 40)
        assert sorted(asked) == sorted(in_file) and (asked != in_file) is (seed is not None)
        assert [r["id"] for r in read_jsonl(tmp_path / "records.jsonl")] == in_file
        meta = json.loads((tmp_path / "summary.json").read_text())
        assert meta["order_seed"] == seed and meta["batch"] == batch
