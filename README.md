# private-llm-text-to-sql

Ask a company database questions in plain English. A small open-weight model (Llama 3.2 3B,
4-bit) running on your own CPU writes the SQL, the query runs on a locked-down read-only
connection, and the model explains the result in one to three sentences. No question, schema or
result leaves the machine.

The repository includes a 60-question benchmark with gold SQL and an evaluation script that
reports **execution accuracy**, i.e. whether the model's query returns the same answer as the
gold query. It is used here to measure the original prompt, analyse its errors, and test the fixes
on held-out questions.

## Results

![Execution accuracy by category and overall, prompt v1 vs v2](docs/images/accuracy_v1_v2.png)

Llama 3.2 3B Instruct, Q4_K_M (2.0 GB), llama.cpp in Docker on an Apple M3 Pro, 8 CPU threads,
no GPU, temperature 0. 60 questions: 45 **dev** questions used for the error analysis and 15
**held-out** questions written afterwards. Full per-question output is in
[`results/v1`](results/v1/report.md) and [`results/v2`](results/v2/report.md).

| | v1: prompt as deployed | v2: after error analysis |
|---|---|---|
| Execution accuracy, dev (45) | 64.4 % | 73.3 % |
| Execution accuracy, held-out (15) | 60.0 % | 60.0 % |
| First attempt, all 60 | 60.0 % | 68.3 % |
| Strict (no extra columns), all 60 | 45.0 % | 51.7 % |
| Some attempt produced a query that runs | 93.3 % | 93.3 % |
| Non-empty one-row answers that state the value | 16 of 20 | 23 of 23 |
| Answers with a number not found in the result (flagged) | 0 of 56 | 2 of 56 |
| SQL time per question, median / p90 | 2.7 s / 7.0 s | 2.9 s / 7.7 s |
| Question to answer, median | 4.9 s | 4.9 s |

**What the numbers say**

- **A 3B model on a CPU gets about two thirds of business questions right, in about 5 seconds.**
  Aggregations, group-bys, rankings and follow-up questions mostly work. Joins on the raw
  tables, durations and multi-step questions mostly fail.
- **Self-correction from database errors rarely helps.** 93 % of questions get a query that
  runs. Most wrong answers come from queries that run but compute the wrong thing, which no
  database error can catch. Feeding errors back fixed 2 questions in v1 and 1 in v2.
- **Prompt rules fixed what they were written for, and little else.** v2 adds four rules, each
  aimed at one failure class from the v1 dev run. It fixed 4 dev questions and broke none. On the
  held-out questions it fixed 1 and broke 1, so on these 15 questions there is no evidence of a
  gain. The model often ignores the rules: with "never subtract date strings" in the prompt,
  held-out h14 still computes `resolved_at - opened_at`.
- **Fixes in code hold.** In v1 the answer step told the user "No matching data was found" for 4
  results that had a value (for example, 1 discontinued product). v2 answers empty results in
  code, without the model, and shows one-row results as `column: value`. Every non-empty one-row
  answer now states the value.
- **The number check catches copying errors.** Two v2 answers mis-copied a digit: EUR
  3,049,224.43 became 2,049,224.43, and 1,287,656.87 became 1,288,656.87. Both were flagged. v1
  made no such error on these two questions, so the one-row format may cost some copying accuracy.

**Where v2 still fails** (18 of 60):

| Failure | n | Example |
|---|---|---|
| Uses the `sales_lines` view where the raw tables are needed (order status, customers without sales) | 5 | counts customers with no order via `sales_lines`, so a customer whose only order was cancelled counts as never having ordered |
| Date arithmetic without `julianday` | 5 | `AVG(resolved_at - opened_at)`: SQLite subtracts the leading year digits, so the average is about 0 hours |
| Joins on the raw tables (self-join, wrong key) | 2 | joins on `e.account_manager_id`, a column that does not exist, and fails all three attempts |
| Wrong grain or formula | 2 | average order value as `AVG(revenue)` over order lines |
| Multi-step growth with window functions | 2 | `LAG()` over months when asked for a year-over-year figure |
| Adds or drops a filter | 2 | adds "this year" because a prompt example does |

The next step is to move this knowledge out of the prompt and into the schema, which a small
model cannot ignore: a view of orders with `status` and `days_to_ship`, and a tickets view with
`hours_to_resolve`. After that, compare a 7–8B model on the same benchmark. Both are a change to
`seed.py` or `MODEL` followed by a rerun of the evaluation.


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
4. **Number check.** Every number in the model's sentence is compared with the result and the
   computed facts. A figure that cannot be traced is flagged (`unverified_numbers`), so
   invented figures are flagged before anyone reads the answer.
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

[`tests/test_db.py`](tests/test_db.py) checks each of these, including a `DELETE` hidden inside a CTE.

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
in 9 categories were written first. 15 **held-out** questions (`h01` to `h15`, same categories) were
written after the v1 error analysis and are used only to score.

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
row order are ignored. Numbers match within max(0.051, 0.01 % of the value), so `ROUND(x, 1)`
and `ROUND(x, 2)` agree but a wrong filter does not. Counts must match exactly. Gold queries
return only the columns the question asks for (for "top 5 products", the product names), and
the model may return extra columns, such as the revenue next to each product. The strict score,
which allows no extra columns, is reported as well.

None of the four worked examples in the prompt is a benchmark question.

## Quick start

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m t2sql.seed                 # builds data/company.db
python -m pytest -q                  # 33 tests, no model needed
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

## Layout

```
t2sql/
  seed.py       deterministic demo database (schema + business-rule docs in one place)
  db.py         read-only SQLite access, schema rendering, validation
  llm.py        client for any OpenAI-compatible endpoint (llama.cpp, Ollama, vLLM)
  pipeline.py   prompts (v1, v2), SQL generation with self-correction, answer, number check
  evaluate.py   execution-accuracy comparison of two query results
  app.py        FastAPI: POST /ask, GET /schema, GET /health
eval/
  questions.jsonl   60 questions with gold SQL (45 dev, 15 held-out)
  run_eval.py       runs the benchmark for one prompt version, writes results/<version>/
  plot.py           compares the versions (docs/images/accuracy_v1_v2.png)
results/v1, v2/     the runs reported above, every question with the model's SQL
scripts/serve_model.sh
tests/              33 tests: read-only guarantees, matching rule, pipeline logic, gold queries
```

## Limitations

- 60 questions on one schema is a sanity benchmark, not a leaderboard. The 95 % interval is
  roughly ±13 points on the dev score (n = 45) and ±25 points on the held-out score (n = 15).
  The v1-to-v2 dev change (4 fixed, 0 broken) is not statistically significant on its own
  (exact McNemar p = 0.125).
- The questions were written by someone who knows the schema. Real users ask vaguer questions.
- One run at temperature 0. llama.cpp is deterministic for a fixed build and thread count, but
  scores can shift by a question or two on other hardware.
- The model weights (Llama 3.2, Meta's Llama 3.2 Community License) are downloaded from Hugging
  Face by the script and are not part of this repository.

## License

MIT for the code in this repository.
