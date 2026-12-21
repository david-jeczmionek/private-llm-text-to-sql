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


def test_headline_gives_v3_on_all_questions_and_on_batch_2():
    qwen, llama = summary("qwen2.5-coder-7b/v3"), summary("v3")
    assert (
        f"answers {qwen['final_ex']}% of 100 business questions correctly** on a demo wholesaler "
        f"database (prompt v3, CPU only), and {qwen['by_split']['holdout']['final_ex']}% of the 40 "
        f"held out from the v3 design; Llama 3.2 3B answers {llama['final_ex']}% and "
        f"{llama['by_split']['holdout']['final_ex']}%."
    ) in readme()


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
