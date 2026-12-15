"""python -m t2sql "Which 5 customers have generated the most revenue overall?\""""

import sys

from . import pipeline
from .llm import LLMClient


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit('usage: python -m t2sql "your question"')
    llm = LLMClient()
    llm.wait_ready(timeout_s=180)  # scripts/serve_model.sh returns while the model is still loading
    out = pipeline.ask(llm, " ".join(sys.argv[1:]))
    print(out["sql"], end="\n\n")
    if out["result"]:
        cols, rows = out["result"]["columns"], out["result"]["rows"]
        print(" | ".join(cols))
        for r in rows[:20]:
            print(" | ".join(str(v) for v in r))
        if len(rows) > 20:
            print(f"... {len(rows) - 20} more rows")
        print()
    print(out["answer"])
    if out["unverified"]:
        print(f"(numbers not found in the result: {', '.join(out['unverified'])})")
    print(f"[{len(out['attempts'])} attempt(s), {out['total_seconds']} s]")


if __name__ == "__main__":
    main()
