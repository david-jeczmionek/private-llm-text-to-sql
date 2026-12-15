"""Spider 1.0 dev subset: execution accuracy of the agent loop against a local model.

    python -m eval.run_spider --tag llama-3.2-3b --model-label "Llama 3.2 3B Instruct (Q4_K_M)"
    python -m eval.run_spider --tag llama-3.2-3b --summarise-only  # rebuild summary/report
    python -m eval.run_spider --tag llama-3.2-3b --rescore          # rerun saved SQL, recompute repo/strict

Writes results/spider/<tag>/records.jsonl, summary.json and report.md.

Each question goes through pipeline.write_and_run with the Spider prompt: up to 3 attempts with
the database error fed back, then one optional repair round when the final query returns no
rows. Three stages are scored from the same run, so they differ only by the extra rounds:

  first    the first query the model wrote
  retry    after self-correction from database errors (the loop used for results/v1, v2)
  repair   after the empty-result repair round (identical to retry unless the result was empty)

Each stage is scored three ways:

  repo     t2sql/evaluate.py results_match: extra columns allowed, numbers compared at the
           coarser printed precision, case-insensitive text, row order ignored (this
           repository's own matching rule)
  strict   the same with the number of columns required to match
  official the official Spider execution match (test-suite-sql-eval eval_exec_match)

Questions run sorted by database, so llama.cpp's prompt cache holds the schema prefix between
consecutive questions on the same database. The latency is measured that way.

--rescore needs the Spider databases but no model: it reruns the gold query and every saved stage
query on the read-only connection and recomputes the repo and strict flags with the current
t2sql/evaluate.py. The official flags are kept, because the official scorer is pinned.
"""

import argparse
import json
import platform
import statistics
import time
from collections import Counter, defaultdict
from pathlib import Path

from eval import stats
from t2sql import pipeline, spider
from t2sql.evaluate import results_match
from t2sql.jsonl import read_jsonl
from t2sql.llm import LLMClient

ROOT = Path(__file__).resolve().parent.parent
STAGES = ("first", "retry", "repair")
METRICS = ("repo", "strict", "official")


def stage_results(out: dict) -> dict:
    """(sql, result or None) for each stage of one write_and_run output.

    A retry only happens after a database error, so "first" and "retry" can differ only where the
    first query did not run: self-correction can fix a question but never break one."""
    final = (out["sql"], out["result"])
    retry = (
        (out["before_repair"]["sql"], out["before_repair"]["result"])
        if "before_repair" in out
        else final
    )
    first_attempt = out["attempts"][0]
    first = retry if first_attempt["error"] is None else (first_attempt["sql"], None)
    return {"first": first, "retry": retry, "repair": final}


def score(sql: str, result: dict | None, gold: dict, path: Path, gold_sql: str, official) -> dict:
    """The official check only runs queries that already ran on the read-only connection: its own
    executor opens the file read-write and has no working timeout."""
    if result is None:
        return {
            "executable": False,
            "repo": False,
            "strict": False,
            "official": False,
            "n_rows": None,
        }
    return {
        "executable": True,
        "repo": results_match(gold, result),
        "strict": results_match(gold, result, strict=True),
        "official": spider.official_exec_match(path, sql, gold_sql, official),
        "n_rows": len(result["rows"]),
    }


def evaluate_one(
    llm: LLMClient, q: dict, sdb: spider.SpiderDB, system: str, official, repair: bool
) -> dict:
    gold = sdb.run(q["query"])
    started = time.monotonic()
    out = pipeline.write_and_run(
        llm, q["question"], system=system, run=sdb.run, repair_empty=repair
    )
    seconds = time.monotonic() - started
    calls = out["attempts"] + ([out["repair"]] if "repair" in out else [])
    stages = {}
    for name, (sql, result) in stage_results(out).items():
        stages[name] = {
            "sql": sql,
            **score(sql, result, gold, sdb.path, q["query"], official),
            "rows": (result or {}).get("rows", [])[:3],
        }
    return {
        "dev_index": q["dev_index"],
        "db_id": q["db_id"],
        "hardness": q["hardness"],
        "question": q["question"],
        "gold_sql": q["query"],
        "gold_n_rows": len(gold["rows"]),
        "gold_rows": gold["rows"][:3],
        "gold_truncated": gold["truncated"],
        "attempts": out["attempts"],
        "repair": out.get("repair"),
        "repair_triggered": "repair" in out,
        "stages": stages,
        "n_llm_calls": len(calls),
        "sql_seconds": round(seconds, 2),
        "prompt_tokens": sum(c["prompt_tokens"] for c in calls),
        "completion_tokens": sum(c["completion_tokens"] for c in calls),
    }


