# private-llm-text-to-sql

Ask a company database questions in plain English. A small open-weight model (Llama 3.2 3B,
4-bit) running on your own CPU writes the SQL, the query runs on a locked-down read-only
connection, and the model explains the result in one to three sentences. No question, schema or
result leaves the machine.

The repository includes a 60-question benchmark with gold SQL and an evaluation script that
reports **execution accuracy**, i.e. whether the model's query returns the same answer as the
gold query. It is used here to measure the initial prompt (v1), analyse its errors, and test the
fixes (v2) on held-out questions. The same agent loop is also scored on a fixed 200-question
subset of the public Spider 1.0 dev set, with Llama 3.2 3B and Qwen2.5-Coder 7B, using both this
repository's matcher and the official Spider execution match
([section below](#spider-10-dev-the-same-agent-loop-on-a-public-benchmark)).

## Results

![Execution accuracy by category and overall, prompt v1 vs v2](docs/images/accuracy_v1_v2.png)

Llama 3.2 3B Instruct, Q4_K_M (2.0 GB), llama.cpp in Docker on an Apple M3 Pro, 8 CPU threads,
no GPU, temperature 0. 60 questions: 45 **dev** questions used for the error analysis and 15
**held-out** questions written afterwards. Full per-question output is in
[`results/v1`](results/v1/report.md) and [`results/v2`](results/v2/report.md).

| | v1: initial prompt | v2: after error analysis |
|---|---|---|
| Execution accuracy, dev (45) | 64.4 % | 71.1 % |
| Execution accuracy, held-out (15) | 60.0 % | 60.0 % |
| First attempt, all 60 | 60.0 % | 66.7 % |
| Strict (no extra columns), all 60 | 45.0 % | 50.0 % |
| Some attempt produced a query that runs | 93.3 % | 93.3 % |
| One-row results (not all NULL) whose answer states the value correctly | 16 of 20 | 21 of 23 |
| Answers with a number not found in the result (flagged) | 0 of 56 | 2 of 56 |
| SQL time per question, median / p90 | 2.7 s / 7.0 s | 2.9 s / 7.7 s |
| Question to answer, median | 4.9 s | 4.9 s |

**What the numbers say**

- **A 3B model on a CPU gets about two thirds of business questions right, in about 5 seconds.**
  Aggregations, group-bys, rankings and follow-up questions mostly work. Joins on the raw
  tables, durations and multi-step questions often fail.
- **Self-correction from database errors rarely helps.** 93 % of questions get a query that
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

**Where v2 still fails** (19 of 60, one row per question in
[`results/v2/failures.csv`](results/v2/failures.csv)):

| Failure | n | Example |
|---|---|---|
| Uses the `sales_lines` view where the raw tables are needed (order status, customers without sales) | 5 | counts customers with no order via `sales_lines`, so a customer whose only order was cancelled counts as never having ordered |
| Uses the raw tables where `sales_lines` is needed | 1 | averages the discount over all `order_items` lines, cancelled and returned ones included: 14.97 % against 15.01 % |
| Date arithmetic without `julianday` | 4 | `AVG(resolved_at - opened_at)`: SQLite subtracts the leading year digits, so the average is about 0 hours |
| Joins on the raw tables (self-join, wrong key) | 2 | joins on `e.account_manager_id`, a column that does not exist, and fails all three attempts |
| Wrong grain or formula | 2 | average order value as `AVG(revenue)` over order lines |
| Multi-step growth with window functions | 2 | `LAG()` over months when asked for a year-over-year figure |
| Adds or drops a filter | 3 | adds "this year" because a prompt example does; `status = 'shipped'` for shipped 2025 orders, which by now are all delivered (or returned) |

The next step is to move this knowledge out of the prompt and into the schema, which a small
model cannot ignore: a view of orders with `status` and `days_to_ship`, and a tickets view with
`hours_to_resolve`. After that, compare a 7–8B model on the same benchmark. Both are a change to
`seed.py` or `MODEL` followed by a rerun of the evaluation.


## Spider 1.0 dev: the same agent loop on a public benchmark

The 60 questions above are on one schema I wrote myself. To see how the agent loop does on
schemas the prompt was not written for, it was also run on a fixed 200-question subset of the
[Spider 1.0](https://yale-lily.github.io/spider) dev set (Yu et al., 2018): 20 databases, 50
questions per official hardness level. Same loop (up to 3 attempts with the database error fed
back), plus an optional repair round when the final query returns no rows. CPU only, 4 threads,
temperature 0, 4-bit GGUF models.

![Spider execution accuracy by hardness, Llama 3.2 3B vs Qwen2.5-Coder 7B](docs/images/spider_by_hardness.png)

| | Llama 3.2 3B | Qwen2.5-Coder 7B |
|---|---|---|
| **Official execution match, final** (weighted to the dev mix, 95 % CI) | **70.4 %** (64.1–75.2) | **90.4 %** (86.8–92.3) |
| Official execution match, first attempt (weighted) | 66.4 % | 87.3 % |
| Final, correct of 50: easy / medium / hard / extra | 43 / 40 / 30 / 16 | 49 / 50 / 41 / 31 |
| Final, plain mean over the 200 questions | 64.5 % | 85.5 % |
| Repo matcher, final (weighted) | 73.5 % | 91.4 % |
| Repo matcher strict, final (weighted) | 72.0 % | 88.9 % |
| Official exact set match (official CLI, plain mean; see [below](#three-ways-to-score-the-same-query)) | 21.5 % | 50.5 % |
| Query runs: first attempt / final | 88.0 % / 95.5 % | 93.5 % / 99.0 % |
| Self-correction from database errors: questions fixed (official match) | 7 | 8 |
| Empty-result repair: triggered / changed the outcome | 16 / 0 | 14 / 0 |
| SQL time per question, median / p90 | 3.3 s / 11.3 s | 10.3 s / 37.7 s |
| Wall time for the 200 questions | 20 min | 58 min |

"First attempt" is the first query the model wrote; "final" is after up to three attempts and
the empty-result repair round.

"Weighted to the dev mix" re-weights the four hardness levels to their share of the full dev
set (248 / 446 / 174 / 166 of 1,034 questions), so it estimates accuracy on all of Spider dev;
the plain mean over the 200 questions over-represents hard and extra-hard questions. The
intervals are 95 %: Wilson per level, and for the weighted figure a Jeffreys posterior per level
combined with draws for the dev questions that were not sampled (`stratified_bayes` in
[`eval/stats.py`](eval/stats.py)). The usual stratified normal approximation would give Qwen's
medium level (50 of 50) no uncertainty at all and an interval of 87.9–92.9 %. Raw output:
[`results/spider/`](results/spider/).

**What the numbers say**

- **The 7B code model is far better on these schemas: 90 % against 70 %.** The gap grows
  with hardness: on extra-hard questions (nested queries, set operations, several joins) Qwen
  gets 31 of 50 and Llama 16. Qwen answers 47 questions that Llama gets wrong; the reverse
  happens 5 times.
- **Self-correction helps a little.** Feeding the database error back fixed 7 (Llama) and 8
  (Qwen) questions, +4.0 and +3.1 points on the weighted score. A retry only runs after a
  database error, so it cannot change a query that already ran; its only possible effect is
  fixing a query that failed. Every fix followed a "no such column" or "ambiguous column name"
  error: Llama's 7 were all "no such column" (a column taken from the wrong table); Qwen's 8 were
  4 "ambiguous column name" (an unqualified column in a join), 3 "no such column" and 1 both. Two
  of Qwen's fixes (dev 237 and 238) pass only because both results are empty (see below); under
  the strict rule it fixed 6. After self-correction, 95.5 % and 99 % of final queries run. The
  remaining failures are queries that run and compute the wrong thing, which no database error
  reveals. This matches the finding on the 60-question benchmark above.
- **The empty-result repair round did nothing.** It was triggered 16 and 14 times. In 7 and 10
  of those the gold answer is empty too, all on the `flight_2` database. That database stores
  the airport codes in `flights` with a leading space (`' APG'`), and airport names and cities
  with a trailing one, so the gold filters and joins return nothing even though matching rows
  exist (11 flights leave APG). Under the official match any empty prediction then counts as
  correct, and a repair that found the rows would count as wrong. Where the gold answer is not
  empty, the model returned the same query in 6 of 9 cases (Llama) and 4 of 4 (Qwen), and
  Llama's other 3 repairs still returned nothing; over all triggered cases it returned the same
  query 12 of 16 and 14 of 14 times. The round changed no outcome under any scoring rule. It is
  off by default in the pipeline (`repair_empty=False`); `eval/run_spider.py` turns it on so
  both stages can be scored.
  Example: Qwen writes `'North Carolina'` where the database stores `'NorthCarolina'` and keeps
  it when asked to check the value, because no example row in the prompt contains that state.
- **Empty gold answers pass anything empty.** 12 of the 200 questions have an empty gold result
  (11 `flight_2`, 1 `world_1`). The official match credits Llama on 7 and Qwen on 10 of them,
  some for queries that would fail against a non-empty answer (Qwen's 236 to 238 return two
  columns where the gold returns one). Leaving them out gives 70.5 % and 90.3 % weighted, so the
  comparison does not change (`gold_empty` in each `summary.json`).
- **The scoring rule changes the numbers by 1 to 3 points, not the conclusions.** The repo
  matcher is the most lenient. Where it and the official match disagree (6 questions for Llama,
  3 for Qwen), the repo matcher accepts and the official match rejects; never the other way
  round.
- **Part of the remaining error is in the gold queries.** In the random hand-checked sample, 3 of
  20 Llama failures and 6 of 20 Qwen failures are questions whose gold query is wrong or where
  the question allows the model's reading (ties broken by `LIMIT 1`, a gold query comparing with
  lower-case `'english'` and returning nothing, "greater than any country in Europe" read as
  greater than the largest). Reading the other model's failures on those questions too brings
  both to 8 (of 71 and 29 failures). For the 7B model that is more than a quarter of its
  failures, so its failure rate (14.5 % of the subset, 9.6 % weighted) overstates how often it is
  really wrong. For Llama only 26 of 71 failures were read, so its 8 is a lower bound.
- **Latency.** The 7B model is about three times slower per question on the same 4 CPU threads.
  Both runs shared the machine with other jobs; the 7B run had the heavier load, so treat the
  timings as rough.

### Three ways to score the same query

| Rule | Columns | Values | Row order | Duplicates |
|---|---|---|---|---|
| Official execution match ([test-suite-sql-eval](https://github.com/taoyds/test-suite-sql-eval)) | same number, any order (not checked when both results are empty) | exact | only if the gold query has `ORDER BY` | `DISTINCT` is removed from both queries, then rows compared as a multiset |
| Repo matcher ([`t2sql/evaluate.py`](t2sql/evaluate.py)) | extra columns allowed, any order | numbers at the coarser printed precision, case-insensitive text | ignored | multiset |
| Repo matcher, strict | same number | as repo | ignored | multiset |

The 6 Llama disagreements: 3 queries with an extra column, 2 where the official scorer's
removal of `DISTINCT` makes the gold join return a name once per matching row while the
prediction's `IN` subquery returns it once (correct answers marked wrong), and 1 list sorted
descending when the gold sorts ascending (the official match checks order because the gold has
`ORDER BY`). The 3 Qwen disagreements are all extra columns.

The official scorer was run twice: once per question inside the runner
(`exec_eval.eval_exec_match`), and once with its own command-line evaluation on files of gold
and predicted queries ([`eval/spider_official_cli.py`](eval/spider_official_cli.py)). The CLI
prints only totals, which agree with the runner at every hardness level; the script also reruns
the official execution match per question on the exact strings the CLI reads, and it agrees with
the runner on every question for both models (`official_cli.json`).

The CLI also reports exact set match, which compares the parsed query structure rather than the
result: 21.5 % for Llama and 50.5 % for Qwen. Much of the gap is not structural. The official
parser cannot read 71 of Llama's and 63 of Qwen's final queries, mainly because of table aliases
without `AS` (`FROM singer s`), column aliases (`COUNT(*) AS n`) and `IN` lists of literal
values, and it scores them as empty queries. Of the queries that are execution-correct but fail
exact match, 36 of 87 (Llama) and 44 of 70 (Qwen) are such parse failures. The rest are
structurally different queries that return the same result (an `IN` subquery instead of a join,
`>=` instead of `> ... - 1`), which exact match also rejects. So execution match is the better
measure of whether the answer is right.

### Why the final query failed

Rule-based first pass over every failure ([`eval/spider_taxonomy.py`](eval/spider_taxonomy.py),
sqlglot parse of both queries, first structural difference wins), then a hand check of a seeded
random sample of 20 failures per model ([`eval/spider_taxonomy_manual.csv`](eval/spider_taxonomy_manual.csv),
`source = sample`). Where a hand check showed a wrong gold query, the other model's failure on
the same question was read as well, against that model's own prediction, together with the two
failures the rules could not place (`source = targeted`, 8 rows). The counts below use the hand
label where there is one and the rule label otherwise.

| Category | Llama 3.2 3B | Qwen2.5-Coder 7B | Example |
|---|---|---|---|
| schema linking | 12 | 3 | "What is Kyle's id?": Llama queries the `Likes` table with an invented id instead of `Highschooler` by name |
| join path | 14 | 4 | Qwen's Indiana branch of a `UNION` joins `Treatments`, dropping professionals with no treatments |
| aggregation/grouping | 5 | 2 | "highest rank of losers": both models write `MAX(loser_rank)`; rank 1 is the highest |
| filter/value | 2 | 3 | `'North Carolina'` where the database stores `'NorthCarolina'` |
| ordering/limit | 2 | 0 | `= (SELECT MAX(...))` returns the player once per match instead of `LIMIT 1` |
| nesting/set ops | 14 | 5 | record companies shared by orchestras founded before and after 2003: `OR` instead of `INTERSECT` |
| syntax/execution error | 9 | 2 | joins on `cars_data.MakeId`, a column that does not exist, in all three attempts |
| output shape | 5 | 2 | right program name plus the count column the question did not ask for |
| gold ambiguity | 8 | 8 | the gold query compares with `"english"` (lower case) and returns no rows |
| **failures (of 200)** | **71** | **29** | |

![Failure categories, Llama 3.2 3B vs Qwen2.5-Coder 7B](docs/images/spider_errors.png)

The rules agreed with the hand label on 21 of the 40 randomly sampled failures (10 of 20 for
Llama, 11 of 20 for Qwen). They are a rough first pass: they report the first structural
difference, so a query that selects the wrong column through an otherwise fine subquery is
called "join path" or "nesting" when the real mistake is schema linking, and they cannot see a
wrong gold query at all. The random sample covers 28 % of Llama's failures and 69 % of Qwen's
(26 of 71 and 22 of 29 with the targeted checks), so the two columns are not equally well
checked. 5 of Llama's and 2 of Qwen's failures have an empty gold result (`gold_empty`): 4 of
these 7 predictions are wrong on their own (dev 221, 222 and 228) and 3 are counted as gold
ambiguity. The per-row labels and reasons are in
[`results/spider/taxonomy.csv`](results/spider/taxonomy.csv).

### How the Spider run works

- **Subset** ([`eval/spider_select.py`](eval/spider_select.py), list of ids in
  [`eval/spider_subset.json`](eval/spider_subset.json)): hardness computed with the official
  `eval_hardness` on the gold SQL, then 50 questions drawn per level with `random.Random(2018)`.
- **Prompt** ([`t2sql/spider.py`](t2sql/spider.py)): the schema as `CREATE TABLE` statements with
  primary and foreign keys, three example rows per table (values cut at 40 characters, so the
  model can see how values are stored), and rules: one read-only `SELECT`, only the columns the
  question asks for, in the order asked. No few-shot examples.
- **Read-only, again.** Every query runs through the same four layers as the demo
  (`mode=ro&immutable=1`, authorizer, single statement, progress-handler timeout of 30 s), with
  the row cap raised to 100,000 so that large gold results compare in full. The Spider files are
  also made read-only on disk, because the official scorer's executor opens them read-write, and
  it only scores queries that already ran in the read-only layer.
- **Order of questions.** Sorted by database, so llama.cpp's prompt cache keeps the schema
  between consecutive questions. The latency figures are measured that way.

## How it works

```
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
4. A progress handler stops queries after 5 s and results are capped at 200 rows.

[`tests/test_db.py`](tests/test_db.py) checks each layer on its own: a write with the authorizer
off, a `DELETE` hidden inside a CTE (stopped by the authorizer), a second statement, an endless
recursive query and the row cap.

## The demo database

*Trailhead Outfitters*, a fictional European outdoor-gear wholesaler, generated by
[`t2sql/seed.py`](t2sql/seed.py) with a fixed seed and end date, so every run produces the same
data and the gold answers stay valid:

| Table | Rows | |
|---|---|---|
| `customers` | 260 | shops and resellers in 11 countries, 4 regions, 3 segments |
| `orders` | 7,170 | Jan 2024 to Nov 2026, with cancelled and returned orders |
| `order_items` | 15,748 | quantity, price, discount |
| `products` | 38 | 9 categories, list price and unit cost |
| `employees` | 17 | sales organisation with a reporting hierarchy |
| `support_tickets` | 528 | priority, resolution time, satisfaction score |
| `sales_lines` (view) | | one row per sold line with revenue, cost and gross margin |

The data has realistic structure to make questions non-trivial: seasonality by category (tents in
summer, skis in winter), Black Friday discounts, price increases in March 2025 and 2026,
heavy-tailed customer sizes and slower shipping to Norway, Spain and Italy.

## The benchmark

[`eval/questions.jsonl`](eval/questions.jsonl): 60 questions with gold SQL. 45 **dev** questions
in 9 categories were written first. 15 **held-out** questions (`h01` to `h15`, in 8 of the 9
categories, no follow-up) were written after the v1 error analysis and are used only to score.

| Category (dev) | n | Example |
|---|---|---|
| aggregate | 8 | What was the average order value in 2025, i.e. revenue per order? |
| group_by | 6 | Number of orders by sales channel in 2025, counting every status |
| ranking | 6 | Which 3 product categories have the lowest gross margin %? |
| time_series | 4 | Revenue by quarter in 2025 |
| business_rule | 5 | What was the value of cancelled orders in 2025, at the price after discount? |
| join | 5 | List the account managers who report to the Regional Sales Manager for the Nordics |
| tickets | 4 | What percentage of resolved tickets were resolved within 24 hours? |
| multi_step | 4 | How many customers placed an order in 2025 but none in 2026? |
| follow_up | 3 | "And in 2025?" after "Revenue by region in 2026" |

**Matching rule** ([`t2sql/evaluate.py`](t2sql/evaluate.py)). Both queries run on the same
database and their results are compared as a multiset of rows. Column names, column order and
row order are ignored. Numbers are compared at the coarser of the two printed precisions: with d
the smaller number of decimals, they match when they differ by at most half a unit in the d-th
decimal (and never by more than max(0.051, 0.01 % of the value)). So `ROUND(x, 1)` and
`ROUND(x, 2)` of the same x agree (41.5 and 41.47), a total rounded to whole euros agrees with
the exact one, but 15.01 and 14.97 do not. A value with a trailing zero (15.10 is stored as 15.1)
is read at the coarser precision. Counts must match exactly. Gold queries return only the
columns the question asks for (for "top 5 products", the product names), and the model may
return extra columns, such as the revenue next to each product. The strict score, which allows
no extra columns, is reported as well.

None of the four worked examples in the prompt is a benchmark question, but dev q38 ("Average
satisfaction score by ticket priority") differs from the fourth ("by ticket category") by one
word.

## Quick start

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m t2sql.seed                 # builds data/company.db
python -m pytest -q                  # 68 tests, no model needed (Spider code runs on a tiny fixture DB)
```

Serve the model (downloads the 2.0 GB GGUF once, checks its SHA-256, starts llama.cpp's
`llama-server` in Docker on `127.0.0.1:8081`):

```bash
./scripts/serve_model.sh
```

Any OpenAI-compatible server works (Ollama, vLLM, a native `llama-server` build); point
`LLM_URL` and `MODEL` at it.

Ask a question:

```bash
python -m t2sql "Which 5 customers have generated the most revenue overall?"
```

Run the API:

```bash
uvicorn t2sql.app:app --port 8000
curl -s localhost:8000/ask -H 'Content-Type: application/json' \
     -d '{"question": "Revenue by region in 2026"}'
```

Run the evaluation (writes `results/<prompt>/summary.json`, `records.jsonl` and `report.md`),
then compare the prompt versions:

```bash
python -m eval.run_eval --prompt v1 --hardware "your machine"
python -m eval.run_eval --prompt v2 --hardware "your machine"
python -m eval.plot
```

`make benchmark` does the same in one step (seed, serve the model, both runs, figure, stop the
container). `make rescore` recomputes every score in `results/` from the saved queries without a
model (the Spider part needs `requirements-spider.txt` and `./scripts/download_spider.sh` first);
on a fresh clone it reproduces every file under `results/` and `docs/images/` unchanged.

Run the Spider evaluation (downloads Spider 1.0 and the official scorer, about 206 MB plus 884
MB unpacked, into `~/data/private-llm-text-to-sql/`, outside the repository):

```bash
pip install -r requirements-spider.txt
./scripts/download_spider.sh                # uses $PYTHON (default: python) for gdown
MODEL_NAME=qwen2.5-coder-7b THREADS=4 CPUS=4 ./scripts/serve_model.sh   # or llama-3.2-3b
python -m eval.run_spider --tag qwen2.5-coder-7b       # results/spider/<tag>/
python -m eval.spider_official_cli --tag qwen2.5-coder-7b
python -m eval.spider_taxonomy && python -m eval.spider_plot
```

`make spider` runs all of it for both models, and `make all` runs the tests, the benchmark and
Spider. `eval/spider_select.py` rebuilds the subset list (it is committed, so this is only needed
to check it).

## Layout

```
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
  stats.py          Wilson, stratified normal and stratified Bayesian intervals
results/v1, v2/     the runs reported above, every question with the model's SQL; v2/failures.csv
results/spider/     Spider runs per model, official CLI output, error taxonomy
scripts/serve_model.sh       pinned model download and llama-server in Docker
scripts/download_spider.sh   Spider 1.0 and the official scorer, checked against SHA-256
tests/              68 tests: read-only guarantees, matching rule, pipeline logic, gold queries,
                    Spider prompt, repair round, sampling, intervals, taxonomy rules
```

## Limitations

- 60 questions on one schema is a sanity benchmark, not a leaderboard. The 95 % interval is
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
  empty-gold questions out moves the weighted scores by 0.1 points (70.5 % and 90.3 %).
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

## License

MIT for the code in this repository (see [LICENSE](LICENSE)). Spider data and the official
evaluation code keep their own licences, listed above.
