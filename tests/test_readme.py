"""The numbers quoted in the README agree with the committed results: the paired comparisons with
results/comparisons.json, the intervals with the summaries."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def readme() -> str:
    return " ".join((ROOT / "README.md").read_text().split())  # wrapped lines joined


def comparison(name: str, split: str = "all") -> dict:
    return json.loads((ROOT / "results" / "comparisons.json").read_text())[name]["by_split"][split]


def summary(run: str) -> dict:
    return json.loads((ROOT / "results" / run / "summary.json").read_text())


def test_summary_gives_the_range_over_the_three_qwen_v2_runs():
    runs = [comparison(f"Qwen2.5-Coder 7B: v2 run {k} -> v3") for k in (1, 2, 3)]
    (fixed,) = {len(r["fixed"]) for r in runs}
    broken = [len(r["broken"]) for r in runs]
    p = [r["mcnemar_p"] for r in runs]
    assert (
        f"Against each of its three v2 runs: {fixed} questions fixed, {min(broken)} to "
        f"{max(broken)} broken, exact McNemar p = {min(p):.3f} to {max(p):.2f}, so below 0.05 "
        "against the first run only"
    ) in readme()
    assert min(p) == runs[0]["mcnemar_p"] < 0.05 <= min(r["mcnemar_p"] for r in runs[1:])
    assert f"Qwen v3 gives p = {max(p):.2f}" in readme()  # Limitations


def test_v3_gain_is_split_into_the_questions_it_was_designed_from_and_batch_2():
    """For v3 the splits are dev, batch 1 (both used to design the views) and holdout (batch 2)."""
    names = [f"Qwen2.5-Coder 7B: v2 run {k} -> v3" for k in (1, 2, 3)]
    seen = {q for n in names for s in ("dev", "batch 1") for q in comparison(n, s)["fixed"]}
    (fixed_all,) = {len(comparison(n)["fixed"]) for n in names}
    assert f"But {len(seen)} of the {fixed_all} are among the 60 questions" in readme()
    batch2 = [comparison(n, "holdout") for n in names]
    assert all(c["n"] == 40 for c in batch2)
    (fixed,) = {len(c["fixed"]) for c in batch2}
    broken = [len(c["broken"]) for c in batch2]
    p = [c["mcnemar_p"] for c in batch2]
    assert (
        f"v3 fixed {fixed} and broke {broken[0]}, {broken[1]} and {broken[2]} (p = {min(p):.2f} "
        f"to {max(p):.1f})"
    ) in readme()
    assert f"(p = {p[0]:.2f}, {p[1]:.1f} and {p[2]:.1f})" in readme()
    assert f"v3 fixed {fixed} ({', '.join(batch2[0]['fixed'])})" in readme()
    a = sorted(c["a_final_ex"] for c in batch2)
    assert f"{batch2[0]['b_final_ex']}% against {a[0]}% to {a[-1]}%" in readme()
    llama = comparison("Llama 3.2 3B: v2 -> v3", "holdout")
    assert llama["n"] == 40
    assert (
        f"on batch 2 its v3 run fixed {len(llama['fixed'])} and broke {len(llama['broken'])} "
        f"(p = {llama['mcnemar_p']:.2f})"
    ) in readme()


def test_headline_gives_v3_lenient_strict_and_on_batch_2():
    qwen, llama = summary("qwen2.5-coder-7b/v3"), summary("v3")
    assert (
        f"answers {qwen['final_ex']}% of 100 business questions correctly** on a demo wholesaler "
        f"database (prompt v3, CPU only), or {qwen['strict_ex']}% under the strict matcher, which "
        "allows no extra columns. On the 40 questions held out from the v3 design it answers "
        f"{qwen['by_split']['holdout']['final_ex']}%. Llama 3.2 3B answers {llama['final_ex']}%, "
        f"{llama['strict_ex']}% strict and {llama['by_split']['holdout']['final_ex']}% on the "
        "held-out 40."
    ) in readme()


def _pct(x: float) -> str:
    return f"{x:.1f}%"


def _spread(v: dict) -> str:
    """A Qwen v2 cell: the mean of the three runs and their range."""
    if v["min"] == v["max"]:
        return f"{_pct(v['mean'])} (every run)"
    return f"{_pct(v['mean'])} ({v['min']:.1f}–{v['max']:.1f})"


def test_results_table_matches_the_committed_files():
    """Every cell of the results table, lenient and strict, from the committed result files."""
    v1_v2 = json.loads((ROOT / "results" / "comparisons.json").read_text())
    v1_v2 = v1_v2["Llama 3.2 3B: v1 -> v2"]["by_split"]
    spread = json.loads((ROOT / "results" / "qwen2.5-coder-7b" / "variance_v2.json").read_text())
    v3 = {"llama": summary("v3"), "qwen": summary("qwen2.5-coder-7b/v3")}
    for s in v3.values():
        assert s["held_out_batches"] == [2]  # by_split: dev, batch 1, holdout (= batch 2)

    def row(label, llama_split, metric, v3_value, qwen_split):
        side = "final_ex" if metric == "final_ex" else "strict_ex"
        cells = [
            _pct(v1_v2[llama_split][f"a_{side}"]),
            _pct(v1_v2[llama_split][f"b_{side}"]),
            _pct(v3_value(v3["llama"])),
            _spread(spread[metric][qwen_split]),
            _pct(v3_value(v3["qwen"])),
        ]
        return f"| {label} | " + " | ".join(cells) + " |"

    expected = [
        row("All 100 questions", "all", "final_ex", lambda s: s["final_ex"], "all"),
        row("All 100, strict", "all", "strict_ex", lambda s: s["strict_ex"], "all"),
        row("Dev (45)", "dev", "final_ex", lambda s: s["by_split"]["dev"]["final_ex"], "dev"),
        row(
            "Batch 1 (15): held out for v1 and v2, not for v3",
            "holdout batch 1",
            "final_ex",
            lambda s: s["by_split"]["batch 1"]["final_ex"],
            "holdout batch 1",
        ),
        row(
            "Batch 2 (40): held out for every prompt",
            "holdout batch 2",
            "final_ex",
            lambda s: s["by_split"]["holdout"]["final_ex"],
            "holdout batch 2",
        ),
        row(
            "Batch 2, strict",
            "holdout batch 2",
            "strict_ex",
            lambda s: s["by_split"]["holdout"]["strict_ex"],
            "holdout batch 2",
        ),
    ]
    lines = (ROOT / "README.md").read_text().splitlines()
    start = lines.index(expected[0])
    assert lines[start : start + len(expected)] == expected


def test_limitations_quote_the_v3_interval_on_batch_2():
    v3 = summary("v3")
    assert v3["held_out_batches"] == [2] and v3["by_split"]["holdout"]["n"] == 40
    low, high = v3["by_split"]["holdout"]["final_ex_wilson95"]
    assert f"{low}–{high}% for Llama v3 on the 40 batch-2 questions" in readme()
    low, high = summary("v2")["by_split"]["dev"]["final_ex_wilson95"]
    assert f"{low}–{high}% for Llama v2 on the 45 dev questions" in readme()


def test_llama_and_model_comparisons_match_the_results():
    llama = comparison("Llama 3.2 3B: v2 -> v3")
    assert (
        f"({len(llama['fixed'])} fixed, {len(llama['broken'])} broken, "
        f"p = {llama['mcnemar_p']:.2f})"
    ) in readme()
    qwen = comparison("v2: Llama 3.2 3B -> Qwen2.5-Coder 7B run 1")
    assert qwen["mcnemar_p"] < 0.001
    assert (
        f"fixed {len(qwen['fixed'])} questions and broke {len(qwen['broken'])} "
        "(exact McNemar p < 0.001)"
    ) in readme()


def test_rounding_check_sentences_match_its_summary():
    rc = json.loads((ROOT / "results" / "rounding_check" / "summary.json").read_text())
    bench = [v for k, v in rc.items() if k.startswith("benchmark_")]
    spider = [v for k, v in rc.items() if k.startswith("spider_")]
    answers = sum(v["questions"] for v in bench)
    assert {v["questions"] for v in spider} == {200}
    assert sum(v["verdicts_changed"] for v in rc.values()) == 0
    assert (
        f"every committed run (the {len(bench)} benchmark runs, {answers} answers, and the "
        f"{len(spider)} Spider runs of 200 questions) at 6 decimals: no lenient or strict verdict "
        "changes."
    ) in readme()
    matching = " ".join((ROOT / "docs" / "MATCHING.md").read_text().split())
    assert not any(c["gold_rows_differ"] for v in bench for c in v["details"])
    changed = sum(v["questions_with_any_difference"] for v in bench)
    assert f"the rows of {changed} of the {answers} answers of its {len(bench)} runs" in matching
    (per_model,) = {v["questions_with_any_difference"] for v in spider}
    assert f"the rows of {per_model} Spider questions per model" in matching
    spider_md = " ".join((ROOT / "docs" / "SPIDER.md").read_text().split())
    assert f"On the Spider subset {per_model} questions per model return a different" in spider_md
    assert (
        f"On the {len(bench)} committed benchmark runs ({answers} answers) no gold result "
        f"differs, {changed} of the model's answers do, and no verdict changes either."
    ) in spider_md