def rescore(records: list[dict]) -> list[dict]:
    """Reruns the gold and saved stage queries and recomputes the repo and strict flags."""
    dbs, out = {}, []
    for r in records:
        sdb = dbs.setdefault(r["db_id"], spider.SpiderDB(spider.db_path(r["db_id"])))
        gold = sdb.run(r["gold_sql"])
        if gold["rows"][:3] != r["gold_rows"]:
            raise SystemExit(f"dev {r['dev_index']}: gold result differs from the recorded run")
        stages = {}
        for name, st in r["stages"].items():
            if st["executable"]:
                res = sdb.run(st["sql"])
                if res["rows"][:3] != st["rows"]:
                    raise SystemExit(
                        f"dev {r['dev_index']} {name}: result differs from the recorded run"
                    )
                st = {
                    **st,
                    "repo": results_match(gold, res),
                    "strict": results_match(gold, res, strict=True),
                }
            stages[name] = st
        out.append({**r, "stages": stages})
    for sdb in dbs.values():
        sdb.close()
    return out


def _pct(k: int, n: int) -> float:
    return round(100.0 * k / n, 1) if n else float("nan")


def summarise(records: list[dict], meta: dict, dev_counts: dict) -> dict:
    by_h = defaultdict(list)
    for r in records:
        by_h[r["hardness"]].append(r)
    acc = {}
    for stage in STAGES:
        for metric in METRICS:
            k = {h: sum(r["stages"][stage][metric] for r in rs) for h, rs in by_h.items()}
            n = {h: len(rs) for h, rs in by_h.items()}
            dw = stats.stratified(k, n, dev_counts)
            acc[f"{stage}/{metric}"] = {
                "by_hardness": {
                    h: {
                        "k": k[h],
                        "n": n[h],
                        "pct": _pct(k[h], n[h]),
                        "ci95": stats.wilson(k[h], n[h]),
                    }
                    for h in spider.HARDNESS
                    if h in n
                },
                "subset": {
                    "k": sum(k.values()),
                    "n": len(records),
                    "pct": _pct(sum(k.values()), len(records)),
                    "ci95": stats.wilson(sum(k.values()), len(records)),
                },
                "dev_weighted": {
                    "estimate": dw["estimate"],
                    "ci95": stats.stratified_bayes(k, n, dev_counts),
                    "se_normal": dw["se"],
                    "ci95_normal": dw["ci95"],
                },
            }

    def flips(a: str, b: str, metric: str) -> dict:
        return {
            "fixed": sum(not r["stages"][a][metric] and r["stages"][b][metric] for r in records),
            "broken": sum(r["stages"][a][metric] and not r["stages"][b][metric] for r in records),
        }

    triggered = [r for r in records if r["repair_triggered"]]
    seconds = sorted(r["sql_seconds"] for r in records)
    # Questions whose gold query returns no rows: an empty prediction passes the official match.
    empty = [r for r in records if r["gold_n_rows"] == 0]
    non_empty = defaultdict(list)
    for r in records:
        if r["gold_n_rows"] > 0:
            non_empty[r["hardness"]].append(r)
    k_ne = {h: sum(r["stages"]["repair"]["official"] for r in rs) for h, rs in non_empty.items()}
    n_ne = {h: len(rs) for h, rs in non_empty.items()}
    return {
        **meta,
        "n_questions": len(records),
        "accuracy": acc,
        "executable": {
            s: _pct(sum(r["stages"][s]["executable"] for r in records), len(records))
            for s in STAGES
        },
        # first -> retry can only fix (see stage_results), so only the fixed count is reported
        "self_correction_fixed": {m: flips("first", "retry", m)["fixed"] for m in METRICS},
        "needed_retry": sum(len(r["attempts"]) > 1 for r in records),
        "gold_empty": {
            "questions": len(empty),
            "by_db": dict(Counter(r["db_id"] for r in empty)),
            "final_official_passes": sum(r["stages"]["repair"]["official"] for r in empty),
            "final_official_dev_weighted_without_them": stats.stratified(k_ne, n_ne, dev_counts)[
                "estimate"
            ],
        },
        "empty_repair": {
            "triggered": len(triggered),
            "gold_also_empty": sum(r["gold_n_rows"] == 0 for r in triggered),
            "repaired_query_ran": sum(r["repair"]["error"] is None for r in triggered),
            "still_empty_after": sum(r["stages"]["repair"]["n_rows"] == 0 for r in triggered),
            **{m: flips("retry", "repair", m) for m in METRICS},
        },
        "latency": {
            "sql_seconds_median": round(statistics.median(seconds), 1),
            "sql_seconds_p90": round(seconds[int(0.9 * (len(seconds) - 1))], 1),
            "sql_seconds_mean": round(statistics.mean(seconds), 1),
            "by_hardness_median": {
                h: round(statistics.median(r["sql_seconds"] for r in by_h[h]), 1)
                for h in spider.HARDNESS
                if h in by_h
            },
            "llm_calls_mean": round(statistics.mean(r["n_llm_calls"] for r in records), 2),
            "completion_tokens_mean": round(
                statistics.mean(r["completion_tokens"] for r in records), 1
            ),
        },
        "disagreement_final": _disagreement(records, "repair"),
    }


