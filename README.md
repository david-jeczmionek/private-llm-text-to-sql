# private-llm-text-to-sql

[![CI](https://github.com/david-jeczmionek/private-llm-text-to-sql/actions/workflows/ci.yml/badge.svg)](https://github.com/david-jeczmionek/private-llm-text-to-sql/actions/workflows/ci.yml)

Ask a company database questions in plain English: a small open-weight model (Llama 3.2 3B,
4-bit) running on a CPU writes the SQL, the query runs on a locked-down read-only connection,
and the model explains the result in one to three sentences. On a 60-question benchmark for a
demo wholesaler database it reaches 71.1% execution accuracy on the 45 dev questions and 60.0%
on 15 held-out ones (prompt v2), in about 5 seconds per question. On a fixed 200-question subset
of the public Spider 1.0 dev set the same loop scores 70.4% (Llama 3.2 3B) and 90.4%
(Qwen2.5-Coder 7B) with the official execution match, weighted to the dev mix.

Execution accuracy (EX) means that the model's query returns the same answer as the gold query.
No question, schema or result leaves the machine.

![Execution accuracy by category and overall, prompt v1 vs v2](docs/images/accuracy_v1_v2.png)

*Left: dev accuracy per question category. Right: overall; v2 helps on the dev questions and does not move the held-out score.*

**Demo database benchmark.** Llama 3.2 3B Instruct, Q4_K_M (2.0 GB), llama.cpp in Docker on an
Apple M3 Pro, 8 CPU threads, no GPU, temperature 0. 60 questions: 45
**dev** questions used for the error analysis and 15 **held-out** questions written afterwards.
Per-question output is in [`results/v1/`](results/v1/) and [`results/v2/`](results/v2/).

| | v1: initial prompt | v2: after error analysis |
|---|---|---|
| Execution accuracy, dev (45) | 64.4% | 71.1% |
| Execution accuracy, held-out (15) | 60.0% | 60.0% |
| First attempt, all 60 | 60.0% | 66.7% |
| Strict (no extra columns), all 60 | 45.0% | 50.0% |
| Some attempt produced a query that runs | 93.3% | 93.3% |
| One-row results (not all NULL) whose answer states the value correctly | 16 of 20 | 21 of 23 |
| Answers with a number not found in the result (flagged) | 0 of 56 | 2 of 56 |
| SQL time per question, median / p90 | 2.7 s / 7.0 s | 2.9 s / 7.7 s |
| Question to answer, median | 4.9 s | 4.9 s |

**Spider 1.0 dev, 200-question subset** (20 databases, 50 questions per official hardness
level), CPU only, 4 threads, temperature 0, 4-bit GGUF models. Full analysis in
[docs/SPIDER.md](docs/SPIDER.md); raw output in [`results/spider/`](results/spider/).

| | Llama 3.2 3B | Qwen2.5-Coder 7B |
|---|---|---|
| **Official execution match, final** (weighted to the dev mix, 95% interval) | **70.4%** (64.1–75.2) | **90.4%** (86.8–92.3) |
| Official execution match, first attempt (weighted) | 66.4% | 87.3% |
| Final, correct of 50: easy / medium / hard / extra | 43 / 40 / 30 / 16 | 49 / 50 / 41 / 31 |
| Final, plain mean over the 200 questions | 64.5% | 85.5% |
| Repo matcher, final (weighted) | 73.5% | 91.4% |
| Repo matcher strict, final (weighted) | 72.0% | 88.9% |
| Official exact set match (official CLI, plain mean; see [below](docs/SPIDER.md#three-ways-to-score-the-same-query)) | 21.5% | 50.5% |
| Query runs: first attempt / final | 88.0% / 95.5% | 93.5% / 99.0% |
| Self-correction from database errors: questions fixed (official match) | 7 | 8 |
| Empty-result repair: triggered / changed the outcome | 16 / 0 | 14 / 0 |
| SQL time per question, median / p90 | 3.3 s / 11.3 s | 10.3 s / 37.7 s |
| Wall time for the 200 questions | 20 min | 58 min |

"First attempt" is the first query the model wrote; "final" is after up to three attempts and
the empty-result repair round. "Weighted to the dev mix" re-weights the four hardness levels to
their share of the full dev set (248 / 446 / 174 / 166 of 1,034 questions), so it estimates
accuracy on all of Spider dev. Its interval is Bayesian (a Jeffreys posterior per hardness level;
details in [docs/SPIDER.md](docs/SPIDER.md)).

![Spider execution accuracy by hardness, Llama 3.2 3B vs Qwen2.5-Coder 7B](docs/images/spider_by_hardness.png)

*Correct answers by official hardness level; the gap between the models grows with hardness.*

## What the numbers say

- **A 3B model on a CPU gets about two thirds of business questions right, in about 5 seconds.**
  Aggregations, group-bys, rankings and follow-up questions mostly work. Joins on the raw
  tables, durations and multi-step questions often fail.
- **Self-correction from database errors rarely helps.** 93% of questions get a query that
  runs. Most wrong answers come from queries that run but compute the wrong thing, which no
  database error can catch. Feeding errors back fixed 2 questions in v1 and 1 in v2.
- **Prompt rules fixed what they were written for, and little else.** v2 adds four rules, each
  aimed at one failure class from the v1 dev run. It fixed 3 dev questions and broke none. On the
  held-out questions it fixed 1 and broke 1, so on these 15 questions there is no evidence of a
  gain. The model often ignores the rules: with "never subtract date strings" in the prompt,
  held-out h14 still computes `resolved_at - opened_at`.
- **Fixes in code hold.** In v1 the answer step told the user "No matching data was found" for 4
  results that had a value (for example, 1 discontinued product). v2 answers empty results in
  code, without the model, and shows one-row results as `column: value`. All 23 non-empty one-row
  answers now give a value instead of "no data"; two of them mis-copy a digit (next point). An
  answer counts as stating the value only if it shows one of the row's numbers at the precision it
  is written with ("EUR 9.7 million" for 9,737,370.3).
- **The number check catches copying errors.** Two v2 answers mis-copied a digit: EUR
  3,049,224.43 became 2,049,224.43, and 1,287,656.87 became 1,288,656.87. Both were flagged. v1
  made no such error on these two questions, so the one-row format may cost some copying accuracy.

**Where v2 still fails:** 19 of 60 questions, in seven classes (the largest: the `sales_lines`
view used where the raw tables are needed, 5 questions; date arithmetic without `julianday`, 4).
Table with examples in [docs/V2_FAILURES.md](docs/V2_FAILURES.md); one row per question in
[`results/v2/failures.csv`](results/v2/failures.csv).

The next step is to move this knowledge out of the prompt and into the schema, which a small
model cannot ignore: a view of orders with `status` and `days_to_ship`, and a tickets view with
`hours_to_resolve`. After that, compare a 7–8B model on the same benchmark. Both are a change to
`seed.py` or `MODEL` followed by a rerun of the evaluation.


Spider findings (details, counts and caveats in [docs/SPIDER.md](docs/SPIDER.md)):

- **The 7B code model is far better on these schemas: 90% against 70%.** The gap grows with
  hardness: on extra-hard questions Qwen gets 31 of 50 and Llama 16.
- **Self-correction helps a little.** Feeding the database error back fixed 7 (Llama) and 8
  (Qwen) questions. Every fix followed a "no such column" or "ambiguous column name" error. The
  remaining failures are queries that run and compute the wrong thing.
- **The empty-result repair round changed no outcome** (triggered 16 and 14 times), and the
  official match credits any empty prediction when the gold answer is empty too (12 of the 200
  questions, mostly on `flight_2`). Leaving them out gives 70.5% and 90.3% weighted.
- **The scoring rule changes the numbers by 1 to 3 points, not the conclusions.** The repo
  matcher is the most lenient; the official exact set match (21.5% and 50.5%) mostly measures
  parser failures and query structure, not answers.
- **Part of the remaining error is in the gold queries.** Hand-checking found 8 wrong or
  ambiguous gold queries among the failures of each model; for Llama (26 of 71 failures read)
  that is a lower bound.
- **Latency.** The 7B model is about three times slower per question on the same 4 threads;
  both runs shared the machine with other jobs, so treat the timings as rough.

## Method

```text
question ──► Llama writes SQLite ──► validate ──► run read-only ──► result table ──► Llama explains
                 ▲  (schema + business       │ error                         │
                 │   rules in the prompt)    ▼                               ▼
                 └──── database error fed back (up to 3 attempts)   numbers checked against the result
```

1. **Schema in the prompt.** The live schema is read from SQLite and rendered compactly, with
   business rules in the column comments ("revenue excludes cancelled and returned orders",
   "days to ship = julianday(shipped_date) - julianday(order_date)"). A view, `sales_lines`,
   has the revenue logic built in, so most business questions need no joins.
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
3. Only a single `SELECT` / `WITH` statement is accepted (semicolons inside string literals
   are fine).
4. A progress handler stops queries after 5 s, no string or blob may grow past 1 MB
   (`SQLITE_LIMIT_LENGTH`, so `randomblob(500000000)` fails instead of allocating 500 MB), and
   results are capped at 200 rows.

[`tests/test_db.py`](tests/test_db.py) checks each layer on its own: a write with the authorizer
off, a `DELETE` hidden inside a CTE (stopped by the authorizer), a second statement, an endless
recursive query, a 500 MB blob and the row cap.

### The demo database and the benchmark

The demo database is *Trailhead Outfitters*, a fictional European outdoor-gear wholesaler built
by [`t2sql/seed.py`](t2sql/seed.py) with a fixed seed (tables, row counts and design in
[docs/BENCHMARK.md](docs/BENCHMARK.md)).
[`eval/questions.jsonl`](eval/questions.jsonl): 60 questions with gold SQL. 45 **dev** questions
in 9 categories were written first. 15 **held-out** questions (`h01` to `h15`, in 8 of the 9
categories, no follow-up) were written after the v1 error analysis and are used only to score. Categories and examples are in
[docs/BENCHMARK.md](docs/BENCHMARK.md).

**Matching rule** ([`t2sql/evaluate.py`](t2sql/evaluate.py)). Both queries run on the same
database and their results are compared as a multiset of rows; column names, column order and
row order are ignored, and numbers are compared at the coarser of the two printed precisions
(41.5 and 41.47 agree, 15.01 and 14.97 do not). Counts must match exactly, and text is compared
case-insensitively ('Berlin' and 'berlin' agree). The model may return
extra columns; the strict score allows none. `db.execute` rounds floats to 2 decimals before
the comparison; `make rounding-check` shows that 6 decimals change no verdict. Full rule and
rounding check in [docs/MATCHING.md](docs/MATCHING.md).

None of the four worked examples in the prompt is a benchmark question, but dev q38 ("Average
satisfaction score by ticket priority") differs from the fourth ("by ticket category") by one
word.

### Spider run

The Spider subset (50 questions per hardness level, drawn with `random.Random(2018)`), the
prompt (`CREATE TABLE` statements plus three example rows per table, no few-shot examples), the
four read-only layers applied to every Spider query, the three scoring rules and the error
taxonomy are described in [docs/SPIDER.md](docs/SPIDER.md).

## Validation

`make test` runs the unit tests with no model and no Spider download (one skips unless the
official Spider scorer is downloaded); the Spider code runs on a tiny fixture database. They cover:

- **Read-only guarantees** ([`tests/test_db.py`](tests/test_db.py)): writes, a `DELETE` hidden in
  a CTE, `PRAGMA`, a second statement, an endless recursive query, a 500 MB blob, the row cap,
  2-decimal rounding.
- **Matching rule** ([`tests/test_evaluate.py`](tests/test_evaluate.py)): printed-precision
  tolerance, exact counts, extra columns, case-insensitive text, row pairing against trying every
  pairing.
- **Pipeline logic** ([`tests/test_pipeline.py`](tests/test_pipeline.py)): self-correction, empty
  results answered in code, the number check and its exemptions.
- **Gold queries** ([`tests/test_gold.py`](tests/test_gold.py)): every gold query runs and
  returns rows on the seeded database, and gives the gold rows recorded in `results/v1` and
  `results/v2`.
- **Spider code** ([`tests/test_spider.py`](tests/test_spider.py)): prompt, repair round,
  sampling, intervals, taxonomy rules.
- **HTTP API** ([`tests/test_app.py`](tests/test_app.py)): routes, request limits, 422 when no
  query runs, 503 when the model server does not answer.
- **Makefile** ([`tests/test_makefile.py`](tests/test_makefile.py)): the Spider loop stops at the
  first failed model run and stops its server, so no report is built from partial results.

Beyond the unit tests: `make rescore` recomputes every score in `results/` from the saved
queries and reproduces every file unchanged (checked on a fresh clone). The official Spider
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
make rescore-benchmark         # recomputes the 60-question scores from the saved queries
make venv-dev && make lint     # optional: ruff check and format check
git status --short             # empty: every file under results/ and docs/images/ is reproduced
```

### Reproducing the results

| Result | Command | Time | Needs |
|---|---|---|---|
| Unit tests | `make test` | seconds | nothing |
| 60-question tables and figure, from saved queries | `make rescore-benchmark` | seconds | nothing |
| Spider tables, official scorer, taxonomy, figures, from saved queries | `make venv-spider && make spider-data && make rescore` | under a minute plus the download | 206 MB Spider download |
| Rounding check | `make rounding-check` | up to a few minutes | Spider data (`make spider-data`) |
| 60-question benchmark, new model run (v1 and v2) | `make benchmark` | about 5 min per prompt (60 questions at about 5 s) | Docker, 2.0 GB model |
| Spider run, both models | `make spider` | 20 min (Llama 3.2 3B) and 58 min (Qwen2.5-Coder 7B) | Docker, 2.0 GB and 4.7 GB models, Spider data |
| Everything | `make all` | about 1.5 hours | all of the above |

`make rescore` re-executes the saved queries, so it checks the scoring code against the committed
`records.jsonl` files. A new model run gives new records: llama.cpp does not guarantee
bit-identical output (see Limitations), so expect scores within the sampling interval, not equal.
Times for the model runs come from `wall_seconds` in `results/spider/*/summary.json` and from the
median question time in `results/v2/summary.json`.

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

### Run the evaluations step by step

```bash
python -m eval.run_eval --prompt v1 --hardware "your machine"   # results/v1/
python -m eval.run_eval --prompt v2 --hardware "your machine"   # results/v2/
python -m eval.plot                                             # docs/images/accuracy_v1_v2.png
```

Note that these overwrite the committed `results/v1` and `results/v2`; work in a copy of the
repository if you want to keep the originals.

```bash
make venv-spider                                    # nltk, sqlparse, gdown
make spider-data                                    # Spider 1.0 and the official scorer, into ~/data/private-llm-text-to-sql/ (override with SPIDER_DATA)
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
  seed.py       deterministic demo database (schema + business-rule docs in one place)
  db.py         read-only SQLite access, schema rendering, validation
  llm.py        client for any OpenAI-compatible endpoint (llama.cpp, Ollama, vLLM)
  pipeline.py   prompts (v1, v2), SQL generation with self-correction, answer, number check
  evaluate.py   execution-accuracy comparison of two query results
  spider.py     Spider schema prompt, read-only access, wrapper around the official scorer
  app.py        FastAPI: POST /ask, GET /schema, GET /health
  __main__.py   command line: python -m t2sql "question"
eval/
  questions.jsonl   60 questions with gold SQL (45 dev, 15 held-out)
  run_eval.py       runs (or rescores) the benchmark for one prompt version, writes results/<version>/
  plot.py           compares the versions (docs/images/accuracy_v1_v2.png)
  spider_select.py  fixed, stratified 200-question Spider subset -> spider_subset.json
  run_spider.py     Spider run: first attempt, retries, empty-result repair, three scoring rules
  spider_official_cli.py  the official Spider command-line evaluation on the same predictions
  spider_taxonomy.py      rule-based error categories + hand labels (spider_taxonomy_manual.csv)
  spider_plot.py    Spider figures
  rounding_check.py 2- vs 6-decimal comparison of every saved verdict -> results/rounding_check/
  stats.py          Wilson, stratified normal and stratified Bayesian intervals
results/v1, v2/     the runs reported above, every question with the model's SQL; v2/failures.csv
results/spider/     Spider runs per model, official CLI output, error taxonomy
results/rounding_check/  effect of db.execute's 2-decimal rounding on every verdict
docs/            SPIDER.md (Spider analysis), BENCHMARK.md, MATCHING.md, V2_FAILURES.md
scripts/serve_model.sh       pinned model download and llama-server in Docker
scripts/download_spider.sh   Spider 1.0 and the official scorer, checked against SHA-256
tests/              unit tests (see Validation)
```

## Limitations

- 60 questions on one schema is a sanity benchmark, not a leaderboard. The 95% interval is
  roughly ±13 points on the dev score (n = 45) and ±22 points on the held-out score (n = 15).
  The v1-to-v2 dev change (3 fixed, 0 broken) is not statistically significant on its own
  (exact McNemar p = 0.25).
- The questions were written by someone who knows the schema. Real users ask vaguer questions.
- Four held-out questions (h03, h07, h09, h11) are variants of dev questions (another year or
  another grouping), and h03, the only held-out question v2 fixed, is dev q10 with a different
  year. The held-out score is therefore not fully independent of the dev questions.
- One run at temperature 0. With prompt caching on (as here) llama.cpp does not guarantee
  bit-identical output across runs or question orders; run-to-run variation was not measured.
- **Spider subset.** 200 of the 1,034 dev questions (all 20 dev databases), one run at
  temperature 0. The intervals cover question sampling only, not run-to-run variation.
- **Spider is public and old (2018)**, so both models have probably seen its questions or
  close copies during training; Qwen2.5-Coder's training data includes text-to-SQL material.
  The scores show what the loop does with these models, not how they would do on a private
  schema; the 60-question benchmark above is the better guide for that.
- **Not a leaderboard setting.** Zero-shot with three example rows per table (the
  `CREATE TABLE` plus example rows format of Rajkumar et al., 2022) and a rule to return only the
  requested columns; not comparable with schema-only zero-shot or fine-tuned leaderboard results.
- **Spider gold queries contain errors** (see the taxonomy). They count some right answers as
  wrong (8 hand-checked failures per model), and on `flight_2` they count empty answers as right
  whatever the query (empty-vs-empty credits 7 Llama and 10 Qwen answers). Leaving the
  empty-gold questions out moves the weighted scores by 0.1 points (70.5% and 90.3%).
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

MIT, see [LICENSE](LICENSE). Spider data and the official evaluation code keep their own licences, listed above.
