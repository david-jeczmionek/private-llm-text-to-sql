"""eval.rounding_check covers every committed run, and --benchmark-only keeps the Spider entries."""

import json
import sys

from eval import rounding_check
from t2sql import db
from t2sql.jsonl import read_jsonl

RESULTS = rounding_check.RESULTS


def test_summary_covers_every_committed_records_file():
    summary = json.loads((RESULTS / "rounding_check" / "summary.json").read_text())
    expected = {}
    for path in RESULTS.rglob("records.jsonl"):
        run = path.parent.relative_to(RESULTS)
        key = f"spider_{run.name}" if run.parts[0] == "spider" else f"benchmark_{run.as_posix()}"
        expected[key] = len(read_jsonl(path))
    assert len(expected) == 11  # 9 benchmark runs, 2 Spider runs
    assert {k: v["questions"] for k, v in summary.items()} == expected
    assert [
        f"benchmark_{r.relative_to(RESULTS).as_posix()}" for r in rounding_check.benchmark_runs()
    ] == [k for k in summary if k.startswith("benchmark_")]


def test_a_strict_verdict_change_counts():
    gold = {"columns": ["a"], "rows": [[1.0]], "truncated": False}
    extra = {"columns": ["a", "b"], "rows": [[1.0, 2.0]], "truncated": False}
    a = rounding_check.verdicts("gold", {"final": "extra"}, {"gold": gold, "extra": extra}.get)
    assert a["final"]["match"] and not a["final"]["strict"]
    b = {**a, "final": {**a["final"], "strict": True}}
    assert rounding_check.compare(a, b)["verdict_changed"] == ["final"]
    assert rounding_check.compare(a, a)["verdict_changed"] == []


def test_benchmark_only_recomputes_the_benchmark_and_keeps_spider(tmp_path, monkeypatch):
    spider = {"questions": 7, "questions_with_any_difference": 0, "verdicts_changed": 0}
    (tmp_path / "summary.json").write_text(
        json.dumps({"benchmark_v1": {"questions": 0}, "spider_llama-3.2-3b": spider})
    )
    monkeypatch.setattr(rounding_check, "OUT", tmp_path)
    monkeypatch.setattr(rounding_check, "benchmark_runs", lambda: [RESULTS / "v1"])
    monkeypatch.setattr(sys, "argv", ["rounding_check", "--benchmark-only"])
    rounding_check.main()
    out = json.loads((tmp_path / "summary.json").read_text())
    assert list(out) == ["benchmark_v1", "spider_llama-3.2-3b"]
    assert out["benchmark_v1"]["questions"] == 60 and out["spider_llama-3.2-3b"] == spider
    assert db.FLOAT_DECIMALS == 2