def _disagreement(records: list[dict], stage: str) -> dict:
    """Where the repo matcher and the official match disagree, and the visible reason."""
    out = defaultdict(int)
    for r in records:
        s = r["stages"][stage]
        if s["repo"] == s["official"]:
            continue
        if s["repo"]:
            out[
                "repo_only: extra columns"
                if not s["strict"]
                else "repo_only: same columns (tolerance, case, order)"
            ] += 1
        else:
            out["official_only"] += 1
    return dict(out)


def markdown(summary: dict, records: list[dict]) -> str:
    s = summary
    a = s["accuracy"]
    lines = [
        f"# Spider dev subset: {s['model']} on {s['hardware']}",
        "",
        f"{s['n_questions']} questions (50 per official hardness level), run {s['date']}. Temperature 0.",
        "",
        "| Stage | Metric | "
        + " | ".join(spider.HARDNESS)
        + " | subset | dev-weighted (95 % CI) |",
        "|---|---|" + "---|" * len(spider.HARDNESS) + "---|---|",
    ]
    for stage in STAGES:
        for m in METRICS:
            v = a[f"{stage}/{m}"]
            dw = v["dev_weighted"]
            lines.append(
                f"| {stage} | {m} | "
                + " | ".join(f"{v['by_hardness'][h]['pct']}" for h in spider.HARDNESS)
                + f" | {v['subset']['pct']} | {dw['estimate']} ({dw['ci95'][0]}-{dw['ci95'][1]}) |"
            )
    er, ge, sc = s["empty_repair"], s["gold_empty"], s["self_correction_fixed"]
    ex = s["executable"]

    def flip(d: dict) -> str:
        return f"{d['fixed']} fixed, {d['broken']} broken"

    lines += [
        "",
        "Dev-weighted interval: Jeffreys posterior per level plus the unsampled dev questions "
        "(eval/stats.py stratified_bayes).",
        "",
        f"- Query runs: first {ex['first']} %, retry {ex['retry']} %, repair {ex['repair']} %.",
        f"- Self-correction (first -> retry) fixed {sc['official']} questions under the official match, "
        f"{sc['repo']} repo, {sc['strict']} strict; {s['needed_retry']} questions needed a retry. "
        "A retry only follows a database error, so it cannot break a question.",
        f"- Empty-result repair: triggered {er['triggered']} times (gold also empty in {er['gold_also_empty']}); "
        f"official {flip(er['official'])}, repo {flip(er['repo'])}, strict {flip(er['strict'])}.",
        f"- Gold query returns no rows: {ge['questions']} questions ("
        + ", ".join(f"{d} {c}" for d, c in ge["by_db"].items())
        + "), final query passes the "
        f"official match on {ge['final_official_passes']}; dev-weighted official accuracy without them "
        f"{ge['final_official_dev_weighted_without_them']} %.",
        f"- Latency per question: median {s['latency']['sql_seconds_median']} s, p90 {s['latency']['sql_seconds_p90']} s.",
        "- Repo matcher vs official match on the final queries: "
        + (", ".join(f"{k} {v}" for k, v in s["disagreement_final"].items()) or "no disagreement")
        + ".",
        "",
        "## Failures (final stage, official metric)",
        "",
    ]
    for r in records:
        st = r["stages"]["repair"]
        if st["official"]:
            continue
        err = r["attempts"][-1]["error"] if not st["executable"] else None
        lines += [
            f"**dev {r['dev_index']} ({r['db_id']}, {r['hardness']})** {r['question']}",
            "",
            "```sql",
            f"-- gold\n{r['gold_sql']}",
            f"-- predicted\n{st['sql']}",
            "```",
            f"Error: {err}"
            if err
            else f"Returned {st['n_rows']} rows {st['rows']}; gold {r['gold_n_rows']} rows {r['gold_rows']}"
            + ("; passes the repo matcher" if st["repo"] else ""),
            "",
        ]
    return "\n".join(lines) + "\n"


