"""`make spider-runs` with stand-ins for the model server, Docker and Python (no model needed)."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

pytestmark = pytest.mark.skipif(shutil.which("make") is None, reason="needs make")


def spider_runs(tmp_path: Path, python_exit: int, serve_exit: int = 0):
    """Runs the target for two models; every stand-in logs its command line and exits as told."""
    log = tmp_path / "calls.log"
    stubs = {}
    for name, code in (("serve", serve_exit), ("docker", 0), ("python", python_exit)):
        path = tmp_path / name
        path.write_text(f'#!/bin/sh\necho "{name} $*" >> "{log}"\nexit {code}\n')
        path.chmod(0o755)
        stubs[name] = path
    result = subprocess.run(
        [
            "make",
            "--no-print-directory",
            "spider-runs",
            "SPIDER_MODELS=model-a model-b",
            f"PY={stubs['python']}",
            f"SERVE={stubs['serve']}",
            f"DOCKER={stubs['docker']}",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    calls = log.read_text().splitlines() if log.exists() else []
    return result.returncode, calls


def test_all_runs_succeed_then_report(tmp_path):
    code, calls = spider_runs(tmp_path, python_exit=0)
    assert code == 0
    assert sum(c.startswith("python -m eval.run_spider --tag model-") for c in calls) == 2
    assert calls.count("docker stop t2sql-llm") == 2
    assert calls[-2:] == ["python -m eval.spider_taxonomy", "python -m eval.spider_plot"]


def test_failed_run_stops_the_server_and_the_loop(tmp_path):
    code, calls = spider_runs(tmp_path, python_exit=1)
    assert code != 0
    assert any(c.startswith("python -m eval.run_spider --tag model-a") for c in calls)
    assert "docker stop t2sql-llm" in calls  # the server is stopped after the failure
    assert not any("model-b" in c for c in calls)  # the second model is not run
    assert not any("spider_taxonomy" in c or "spider_plot" in c for c in calls)


def test_failed_server_start_stops_before_any_run(tmp_path):
    code, calls = spider_runs(tmp_path, python_exit=0, serve_exit=1)
    assert code != 0
    assert calls == ["serve "]  # no run, no report, and no `docker stop` of another container


def run_target(tmp_path: Path, target: str, failing: str = "", *variables: str):
    """Runs a model target with stand-ins; the Python stand-in fails when its command line
    contains `failing`."""
    log = tmp_path / "calls.log"
    stubs = {}
    for name in ("serve", "docker", "python"):
        path = tmp_path / name
        fail = (
            f'case "$*" in *"{failing}"*) exit 1 ;; esac\n' if failing and name == "python" else ""
        )
        path.write_text(f'#!/bin/sh\necho "{name} $*" >> "{log}"\n{fail}exit 0\n')
        path.chmod(0o755)
        stubs[name] = path
    result = subprocess.run(
        ["make", "--no-print-directory", "-o", "data", target, *variables]
        + [f"PY={stubs['python']}", f"SERVE={stubs['serve']}", f"DOCKER={stubs['docker']}"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    return result.returncode, log.read_text().splitlines() if log.exists() else []


def test_benchmark_reruns_only_the_60_questions_of_results_v1_and_v2(tmp_path):
    code, calls = run_target(tmp_path, "benchmark")
    assert code == 0
    runs = [c for c in calls if c.startswith("python -m eval.run_eval")]
    assert [r.split()[4] for r in runs] == ["v1", "v2"]
    assert all("--batch 1 " in r and "--out" not in r for r in runs)
    assert calls[-2:] == ["docker stop t2sql-llm", "python -m eval.plot"]


def test_heldout_runs_three_prompts_then_stops_the_server(tmp_path):
    code, calls = run_target(tmp_path, "heldout")
    assert code == 0
    runs = [c for c in calls if c.startswith("python -m eval.run_eval")]
    assert [r.split()[4] for r in runs] == ["v1", "v2", "v3"]
    assert "--batch 2 --out results/v1_batch2" in runs[0] and "--batch" not in runs[2]
    assert calls[-1] == "docker stop t2sql-llm"


def test_variance_shuffles_each_run_and_stops_at_the_first_failure(tmp_path):
    code, calls = run_target(tmp_path, "variance", "", "VARIANCE_RUNS=1 2")
    assert code == 0
    assert calls[0] == "serve "
    runs = [c for c in calls if "eval.run_eval" in c]
    assert "--shuffle 1" in runs[0] and "--shuffle 2" in runs[1] and "--prompt v3" in runs[2]
    assert calls[-1].startswith("python -m eval.variance results/qwen2.5-coder-7b/v2_run1 ")
    (tmp_path / "fail").mkdir()
    code, calls = run_target(tmp_path / "fail", "variance", "--shuffle 1", "VARIANCE_RUNS=1 2")
    assert code != 0
    assert not any("--shuffle 2" in c or "--prompt v3" in c or "eval.variance" in c for c in calls)
    assert calls[-1] == "docker stop t2sql-llm"


def test_rescore_benchmark_covers_every_committed_run():
    """Each results/ directory with a records.jsonl (bar Spider and the rounding check) is rescored."""
    out = subprocess.run(
        ["make", "-n", "rescore-benchmark", "PY=python"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    results = ROOT / "results"
    runs = [p.parent.relative_to(results) for p in results.rglob("records.jsonl")]
    runs = [r for r in runs if r.parts[0] not in ("spider", "rounding_check")]
    assert len(runs) >= 5
    for run in runs:
        default_dir = len(run.parts) == 1 and f"--prompt {run.name} --rescore\n" in out
        looped = re.sub(r"run\d$", "run$s", run.as_posix())  # the loop over the repeated runs
        assert default_dir or f"--rescore --out results/{looped}" in out, run


def test_ci_reruns_the_rescoring_offline_and_fails_on_a_changed_file():
    steps = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    assert "make rescore-benchmark rounding-check-benchmark PY=python" in steps
    assert "git diff --exit-code -- . ':(exclude)docs/images'" in steps
    out = subprocess.run(
        ["make", "-n", "rescore-benchmark", "rounding-check-benchmark", "PY=python"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert "eval.run_spider" not in out and "download" not in out  # no Spider data, no network
    assert "python -m eval.rounding_check --benchmark-only" in out
