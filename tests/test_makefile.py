"""`make spider-runs` with stand-ins for the model server, Docker and Python (no model needed)."""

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
