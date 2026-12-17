"""The paired comparisons quoted in the README agree with results/comparisons.json."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def readme() -> str:
    return " ".join((ROOT / "README.md").read_text().split())  # wrapped lines joined


def comparison(name: str) -> dict:
    return json.loads((ROOT / "results" / "comparisons.json").read_text())[name]["by_split"]["all"]


def test_summary_gives_the_range_over_the_three_qwen_v2_runs():
    runs = [comparison(f"Qwen2.5-Coder 7B: v2 run {k} -> v3") for k in (1, 2, 3)]
    (fixed,) = {len(r["fixed"]) for r in runs}
    broken = [len(r["broken"]) for r in runs]
    p = [r["mcnemar_p"] for r in runs]
    assert (
        f"against each of its three v2 runs: {fixed} questions fixed, {min(broken)} to "
        f"{max(broken)} broken, exact McNemar p = {min(p):.3f} to {max(p):.2f}, so below 0.05 "
        "against the first run only"
    ) in readme()
    assert min(p) == runs[0]["mcnemar_p"] < 0.05 <= min(r["mcnemar_p"] for r in runs[1:])
    assert f"Qwen v3 gives p = {max(p):.2f}" in readme()  # Limitations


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
