# Matching rule and rounding

**Matching rule** ([`t2sql/evaluate.py`](../t2sql/evaluate.py)). Both queries run on the same
database and their results are compared as a multiset of rows. Column names, column order and
row order are ignored. Numbers are compared at the coarser of the two printed precisions: with d
the smaller number of decimals, they match when they differ by at most half a unit in the d-th
decimal (and never by more than max(0.051, 0.01% of the value)). So `ROUND(x, 1)` and
`ROUND(x, 2)` of the same x agree (41.5 and 41.47), a total rounded to whole euros agrees with
the exact one, but 15.01 and 14.97 do not. A value with a trailing zero (15.10 is stored as 15.1)
is read at the coarser precision, so a whole-number float also absorbs a small difference (0.04
and 0.0 agree). Counts must match exactly: when either value is an integer, the other must equal
it (2 and 2.04 do not agree). Text is compared case-insensitively after stripping surrounding
whitespace ('Berlin' and 'berlin ' agree), and NULL matches only NULL. Rows are paired one to
one: each gold row needs a different predicted row equal to it. Because equality under a
tolerance is not transitive, the first pairing found can fail where another works (gold 15.0
and 15.04 against 15.04 and 15.05: 15.0 matches both, 15.04 only 15.04), so a failed quick
pairing is rechecked with a bipartite matching (`tests/test_evaluate.py` compares it with trying
every pairing on random rows). Columns are matched the same way: each gold column needs a
different predicted column with the same values, and the column assignments are tried one by
one, with identical columns counted once and at most 1,000 assignments (`MAX_COLUMN_MAPPINGS`),
so a wide result cannot make the check run for hours. `tests/test_evaluate.py` compares it with
trying every column mapping on random results. Gold queries return only the
columns the question asks for (for "top 5 products", the product names), and the model may
return extra columns, such as the revenue next to each product. The strict score, which allows
no extra columns, is reported as well. A result cut off at the row cap (200 rows on the demo
database, 100,000 in the Spider runs) never matches, on either side, because the rows past the
cap are unknown.

**Rounding before the comparison.** `db.execute` rounds every float in a result to 2 decimals,
for the gold query and the model's query alike, so the matcher never sees a difference below
0.005. Re-running every saved query of every committed run with 6 decimals
([`results/rounding_check`](../results/rounding_check/summary.json), `make rounding-check`;
`make rounding-check-benchmark` redoes the benchmark part without the Spider data) changes no
gold result on the benchmark and the rows of 34 of the 700 answers of its 9 runs (the final
query of each question), and the rows of 9 Spider questions per model; every change is in the
third decimal or later, and no verdict changes, with the lenient or the strict matcher.
`tests/test_db.py` pins the 2-decimal rounding. The rounding is for scoring
only: `/ask` returns the rows as the database computed them (`raw=True`), and the answer step
writes its sentence, and checks its numbers, from the rows rounded the same way
(`tests/test_app.py`).
