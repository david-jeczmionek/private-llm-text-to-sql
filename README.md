# private-llm-text-to-sql

[![CI](https://github.com/david-jeczmionek/private-llm-text-to-sql/actions/workflows/ci.yml/badge.svg)](https://github.com/david-jeczmionek/private-llm-text-to-sql/actions/workflows/ci.yml)

Ask a company database questions in plain English. A small open-weight model running on a CPU
writes the SQL, the query runs on a locked-down read-only connection, and the model explains the
result in one to three sentences. No question, schema or result leaves the machine.

- **Qwen2.5-Coder 7B answers 86.0% of 100 business questions correctly** on a demo wholesaler
  database (prompt v3, CPU only), or 62.0% under the strict matcher, which allows no extra
  columns. On the 40 questions held out from the v3 design it answers 80.0%. Llama 3.2 3B
  answers 65.0%, 48.0% strict and 55.0% on the held-out 40.
- **Reruns barely differ:** three 7B runs in shuffled order wrote the same SQL for 96.0% of the
  questions and scored 78.0% to 80.0%.
- **Business rules described as views (prompt v3) helped the 7B model on the questions they were
  designed from, with no measurable gain on new ones.** Against each of its three v2 runs: 8
  questions fixed, 0 to 2 broken, exact McNemar p = 0.008 to 0.11, so below 0.05 against the
  first run only. But 6 of the 8 are among the 60 questions whose v2 failures shaped the views; on
  batch 2, the only questions the v3 design did not see, v3 fixed 2 and broke 0, 2 and 2 (p = 0.50
  to 1.0). The 3B gained nothing measurable (10 fixed, 5 broken, p = 0.30).
- **40 held-out questions written before any model saw them** are the hardest for Llama: 47.5%
  with v2, against 71.1% on the dev questions its prompt was tuned on.
- **On a 200-question Spider 1.0 subset** the loop scores 70.4% (Llama) and 90.4% (Qwen) official
  execution match ([docs/SPIDER.md](docs/SPIDER.md)).

![Execution accuracy per question split for every run](docs/images/accuracy_by_split.png)

*The v1 failures on the dev questions shaped the v2 rules, and the v2 failures on dev and batch 1
the v3 views, so batch 1 is held out for v1 and v2 only (hatched for v3) and batch 2 is the only
split held out for every prompt. Whiskers: the 95% Wilson interval of a single run, or the lowest
and highest of the three Qwen v2 runs.*

## Results on the demo database

Execution accuracy (EX): the model's query returns the same answer as the gold query (matching
rule [below](#the-demo-database-and-the-benchmark)). Final answers, after up to three attempts.
The default (lenient) matcher accepts a result that has every gold column plus extra ones, such
as the revenue next to each of the "top 5 products"; the strict matcher accepts only results with
exactly the gold columns. Both ignore column names, column order and (unless the question asks
for an order) row order, and compare numbers at the coarser of the two printed precisions.

Both models are 4-bit GGUF files (Q4_K_M) served by llama.cpp in Docker on an Apple M3 Pro,
8 CPU threads, no GPU, temperature 0.

| Final EX | Llama 3.2 3B, v1 | Llama 3.2 3B, v2 | Llama 3.2 3B, v3 | Qwen2.5-Coder 7B, v2: mean of 3 runs (range) | Qwen2.5-Coder 7B, v3 |
|---|---|---|---|---|---|
| All 100 questions | 55.0% | 60.0% | 65.0% | 79.3% (78.0–80.0) | 86.0% |
| All 100, strict | 39.0% | 43.0% | 48.0% | 56.3% (55.0–57.0) | 62.0% |
| Dev (45) | 64.4% | 71.1% | 75.6% | 80.0% (every run) | 88.9% |
| Batch 1 (15): held out for v1 and v2, not for v3 | 60.0% | 60.0% | 60.0% | 80.0% (every run) | 93.3% |
| Batch 2 (40): held out for every prompt | 42.5% | 47.5% | 55.0% | 78.3% (75.0–80.0) | 80.0% |
| Batch 2, strict | 30.0% | 32.5% | 40.0% | 58.3% (55.0–60.0) | 60.0% |

The v3 views were designed from the v2 failures on the dev questions and batch 1
([docs/V2_FAILURES.md](docs/V2_FAILURES.md)), so the v3 scores on those 60 questions are not
held-out scores; batch 2 is the only split the v3 design did not see.

The Llama v1 and v2 columns combine the 60-question run with its batch-2 run (`a_final_ex`,
`a_strict_ex` and the `b_` values of the Llama comparisons in `results/comparisons.json`), the
Qwen v2 column is `final_ex` and `strict_ex` in `variance_v2.json`, and the v3 columns come from
each run's `summary.json`.

Per-question output: Llama in [`results/v1/`](results/v1/), [`results/v2/`](results/v2/),
[`results/v3/`](results/v3/), [`results/v1_batch2/`](results/v1_batch2/) and
[`results/v2_batch2/`](results/v2_batch2/); Qwen in
[`results/qwen2.5-coder-7b/`](results/qwen2.5-coder-7b/), with the spread of its three v2 runs
in `variance_v2.json`. Paired comparisons (exact McNemar tests) are in
[`results/comparisons.json`](results/comparisons.json). A detailed v1 and v2 table for the first
60 questions (45 dev, 15 held-out) is in
[docs/BENCHMARK.md](docs/BENCHMARK.md#first-60-questions-v1-and-v2-in-detail).

**Time per question.** Llama takes a median of 4.9 s from question to answer on the first 60
questions (`results/v2/summary.json`). The Qwen runs shared the machine with other heavy jobs, so
their medians of 10.5 to 14.8 s per question are upper bounds, not measurements.

## What the numbers say

- **The 7B code model is better on the same prompt.** Against Llama v2, Qwen's first v2 run fixed
  23 questions and broke 5 (exact McNemar p < 0.001).
- **Reruns are close to deterministic.** The only differences between the three Qwen v2 runs are
  the question order and the server's cache. 96.0% of the questions got the same SQL in every run,
  and 2 changed verdict (h45 and h54): 78 were right in every run and 80 in at least one. With 100
  questions the uncertainty that matters is which questions were asked, so prompts and models are
  compared with paired McNemar tests on the same questions. One run's 95% Wilson interval on the
  100 questions is far wider than the rerun spread: 77.9–91.5% for Qwen v3 (`final_ex_wilson95`).
  Llama was run once per prompt, so its rerun spread is not measured.
- **The views helped Qwen on the questions they were designed from, mostly without being
  queried, and not measurably on new questions.** v3 adds `order_overview` (every order, whatever
  its status, with `is_sold`, `days_to_ship`, line count and value) and `ticket_overview`
  (`is_resolved`, `hours_to_resolve`), aimed at the largest failure classes of Llama's v2 run on
  the first 60 questions, dev and batch 1 ([docs/V2_FAILURES.md](docs/V2_FAILURES.md)). Against
  every v2 run, v3 fixed the same 8 questions and broke only h45 and h54, which also flip between
  v2 runs. 6 of the 8 fixes are among those 60 questions (q18, q26, q35, q40 and the batch-1
  questions h01 and h10, both listed in `results/v2/failures.csv`). On batch 2, the only questions
  the v3 design did not see, v3 fixed 2 (h18, h42) and broke 0, 2 and 2 against the three v2 runs
  (p = 0.50, 1.0 and 1.0): 80.0% against 75.0% to 80.0%. Only 1 of the 8 fixed queries names a
  view (`ticket_overview`; `fixed_queries_using_v3_views` in `results/comparisons.json`), so the
  gain seems to come from the view descriptions, which spell out that an order count includes
  every status, more than from the views. Llama's 100 v3 queries name `ticket_overview` twice and
  `order_overview` never; on batch 2 its v3 run fixed 6 and broke 3 (p = 0.51).
- **Prompt rules fixed what they were written for, and little else.** v2 adds four rules, each
  aimed at one failure class from the v1 dev run. Against v1 it fixed 3 dev questions and broke
  none (p = 0.25). On the 55 held-out questions it fixed 8 and broke 6 (p = 0.79). The model often
  ignores the rules: with "never subtract date strings" in the prompt, held-out h14 still computes
  `resolved_at - opened_at`.
- **Self-correction from database errors helps a little.** Feeding the error back fixed 1 or 2
  questions per Llama v1 or v2 run, 8 in Llama's v3 run and 1 in Qwen's first run. Most wrong
  answers come from queries that run and compute the wrong thing, which no database error can
  catch.
- **Fixes in code hold.** v1's answer step told the user "No matching data was found" for 4
  results that had a value. v2 answers empty results in code, without the model, and shows one-row
  results as `column: value`. The number check flags figures in an answer that are not in the
  result: on the first 60 questions it caught both of v2's mis-copied digits (EUR 3,049,224.43
  written as 2,049,224.43). Details in
  [docs/BENCHMARK.md](docs/BENCHMARK.md#first-60-questions-v1-and-v2-in-detail).

**Where Llama v2 fails** on the first 60 questions: 19 of them, in seven classes. The largest are
the `sales_lines` view used where the raw tables are needed (5 questions) and date arithmetic
without `julianday` (4). The table with examples is in [docs/V2_FAILURES.md](docs/V2_FAILURES.md),
and there is one row per question in [`results/v2/failures.csv`](results/v2/failures.csv).

## Spider 1.0

On a fixed 200-question subset of the Spider 1.0 dev set (20 databases, 50 questions per official
hardness level, CPU only, 4 threads, temperature 0) the same loop scores 70.4% (Llama 3.2 3B)
and 90.4% (Qwen2.5-Coder 7B) official execution match, weighted to the dev mix. The full table,
the three scoring rules and the error taxonomy are in [docs/SPIDER.md](docs/SPIDER.md), and the
raw output in [`results/spider/`](results/spider/).

![Spider execution accuracy by hardness, Llama 3.2 3B vs Qwen2.5-Coder 7B](docs/images/spider_by_hardness.png)

*Correct answers by official hardness level; the gap between the models grows with hardness.*

- **The gap grows with hardness.** On extra-hard questions Qwen gets 31 of 50 and Llama 16.
- **Self-correction fixed 7 (Llama) and 8 (Qwen) questions,** every one after a "no such column"
  or "ambiguous column name" error. The empty-result repair round changed no outcome.
- **Part of the remaining error is in the gold queries.** Hand-checking found 8 wrong or ambiguous
  gold queries among the failures of each model. Spider is also public and old, so both models
  have probably seen it ([Limitations](#limitations)).

## Method

```text
question ──► model writes SQLite ──► validate ──► run read-only ──► result table ──► model explains
                 ▲  (schema + business       │ error                         │
                 │   rules in the prompt)    ▼                               ▼
                 └──── database error fed back (up to 3 attempts)   numbers checked against the result
```

1. **Schema in the prompt.** The live schema is read from SQLite and rendered compactly, with
   business rules in the column comments ("revenue excludes cancelled and returned orders",
   "days to ship = julianday(shipped_date) - julianday(order_date)"). A view, `sales_lines`,
   has the revenue logic built in, so most business questions need no joins. Prompt v3 also
   shows `order_overview` and `ticket_overview`, two views with the order-status rules, shipping
   days and resolution hours built in.
2. **Self-correction.** If the query fails, the SQLite error goes back to the model, which
   gets up to three attempts.
3. **Arithmetic stays in code.** Totals, minimum and maximum of the result are computed in Python
   and given to the model. The model is told not to calculate anything itself. An empty result
   is answered in code without calling the model.
4. **Number check.** Numbers in the model's sentence that cannot be traced to the result, the
   computed facts or the question are flagged (`unverified_numbers`), each at the precision it
   is written with. Integers up to 12 and year-like values are not checked. It catches copying
   errors, not a wrong query: a wrong result copied correctly passes.
5. **Prompt caching.** The system prompt and schema form an identical prefix for every question,
   which llama.cpp keeps cached. After the first question, only the new question is processed,
   which is what makes a 3B model on a CPU answer in a few seconds.

### Read-only, whatever the model writes

The model's SQL is never trusted. Four independent layers in [`t2sql/db.py`](t2sql/db.py):

1. The database file is opened with `mode=ro&immutable=1` and `PRAGMA query_only = ON`.
2. A SQLite authorizer allows reading and functions only; writes, `ATTACH`, `PRAGMA` and schema
   changes are denied by the engine itself.
3. Only a single `SELECT` / `WITH` statement is accepted (semicolons inside strings, quoted
   identifiers and comments are fine).
4. A progress handler stops queries after 5 s, no string or blob may grow past 1 MB
   (`SQLITE_LIMIT_LENGTH`, so `randomblob(500000000)` fails instead of allocating 500 MB), and
   results are capped at 200 rows.

[`tests/test_db.py`](tests/test_db.py) checks each layer on its own: a write with the authorizer
off, a `DELETE` hidden inside a CTE (stopped by the authorizer), a second statement (also after
a string, a quoted identifier or a comment), an endless recursive query, a 500 MB blob and the
row cap.

### The demo database and the benchmark

The demo database is *Trailhead Outfitters*, a fictional European outdoor-gear wholesaler built
by [`t2sql/seed.py`](t2sql/seed.py) with a fixed seed (tables, row counts and design in
[docs/BENCHMARK.md](docs/BENCHMARK.md)).
[`eval/questions.jsonl`](eval/questions.jsonl): 100 questions with gold SQL. 45 **dev** questions
in 9 categories were written first. 55 **held-out** questions in 8 of the 9 categories (no
follow-up) were not used to write the v1 or v2 prompt. Batch 1 (`h01` to `h15`) was written after
the v1 error analysis; its v2 failures, with the dev ones, were used to design the v3 views, so
for v3 it is not held out. Batch 2 (`h16` to `h55`, 5 per category) was written and committed with
its gold SQL before any model was run on it, and is held out for every prompt. Categories,
examples and the batches are in [docs/BENCHMARK.md](docs/BENCHMARK.md).

**Matching rule** ([`t2sql/evaluate.py`](t2sql/evaluate.py)). Both queries run on the same
database and their results are compared as a multiset of rows; column names, column order and
row order are ignored, and numbers are compared at the coarser of the two printed precisions
(41.5 and 41.47 agree, 15.01 and 14.97 do not). Counts must match exactly, and text is compared
case-insensitively ('Berlin' and 'berlin' agree). The model may return
extra columns; the strict score allows none. `db.execute` rounds floats to 2 decimals before
the comparison. `make rounding-check` reruns the saved queries of every committed run (the 9
benchmark runs, 700 answers, and the 2 Spider runs of 200 questions) at 6 decimals: no lenient or
strict verdict changes. Full rule and rounding check in [docs/MATCHING.md](docs/MATCHING.md).

None of the four worked examples in the prompt is a benchmark question, but dev q38 ("Average
satisfaction score by ticket priority") differs from the fourth ("by ticket category") by one
word. The Spider subset, its prompt and its scoring rules are described in
[docs/SPIDER.md](docs/SPIDER.md).

## Validation

`make test` runs the unit tests with no model and no Spider download (one skips unless the
official Spider scorer is downloaded); the Spider code runs on a tiny fixture database. They cover:

- **Read-only guarantees** ([`tests/test_db.py`](tests/test_db.py)): writes, a `DELETE` hidden in
  a CTE, `PRAGMA`, a second statement, an endless recursive query, a 500 MB blob, the row cap,
  2-decimal rounding.
- **Matching rule** ([`tests/test_evaluate.py`](tests/test_evaluate.py)): printed-precision
  tolerance, exact counts, extra columns, case-insensitive text, row and column pairing against
  trying every pairing, a bounded search on wide results.
- **Pipeline logic** ([`tests/test_pipeline.py`](tests/test_pipeline.py)): self-correction, empty
  results answered in code, the number check (decimal-exact at the written precision) and its
  exemptions.
- **Gold queries** ([`tests/test_gold.py`](tests/test_gold.py)): every gold query runs and
  returns rows on the seeded database and gives the gold rows recorded in every committed run,
  and each run covers exactly the questions of its batch.
- **Run comparisons** ([`tests/test_variance.py`](tests/test_variance.py)): the run-to-run
  report, the paired comparison with its exact McNemar p-values against hand-computed values, the
  per-view query counts, the figure's per-split counts, and batch 1 held out for v1 and v2 but
  not for v3.
  [`tests/test_readme.py`](tests/test_readme.py) checks the results table and the comparisons
  and intervals this README quotes against the committed result files.
- **Rounding check** ([`tests/test_rounding_check.py`](tests/test_rounding_check.py)):
  `results/rounding_check/summary.json` covers every committed `records.jsonl`, a strict verdict
  change counts, and the benchmark-only mode keeps the Spider entries.
- **Spider code** ([`tests/test_spider.py`](tests/test_spider.py)): prompt, repair round,
  sampling, intervals, taxonomy rules.
- **HTTP API** ([`tests/test_app.py`](tests/test_app.py)): routes, request limits, unrounded
  rows for the user, 422 when no query runs, 503 when the model server does not answer, the
  optional API key, and 429 over the concurrency cap.
- **Makefile** ([`tests/test_makefile.py`](tests/test_makefile.py)): the Spider and variance
  loops stop at the first failed model run and stop their server, so no report is built from
  partial results; each model target runs the questions and prompts it names;
  `make rescore-benchmark` covers every committed run; and CI reruns it.

Beyond the unit tests: `make rescore` recomputes every score in `results/` from the saved
queries and reproduces every file unchanged (checked on a fresh clone). CI runs
`make rescore-benchmark rounding-check-benchmark` on every push, offline, and fails if any
committed file changes; the figures are redrawn but not compared there, because PNG bytes can
differ between platforms. The official Spider
scorer was run inside the runner and through its own command line and agrees on every question
for both models (`results/spider/*/official_cli.json`). The rounding check is described above.

## Quick start

**Prerequisites.** Python 3.11 (CI and the committed results use 3.11; the default `python3` on
macOS is often older, so `make venv` calls `python3.11`, or pass `PYTHON3=/path/to/python3.11`).
Tested on macOS (Apple M3 Pro) and Ubuntu (CI). `make test` and `make rescore-benchmark` need no
model, no Docker and no credentials.
Running a model needs Docker, `curl` and `shasum`, 2.0 GB (Llama 3.2 3B) or 4.7 GB (Qwen2.5-Coder
7B) of disk, and a Docker memory limit above the model size. No GPU, no account, no API key. The
Spider part needs a further 206 MB download (884 MB unpacked).

```bash
git clone https://github.com/david-jeczmionek/private-llm-text-to-sql.git
cd private-llm-text-to-sql
make venv                      # .venv with Python 3.11 and requirements.txt
source .venv/bin/activate
python -m t2sql.seed           # builds data/company.db
make test                      # no model needed; one test skips without the Spider scorer
make rescore-benchmark         # recomputes the benchmark scores and figures from the saved queries
make venv-dev && make lint     # optional: ruff check and format check
git status --short             # empty: every file under results/ and docs/images/ is reproduced
```

### Reproducing the results

| Result | Command | Time | Needs |
|---|---|---|---|
| Unit tests | `make test` | seconds | nothing |
| Benchmark scores, comparisons, the Qwen spread and the figures, from saved queries | `make rescore-benchmark` | under a minute | nothing |
| Spider tables, official scorer, taxonomy, figures, from saved queries | `make venv-spider && make spider-data && make rescore` | under a minute plus the download | 206 MB Spider download |
| Rounding check, every committed run | `make rounding-check` | up to a few minutes | Spider data (`make spider-data`) |
| Rounding check, benchmark runs only (keeps the Spider entries) | `make rounding-check-benchmark` | under a minute | nothing |
| First 60 questions, Llama 3.2 3B, v1 and v2 (`results/v1`, `results/v2`) | `make benchmark` | about 5 min per prompt (60 questions at about 5 s) | Docker, 2.0 GB model |
| Held-out batch 2 with v1 and v2, and v3 on all 100 questions, Llama 3.2 3B | `make heldout` | 180 questions at a median of 5.9 to 7.5 s on a loaded machine | Docker, 2.0 GB model |
| Qwen2.5-Coder 7B: three v2 runs in shuffled order, then v3 | `make variance` | 400 questions at a median of 10.5 to 14.8 s on a loaded machine | Docker, 4.7 GB model |
| Spider run, both models | `make spider` | 20 min (Llama 3.2 3B) and 58 min (Qwen2.5-Coder 7B) | Docker, 2.0 GB and 4.7 GB models, Spider data |
| Tests, the first 60 questions and Spider | `make all` | about 1.5 hours | all of the above but `heldout` and `variance` |

`make rescore` re-executes the saved queries, so it checks the scoring code against the committed
`records.jsonl` files. A new model run gives new records: llama.cpp does not guarantee
bit-identical output (see Limitations), so expect scores within the sampling interval, not equal.
Times for the model runs come from `wall_seconds` in `results/spider/*/summary.json` and from the
median question time in each benchmark run's `summary.json`.

### Serve a model

```bash
./scripts/serve_model.sh       # downloads the GGUF once, checks its SHA-256, starts llama-server
```

This fetches `Llama-3.2-3B-Instruct-Q4_K_M.gguf` (2.0 GB) from Hugging Face into
`~/models/llama-3.2-3b/`, verifies it against the SHA-256 in the script, and runs the pinned
`ghcr.io/ggml-org/llama.cpp` image in a container named `t2sql-llm` on `127.0.0.1:8081`. Stop it
with `docker stop t2sql-llm`. `MODEL_NAME=qwen2.5-coder-7b` selects the 7B model;
`THREADS=4 CPUS=4` limits CPU use; `MODEL_DIR` moves the download. Any OpenAI-compatible server
works (Ollama, vLLM, a native `llama-server` build): point `LLM_URL` (default
`http://127.0.0.1:8081`) and `MODEL` at it.

### Ask a question, run the API

```bash
python -m t2sql "Which 5 customers have generated the most revenue overall?"
uvicorn t2sql.app:app --port 8000
curl -s localhost:8000/ask -H 'Content-Type: application/json' \
     -d '{"question": "Revenue by region in 2026"}'
```

The API has no authentication unless `T2SQL_API_KEY` is set; then `/ask` and `/schema` need the
header `X-API-Key` with that value. `T2SQL_MAX_CONCURRENT` (default 2) caps the questions answered
at once; a question over the cap gets HTTP 429. See [Limitations](#limitations) before exposing it
beyond `127.0.0.1`, uvicorn's default address.

### Run the evaluations step by step

```bash
python -m eval.run_eval --prompt v1 --batch 1 --hardware "your machine"   # results/v1/, first 60 questions
python -m eval.run_eval --prompt v2 --batch 1 --hardware "your machine"   # results/v2/
python -m eval.run_eval --prompt v3 --hardware "your machine"             # results/v3/, all 100
python -m eval.compare && python -m eval.plot && python -m eval.plot_runs
```

Note that these overwrite the committed `results/v1`, `results/v2` and `results/v3`; work in a
copy of the repository if you want to keep the originals.

```bash
make venv-spider                                    # nltk, sqlparse, gdown
make spider-data    # Spider 1.0 and the official scorer, into ~/data/private-llm-text-to-sql/
                    # (override with SPIDER_DATA)
MODEL_NAME=qwen2.5-coder-7b THREADS=4 CPUS=4 ./scripts/serve_model.sh   # or llama-3.2-3b
python -m eval.run_spider --tag qwen2.5-coder-7b    # results/spider/<tag>/
python -m eval.spider_official_cli --tag qwen2.5-coder-7b
python -m eval.spider_taxonomy && python -m eval.spider_plot
```

The Spider commands overwrite `results/spider/<tag>/` as well. `eval/spider_select.py` rebuilds
the subset list (it is committed, so this is only needed to check it).

## Repository layout

```text
t2sql/
  seed.py       deterministic demo database (schema, business-rule docs and the v3 views)
  db.py         read-only SQLite access, schema rendering, validation
  llm.py        client for any OpenAI-compatible endpoint (llama.cpp, Ollama, vLLM)
  pipeline.py   prompts (v1, v2, v3), SQL generation with self-correction, answer, number check
  evaluate.py   execution-accuracy comparison of two query results
  spider.py     Spider schema prompt, read-only access, wrapper around the official scorer
  app.py        FastAPI: POST /ask, GET /schema, GET /health; optional API key, concurrency cap
  __main__.py   command line: python -m t2sql "question"
eval/
  questions.jsonl   100 questions with gold SQL (45 dev, 15 in batch 1, 40 in batch 2)
  run_eval.py       runs (or rescores) the benchmark for one prompt version -> results/<version>/
  compare.py        paired comparison of runs, exact McNemar test -> results/comparisons.json
  variance.py       spread of repeated runs -> results/qwen2.5-coder-7b/variance_v2.json
  plot.py           v1 and v2 on the first 60 questions (docs/images/accuracy_v1_v2.png)
  plot_runs.py      every run per question split (docs/images/accuracy_by_split.png)
  spider_select.py  fixed, stratified 200-question Spider subset -> spider_subset.json
  run_spider.py     Spider run: first attempt, retries, empty-result repair, three scoring rules
  spider_official_cli.py  the official Spider command-line evaluation on the same predictions
  spider_taxonomy.py      rule-based error categories + hand labels (spider_taxonomy_manual.csv)
  spider_plot.py    Spider figures
  rounding_check.py 2- vs 6-decimal comparison of every saved verdict -> results/rounding_check/
  stats.py          Wilson, stratified normal and stratified Bayesian intervals
results/v1, v2, v3/ Llama 3.2 3B runs, every question with the model's SQL; v2/failures.csv
results/v1_batch2, v2_batch2/  v1 and v2 on held-out batch 2
results/qwen2.5-coder-7b/      three shuffled v2 runs, v3, variance_v2.json
results/comparisons.json       paired comparisons of the runs
results/spider/     Spider runs per model, official CLI output, error taxonomy
results/rounding_check/  effect of db.execute's 2-decimal rounding on every verdict
docs/            SPIDER.md (Spider analysis), BENCHMARK.md, MATCHING.md, V2_FAILURES.md
scripts/serve_model.sh       pinned model download and llama-server in Docker
scripts/download_spider.sh   Spider 1.0 and the official scorer, checked against SHA-256
tests/              unit tests (see Validation)
```

## Limitations

- 100 questions on one schema is a sanity benchmark, not a leaderboard. The 95% Wilson
  interval of one run is 56.6–82.3% for Llama v2 on the 45 dev questions and 39.8–69.3% for
  Llama v3 on the 40 batch-2 questions, the only ones held out for v3 (`final_ex_wilson95` in
  each `summary.json`). Of the paired comparisons on all 100 questions
  (`results/comparisons.json`), only Qwen against Llama and Qwen v3 against its first v2 run are
  below p = 0.05. Against the other two v2 runs Qwen v3 gives p = 0.11, and on batch 2 it shows
  no gain against any v2 run, so a gain from v3 on new questions is not shown.
- The questions were written by someone who knows the schema, and the same person wrote the
  prompts. Real users ask vaguer questions. Batch 1 is held out for v1 and v2 only: its v2
  failures (h01, h08, h10, h12, h14, h15) are among those the v3 views were designed against.
  Batch 2 was written after the v3 views were proposed, though before v3 was built or any model
  saw the questions.
- Four held-out questions (h03, h07, h09, h11) are variants of dev questions (another year or
  another grouping), and h03, the only batch-1 question v2 fixed, is dev q10 with a different
  year. Batch 1 is therefore not fully independent of the dev questions.
- Run-to-run variation was measured for Qwen2.5-Coder 7B with prompt v2 only (three runs).
  With prompt caching on, llama.cpp does not guarantee bit-identical output across runs or
  question orders, and every other run is a single run.
- **Spider subset.** 200 of the 1,034 dev questions (all 20 dev databases), one run at
  temperature 0. The intervals cover question sampling only, not run-to-run variation.
- **Spider is public and old (2018)**, so both models have probably seen its questions or
  close copies during training; Qwen2.5-Coder's training data includes text-to-SQL material.
  The scores show what the loop does with these models, not how they would do on a private
  schema; the demo-database benchmark above is the better guide for that.
- **Not a leaderboard setting.** Zero-shot with three example rows per table (the
  `CREATE TABLE` plus example rows format of Rajkumar et al., 2022) and a rule to return only the
  requested columns; not comparable with schema-only zero-shot or fine-tuned leaderboard results.
- **Spider gold queries contain errors** (see the taxonomy). They count some right answers as
  wrong (8 hand-checked failures per model), and on `flight_2` they count empty answers as right
  whatever the query (empty-vs-empty credits 7 Llama and 10 Qwen answers). Leaving the
  empty-gold questions out moves the weighted scores by 0.1 points (70.5% and 90.3%).
- **The HTTP API is a demo, not a hardened service.** Any caller that reaches `/ask` can read
  every table through the SQL the model writes; there are no users and no per-table
  permissions. By default it has no authentication: `T2SQL_API_KEY` adds a single shared key
  (compared in constant time, sent in plain text unless a TLS proxy is in front). There is no
  rate limit. The handlers are synchronous, and a question makes up to four model calls of up to
  300 s each (the model client's timeout), so `T2SQL_MAX_CONCURRENT` (default 2) caps the
  questions answered at once and turns the rest away with 429.
- The model weights are downloaded from Hugging Face by the script and are not part of this
  repository.

## Data sources and licences

- **Spider 1.0** (dev split and databases): T. Yu, R. Zhang, K. Yang, M. Yasunaga, D. Wang,
  Z. Li, J. Ma, I. Li, Q. Yao, S. Roman, Z. Zhang and D. Radev, *Spider: A Large-Scale
  Human-Labeled Dataset for Complex and Cross-Domain Semantic Parsing and Text-to-SQL Task*,
  EMNLP 2018. Licence CC BY-SA 4.0. Downloaded from the link on
  <https://yale-lily.github.io/spider> by `scripts/download_spider.sh`; not stored in this
  repository. The files under `results/spider/` quote Spider questions and gold queries and are
  therefore shared under CC BY-SA 4.0 as well.
- **Prompt format**: N. Rajkumar, R. Li and D. Bahdanau, *Evaluating the Text-to-SQL
  Capabilities of Large Language Models*, arXiv:2204.00498, 2022.
- **Official Spider evaluation** ([taoyds/test-suite-sql-eval](https://github.com/taoyds/test-suite-sql-eval),
  Apache-2.0; R. Zhong, T. Yu and D. Klein, *Semantic Evaluation for Text-to-SQL with Distilled
  Test Suites*, EMNLP 2020): downloaded at a pinned commit, imported at run time, not copied
  into this repository.
- **Models**: Llama 3.2 3B Instruct (Meta, Llama 3.2 Community License), GGUF from
  bartowski/Llama-3.2-3B-Instruct-GGUF; Qwen2.5-Coder 7B Instruct (Qwen team, Apache-2.0), GGUF
  from Qwen/Qwen2.5-Coder-7B-Instruct-GGUF. Both pinned to a commit and SHA-256 in
  `scripts/serve_model.sh`.
- **llama.cpp** (MIT), Docker image `ghcr.io/ggml-org/llama.cpp` pinned by digest.

## Licence

MIT, see [LICENSE](LICENSE). Spider data and the official evaluation code keep their own
licences, listed above.