def server_info(llm: LLMClient) -> dict:
    try:
        props = llm._http.get(f"{llm.url}/props", timeout=10).json()
        return {
            "model_path": props.get("model_path"),
            "n_ctx": props.get("default_generation_settings", {}).get("n_ctx"),
            "build": props.get("build_info"),
        }
    except Exception:  # noqa: BLE001 - provenance only
        return {}


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--tag", required=True, help="results/spider/<tag>")
    ap.add_argument("--model-label", default="")
    ap.add_argument("--hardware", default=f"{platform.machine()} CPU")
    ap.add_argument("--subset", default=str(ROOT / "eval" / "spider_subset.json"))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--no-repair", action="store_true", help="skip the empty-result repair round")
    ap.add_argument(
        "--summarise-only", action="store_true", help="rebuild summary/report from records.jsonl"
    )
    ap.add_argument(
        "--rescore",
        action="store_true",
        help="rerun the saved SQL on the Spider databases and recompute repo/strict (no model)",
    )
    args = ap.parse_args()

    subset = json.loads(Path(args.subset).read_text())
    out_dir = ROOT / "results" / "spider" / args.tag
    if args.summarise_only or args.rescore:
        records = read_jsonl(out_dir / "records.jsonl")
        if args.rescore:
            old, records = records, rescore(records)
            for a, b in zip(old, records, strict=False):
                for st in STAGES:
                    for m in ("repo", "strict"):
                        if a["stages"][st][m] != b["stages"][st][m]:
                            print(
                                f"dev {b['dev_index']} {st}/{m}: {a['stages'][st][m]} -> {b['stages'][st][m]}"
                            )
            with open(out_dir / "records.jsonl", "w") as f:
                for r in records:
                    f.write(json.dumps(r, default=str) + "\n")
        meta = json.loads((out_dir / "summary.json").read_text())
        meta = {
            k: meta[k]
            for k in ("model", "hardware", "date", "server", "wall_seconds", "repair_round")
        }
    else:
        dev = json.loads((spider.SPIDER_DIR / "dev.json").read_text())
        items = sorted(subset["items"], key=lambda it: (it["db_id"], it["dev_index"]))
        if args.limit:
            items = items[: args.limit]
        official = spider.load_official()
        llm = LLMClient()
        llm.wait_ready()
        records, dbs, systems = [], {}, {}
        started = time.monotonic()
        for i, it in enumerate(items, 1):
            q = {**dev[it["dev_index"]], **it}
            if q["db_id"] not in dbs:
                dbs[q["db_id"]] = spider.SpiderDB(spider.db_path(q["db_id"]))
                systems[q["db_id"]] = spider.sql_system(dbs[q["db_id"]].path)
            rec = evaluate_one(
                llm, q, dbs[q["db_id"]], systems[q["db_id"]], official, repair=not args.no_repair
            )
            records.append(rec)
            st = rec["stages"]
            print(
                f"{i:3d} {rec['hardness']:6s} first {int(st['first']['official'])} retry {int(st['retry']['official'])} "
                f"repair {int(st['repair']['official'])} repo {int(st['repair']['repo'])} "
                f"{rec['n_llm_calls']} calls {rec['sql_seconds']:5.1f} s  {rec['db_id']}: {rec['question'][:70]}",
                flush=True,
            )
        meta = {
            "model": args.model_label or args.tag,
            "hardware": args.hardware,
            "date": time.strftime("%Y-%m-%d"),
            "server": server_info(llm),
            "wall_seconds": round(time.monotonic() - started),
            "repair_round": not args.no_repair,
        }
        out_dir.mkdir(parents=True, exist_ok=True)
        with open(out_dir / "records.jsonl", "w") as f:
            for r in records:
                f.write(json.dumps(r, default=str) + "\n")
    summary = summarise(records, meta, subset["dev_counts"])
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    (out_dir / "report.md").write_text(markdown(summary, records))
    a = summary["accuracy"]
    print(json.dumps({k: a[k]["dev_weighted"]["estimate"] for k in a}, indent=1))


if __name__ == "__main__":
    main()
