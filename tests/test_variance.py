"""eval.variance, eval.compare, eval.plot_runs and the query counter on synthetic records (no model
needed)."""

from eval.variance import variance


def rec(i, ok, sql="SELECT 1", split="dev", batch=1, strict=None):
    strict = ok if strict is None else strict
    return {"id": i, "final_ok": ok, "strict_ok": strict, "pred_sql": sql, "split": split,
            "batch": batch}  # fmt: skip


def test_variance_reports_spread_and_flips():
    runs = {
        "run1": [rec("q1", True, strict=False), rec("q2", True), rec("h1", False, split="holdout")],
        "run2": [rec("q1", True), rec("q2", False, "SELECT 2"), rec("h1", False, split="holdout")],
    }
    out = variance(runs)
    assert out["final_ex"]["all"]["per_run"] == [66.7, 33.3]
    assert out["strict_ex"]["all"]["per_run"] == [33.3, 33.3]
    assert out["strict_ex"]["dev"]["mean"] == 50.0 and out["strict_ex"]["dev"]["sd"] == 0.0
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


def test_mcnemar_exact_matches_hand_computed_values():
    from eval.compare import mcnemar_exact

    assert mcnemar_exact(3, 0) == 0.25  # 2 * (1/2)^3
    assert mcnemar_exact(0, 0) == 1.0 and mcnemar_exact(2, 2) == 1.0
    assert mcnemar_exact(7, 1) == round(2 * (1 + 8) / 2**8, 4)


def test_compare_counts_fixed_and_broken_per_split():
    from eval.compare import compare

    a = [rec("q1", False), rec("q2", True), rec("h1", False, split="holdout", batch=2)]
    b = [rec("q1", True, "SELECT * FROM order_overview", strict=False), rec("q2", False)]
    b.append(rec("h1", True, split="holdout", batch=2))
    b.append(rec("h9", True, split="holdout"))  # only in b: not compared
    out = compare(a, b, "v2")
    assert list(out) == ["all", "dev", "holdout", "holdout batch 2"]
    assert out["all"]["n"] == 3 and out["all"]["fixed"] == ["h1", "q1"]
    assert out["dev"]["broken"] == ["q2"] and out["dev"]["mcnemar_p"] == 1.0
    assert out["dev"]["fixed_queries_using_v3_views"] == {"order_overview": 1, "ticket_overview": 0}
    assert (out["dev"]["a_strict_ex"], out["dev"]["b_strict_ex"]) == (50.0, 0.0)
    assert out["holdout batch 2"] == {
        "n": 1, "a_correct": 0, "b_correct": 1, "fixed": ["h1"], "broken": [],
        "a_final_ex": 0.0, "b_final_ex": 100.0, "a_strict_ex": 0.0, "b_strict_ex": 100.0,
        "mcnemar_p": 1.0,
        "fixed_queries_using_v3_views": {"order_overview": 0, "ticket_overview": 0},
    }  # fmt: skip


def test_batch_1_is_held_out_for_v1_and_v2_but_not_for_v3():
    from eval.compare import compare
    from eval.run_eval import split_of

    first, second = rec("h1", True, split="holdout"), rec("h2", True, split="holdout", batch=2)
    assert [split_of(r, "v2") for r in (first, second)] == ["holdout", "holdout"]
    assert [split_of(r, "v3") for r in (first, second)] == ["batch 1", "holdout"]
    assert split_of(rec("q1", True), "v3") == "dev"
    a = [
        rec("q1", False),
        rec("h1", False, split="holdout"),
        rec("h2", True, split="holdout", batch=2),
    ]
    out = compare(a, [rec("q1", True), first, second], "v3")
    assert list(out) == ["all", "dev", "batch 1", "holdout"]
    assert out["batch 1"]["fixed"] == ["h1"] and out["holdout"]["n"] == 1


def test_v3_summary_and_report_hold_out_batch_2_only():
    from eval.run_eval import markdown, summarise

    def full(r):
        return {**r, "category": "aggregate", "question": "?", "first_attempt_ok": r["final_ok"],
                "strict_ok": r["final_ok"], "executable": True, "pred_rows": [], "gold_rows": [],
                "sql_seconds": 1.0, "total_seconds": 1.0, "attempts": [{"error": None}]}  # fmt: skip

    records = [full(rec("q1", True)), full(rec("h1", False, split="holdout"))]
    records.append(full(rec("h2", True, split="holdout", batch=2)))
    meta = {"model": "m", "prompt": "v3", "hardware": "h", "date": "d"}
    v3 = summarise(records, meta)
    assert list(v3["by_split"]) == ["dev", "batch 1", "holdout"] and v3["held_out_batches"] == [2]
    assert v3["by_split"]["holdout"]["n"] == 1 and "holdout_by_batch" not in v3
    assert "**h1 (batch 1, aggregate)**" in markdown(v3, records)
    v2 = summarise(records, {**meta, "prompt": "v2"})
    assert list(v2["by_split"]) == ["dev", "holdout"] and v2["by_split"]["holdout"]["n"] == 2
    assert list(v2["holdout_by_batch"]) == ["batch 1", "batch 2"]


def test_queries_using_counts_whole_names_in_the_final_query():
    from eval.run_eval import queries_using

    records = [
        {"pred_sql": "SELECT * FROM order_overview JOIN orders USING (order_id)"},
        {"pred_sql": "select count(*) from ORDERS"},
        {"pred_sql": None},
    ]
    used = queries_using(records)
    assert used["orders"] == 2 and used["order_overview"] == 1  # order_items is not orders
    assert used["order_items"] == 0 and used["sales_lines"] == 0


def test_plot_runs_counts_splits_and_summarises_repeated_runs():
    from eval import stats
    from eval.plot_runs import bar_value, held_out, split_counts

    records = [
        rec("q1", True),
        rec("q2", False),
        rec("h1", True, split="holdout"),
        rec("h2", True, split="holdout", batch=2),
    ]
    counts = split_counts(records)
    assert counts == {"dev": (1, 2), "batch 1": (1, 1), "batch 2": (1, 1)}
    assert held_out("batch 1", "v2") and not held_out("batch 1", "v3")
    assert held_out("batch 2", "v3") and not held_out("dev", "v2")
    value, low, high = bar_value([counts], "dev")
    assert value == 50 and (low, high) == stats.wilson(1, 2)
    other = {**counts, "dev": (2, 2)}
    assert bar_value([counts, other, counts], "dev") == (200 / 3, 50, 100)
