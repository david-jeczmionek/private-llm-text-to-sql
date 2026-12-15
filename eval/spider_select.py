"""Draws the fixed Spider dev subset: python -m eval.spider_select  ->  eval/spider_subset.json

50 questions from each official hardness level (easy, medium, hard, extra), drawn with a fixed
seed. Equal allocation gives every level the same precision (about +-14 points at n = 50); the
full-dev accuracy is then estimated by weighting each level by its share of the 1,034 dev
questions (see eval/stats.py). A proportional draw would put only 32 questions in "extra".
"""

import argparse
import json
import random
from collections import Counter
from pathlib import Path

from t2sql import spider

ROOT = Path(__file__).resolve().parent.parent
SEED = 2018
PER_LEVEL = 50


def stratified_sample(levels: list[str], per_level: int, seed: int) -> list[int]:
    """Indices into `levels`, `per_level` from each level, sorted. Deterministic for a seed."""
    rng = random.Random(seed)
    chosen = []
    for level in spider.HARDNESS:
        pool = [i for i, h in enumerate(levels) if h == level]
        chosen += rng.sample(pool, min(per_level, len(pool)))
    return sorted(chosen)


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--per-level", type=int, default=PER_LEVEL)
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--out", default=str(ROOT / "eval" / "spider_subset.json"))
    args = ap.parse_args()

    dev = json.loads((spider.SPIDER_DIR / "dev.json").read_text())
    off = spider.load_official()
    levels = [spider.official_hardness(spider.db_path(q["db_id"]), q["query"], off) for q in dev]
    chosen = stratified_sample(levels, args.per_level, args.seed)
    out = {
        "source": "Spider 1.0 dev.json (1,034 questions, 20 databases); dev_index is the position in that file",
        "seed": args.seed,
        "per_level": args.per_level,
        "dev_counts": {h: Counter(levels)[h] for h in spider.HARDNESS},
        "items": [
            {"dev_index": i, "db_id": dev[i]["db_id"], "hardness": levels[i]} for i in chosen
        ],
    }
    Path(args.out).write_text(json.dumps(out, indent=1) + "\n")
    print(
        f"{len(chosen)} questions from {len({dev[i]['db_id'] for i in chosen})} databases -> {args.out}"
    )
    print(Counter(levels[i] for i in chosen))


if __name__ == "__main__":
    main()
