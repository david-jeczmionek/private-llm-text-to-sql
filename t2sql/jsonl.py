"""Minimal JSON Lines reader shared by the evaluation scripts and the tests."""

import json
from pathlib import Path


def read_jsonl(path: str | Path) -> list[dict]:
    """Return one parsed object per non-blank line of a JSON Lines file."""
    with open(path) as f:
        return [json.loads(line) for line in f if line.strip()]
