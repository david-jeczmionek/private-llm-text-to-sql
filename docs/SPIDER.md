# Spider 1.0 dev: the same agent loop on a public benchmark

The 100-question benchmark in the [README](../README.md#results-on-the-demo-database) is on one
schema written for this repository. To see how the agent loop does on schemas the prompt was not
written for, it was also run on a fixed 200-question subset of the
[Spider 1.0](https://yale-lily.github.io/spider) dev set (Yu et al., 2018): 20 databases, 50
questions per official hardness level. Same loop (up to 3 attempts with the database error fed
back), plus an optional repair round when the final query returns no rows. CPU only, 4 threads,
temperature 0, 4-bit GGUF models.

![Spider execution accuracy by hardness, Llama 3.2 3B vs Qwen2.5-Coder 7B](images/spider_by_hardness.png)

| | Llama 3.2 3B | Qwen2.5-Coder 7B |
|---|---|---|
| **Official execution match, final** (weighted to the dev mix, 95% interval) | **70.4%** (64.1–75.2) | **90.4%** (86.8–92.3) |
| Official execution match, first attempt (weighted) | 66.4% | 87.3% |
| Final, correct of 50: easy / medium / hard / extra | 43 / 40 / 30 / 16 | 49 / 50 / 41 / 31 |
| Final, plain mean over the 200 questions | 64.5% | 85.5% |
| Repo matcher, final (weighted) | 73.5% | 91.4% |
| Repo matcher strict, final (weighted) | 72.0% | 88.9% |
| Official exact set match (official CLI, plain mean; see [below](#three-ways-to-score-the-same-query)) | 21.5% | 50.5% |
| Query runs: first attempt / final | 88.0% / 95.5% | 93.5% / 99.0% |
| Self-correction from database errors: questions fixed (official match) | 7 | 8 |
| Empty-result repair: triggered / changed the outcome | 16 / 0 | 14 / 0 |
| SQL time per question, median / p90 | 3.3 s / 11.3 s | 10.3 s / 37.7 s |
| Wall time for the 200 questions | 20 min | 58 min |

"First attempt" is the first query the model wrote; "final" is after up to three attempts and
the empty-result repair round.

"Weighted to the dev mix" re-weights the four hardness levels to their share of the full dev
set (248 / 446 / 174 / 166 of 1,034 questions), so it estimates accuracy on all of Spider dev;
the plain mean over the 200 questions over-represents hard and extra-hard questions. The
intervals are 95%: Wilson per level, and for the weighted figure a Jeffreys posterior per level
combined with draws for the dev questions that were not sampled (`stratified_bayes` in
[`eval/stats.py`](../eval/stats.py)). The usual stratified normal approximation would give Qwen's
medium level (50 of 50) no uncertainty at all and an interval of 87.9–92.9%. Raw output:
[`results/spider/`](../results/spider/).

**What the numbers say**

- **The 7B code model is far better on these schemas: 90% against 70%.** The gap grows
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
  the strict rule it fixed 6. After self-correction, 95.5% and 99% of final queries run. The
  remaining failures are queries that run and compute the wrong thing, which no database error
  reveals. This matches the finding on the demo-database benchmark (README, "What the numbers
  say").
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
  columns where the gold returns one). Leaving them out gives 70.5% and 90.3% weighted, so the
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
  failures, so its failure rate (14.5% of the subset, 9.6% weighted) overstates how often it is
  really wrong. For Llama only 26 of 71 failures were read, so its 8 is a lower bound.
- **Latency.** The 7B model is about three times slower per question on the same 4 CPU threads.
  Both runs shared the machine with other jobs; the 7B run had the heavier load, so treat the
  timings as rough.

## Three ways to score the same query

| Rule | Columns | Values | Row order | Duplicates |
|---|---|---|---|---|
| Official execution match ([test-suite-sql-eval](https://github.com/taoyds/test-suite-sql-eval)) | same number, any order (not checked when both results are empty) | exact | only if the gold query has `ORDER BY` | `DISTINCT` is removed from both queries, then rows compared as a multiset |
| Repo matcher ([`t2sql/evaluate.py`](../t2sql/evaluate.py)) | extra columns allowed, any order | numbers at the coarser printed precision, case-insensitive text | ignored | multiset |
| Repo matcher, strict | same number | as repo | ignored | multiset |

The 6 Llama disagreements: 3 queries with an extra column, 2 where the official scorer's
removal of `DISTINCT` makes the gold join return a name once per matching row while the
prediction's `IN` subquery returns it once (correct answers marked wrong), and 1 list sorted
descending when the gold sorts ascending (the official match checks order because the gold has
`ORDER BY`). The 3 Qwen disagreements are all extra columns.

The official scorer was run twice: once per question inside the runner
(`exec_eval.eval_exec_match`), and once with its own command-line evaluation on files of gold
and predicted queries ([`eval/spider_official_cli.py`](../eval/spider_official_cli.py)). The CLI
prints only totals, which agree with the runner at every hardness level; the script also reruns
the official execution match per question on the exact strings the CLI reads, and it agrees with
the runner on every question for both models (`official_cli.json`).

The CLI also reports exact set match, which compares the parsed query structure rather than the
result: 21.5% for Llama and 50.5% for Qwen. Much of the gap is not structural. The official
parser cannot read 71 of Llama's and 63 of Qwen's final queries, mainly because of table aliases
without `AS` (`FROM singer s`), column aliases (`COUNT(*) AS n`) and `IN` lists of literal
values, and it scores them as empty queries. Of the queries that are execution-correct but fail
exact match, 36 of 87 (Llama) and 44 of 70 (Qwen) are such parse failures. The rest are
structurally different queries that return the same result (an `IN` subquery instead of a join,
`>=` instead of `> ... - 1`), which exact match also rejects. So execution match is the better
measure of whether the answer is right.

## Why the final query failed

Rule-based first pass over every failure ([`eval/spider_taxonomy.py`](../eval/spider_taxonomy.py),
sqlglot parse of both queries, first structural difference wins), then a hand check of a seeded
random sample of 20 failures per model ([`eval/spider_taxonomy_manual.csv`](../eval/spider_taxonomy_manual.csv),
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

![Failure categories, Llama 3.2 3B vs Qwen2.5-Coder 7B](images/spider_errors.png)

The rules agreed with the hand label on 21 of the 40 randomly sampled failures (10 of 20 for
Llama, 11 of 20 for Qwen). They are a rough first pass: they report the first structural
difference, so a query that selects the wrong column through an otherwise fine subquery is
called "join path" or "nesting" when the real mistake is schema linking, and they cannot see a
wrong gold query at all. The random sample covers 28% of Llama's failures and 69% of Qwen's
(26 of 71 and 22 of 29 with the targeted checks), so the two columns are not equally well
checked. 5 of Llama's and 2 of Qwen's failures have an empty gold result (`gold_empty`): 4 of
these 7 predictions are wrong on their own (dev 221, 222 and 228) and 3 are counted as gold
ambiguity. The per-row labels and reasons are in
[`results/spider/taxonomy.csv`](../results/spider/taxonomy.csv).

## How the Spider run works

- **Subset** ([`eval/spider_select.py`](../eval/spider_select.py), list of ids in
  [`eval/spider_subset.json`](../eval/spider_subset.json)): hardness computed with the official
  `eval_hardness` on the gold SQL, then 50 questions drawn per level with `random.Random(2018)`.
- **Prompt** ([`t2sql/spider.py`](../t2sql/spider.py)): the schema as `CREATE TABLE` statements with
  primary and foreign keys, three example rows per table (values cut at 40 characters, so the
  model can see how values are stored), and rules: one read-only `SELECT`, only the columns the
  question asks for, in the order asked. No few-shot examples.
- **Read-only, again.** Every query runs through the same four layers as the demo
  (`mode=ro&immutable=1`, authorizer, single statement, progress-handler timeout of 30 s, 1 MB
  value cap), with
  the row cap raised to 100,000 so that large gold results compare in full. The Spider files are
  also made read-only on disk, because the official scorer's executor opens them read-write, and
  it only scores queries that already ran in the read-only layer.
- **Order of questions.** Sorted by database, so llama.cpp's prompt cache keeps the schema
  between consecutive questions. The latency figures are measured that way.

## Does the 2-decimal rounding change any verdict?

`db.execute` rounds every float in a result to 2 decimals, for the gold query and the model's
query alike, before the repo matcher compares them. The official match is not affected: it runs
its own executor. [`eval/rounding_check`](../eval/rounding_check.py) reruns every saved query with
6 decimals and compares the repo-matcher verdicts, lenient and strict
([`results/rounding_check/summary.json`](../results/rounding_check/summary.json)). On the Spider
subset 9 questions per model return a different gold or predicted result at 6 decimals (rows
differ in the third decimal or later), and no verdict changes for either model, at any of the
three stages. On the 9 committed benchmark runs (700 answers) no gold result differs, 34 of the
model's answers do, and no verdict changes either.

