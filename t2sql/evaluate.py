"""Execution accuracy: does the model's query return the same answer as the gold query?

Both queries run on the same database. They match when they return the same rows, compared as a
multiset (row order is ignored unless the question is marked "ordered"). Column names and column
order are ignored. By default the model may return extra columns (a count next to a total, say):
every gold column must be found among the predicted columns. strict=True requires the same
number of columns.

Numbers are compared at the coarser of the two printed precisions, so ROUND(x, 1) and
ROUND(x, 2) of the same x agree but two different values at the same precision do not. Let d be
the smaller number of decimals of the two values (from their shortest repr; a whole-number float
such as 15.0 counts as 0 decimals). They match when |gold - pred| <= 0.5 * 10**-d, plus 1e-9 *
|gold| for float noise, and never by more than max(ABS_TOL, REL_TOL * |gold|). The cap keeps a
whole-number value from absorbing up to 0.5 of difference on a small number (15.0 vs 14.6).
Examples: 41.47 vs 41.5 match (41.47 rounds to 41.5), 15.01 vs 14.97 do not, 9737370.3 vs
9737370.0 match (whole euros), and 0.04 vs 0.0 match (0.04 rounds to 0). A value whose last
decimal is 0 (15.10 is stored as 15.1) is read at the coarser precision. Integers (counts) must
match exactly: when either value is an integer, the other must equal it (2598 and 2598.0 match,
2 and 2.04 do not).

Unordered rows match when each gold row can be paired with a different predicted row equal to it.
Equality under a tolerance is not transitive, so the first pairing found can fail where another
succeeds (gold 15.0 and 15.04 against 15.04 and 15.05); when the quick pairing fails, a
bipartite matching decides. Text is compared case-insensitively, after stripping surrounding
whitespace ('Berlin' and 'berlin ' agree); NULL matches only NULL.

A truncated result (db.execute stopped at its row cap: 200 rows on the demo database, 100,000 in
the Spider runs) is never a match, on either side: the rows past the cap are unknown, so the two
answers cannot be compared in full.

Rounding before the comparison: db.execute rounds every float in a result to 2 decimals (the
gold query's and the model's), so results_match sees 2-decimal values and a difference below
0.005 is invisible to it. results/rounding_check compares this with 6 decimals.
"""

import math
from collections import Counter
from decimal import Decimal
from itertools import islice

ABS_TOL = 0.051
REL_TOL = 1e-4
FLOAT_NOISE = 1e-9


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def decimals(v: float) -> int:
    """Decimals in the shortest repr of v: 41.47 -> 2, 15.0 -> 0, 1.5e-05 -> 6."""
    return max(0, -Decimal(repr(float(v))).normalize().as_tuple().exponent)


def values_equal(gold: object, pred: object) -> bool:
    """Compare two cell values: numbers within a rounding-aware tolerance, text case-insensitively."""
    if gold is None or pred is None:
        return gold is None and pred is None
    if _num(gold) and _num(pred):
        if isinstance(gold, int) or isinstance(pred, int):
            return gold == pred
        if not (math.isfinite(gold) and math.isfinite(pred)):
            return gold == pred
        d = min(decimals(gold), decimals(pred))
        tol = min(
            max(ABS_TOL, REL_TOL * abs(gold)), 0.5 * 10**-d + FLOAT_NOISE * max(1.0, abs(gold))
        )
        return abs(gold - pred) <= tol
    if _num(gold) != _num(pred):
        return False
    return str(gold).strip().lower() == str(pred).strip().lower()


def _key(v):
    """Sort key that orders mixed values deterministically."""
    if v is None:
        return (0, 0.0, "")
    if _num(v):
        return (1, float(v), "")
    return (2, 0.0, str(v).strip().lower())


def _column_compatible(gold_col: list, pred_col: list) -> bool:
    """Whether the two columns hold the same multiset of values (a necessary condition for a
    column mapping). Pairing the sorted values is the quick check; under tolerance it can fail
    where another pairing works, so a failure falls back to the full row pairing."""
    g, p = sorted(gold_col, key=_key), sorted(pred_col, key=_key)
    if all(values_equal(a, b) for a, b in zip(g, p, strict=False)):
        return True
    gold_rows, pred_rows = [(v,) for v in gold_col], [(v,) for v in pred_col]
    return _perfect_pairing(_candidates(gold_rows, pred_rows), len(pred_rows))


def _row_key(r):
    return tuple(_key(v) for v in r)


def _greedy_pairing(gold_rows: list[tuple], pred_rows: list[tuple]) -> bool:
    """Pairs each gold row, in sorted order, with the first unused predicted row equal to it. A
    pairing it finds is valid; it can miss one, because equality under tolerance is not
    transitive (gold 15.0 and 15.04 against 15.04 and 15.05: 15.0 takes 15.04, and 15.04 does not
    match 15.05)."""
    unused = sorted(pred_rows, key=_row_key)
    for g in sorted(gold_rows, key=_row_key):
        for i, p in enumerate(unused):
            if all(values_equal(a, b) for a, b in zip(g, p, strict=False)):
                del unused[i]
                break
        else:
            return False
    return True


def _exact_part(row: tuple) -> tuple:
    """What two rows must share exactly to be equal: the text and NULLs (numbers have a
    tolerance, so they are left out)."""
    return tuple(("number",) if _num(v) else _key(v) for v in row)


def _candidates(gold_rows: list[tuple], pred_rows: list[tuple]) -> list[list[int]]:
    """For every gold row, the indices of the predicted rows equal to it. Only rows with the same
    text and NULLs are compared, and, within those, only rows whose first number is close enough
    (no two numbers match when they differ by more than max(ABS_TOL, REL_TOL * |gold|))."""
    buckets: dict[tuple, list[int]] = {}
    for j, p in enumerate(pred_rows):
        buckets.setdefault(_exact_part(p), []).append(j)
    out = []
    for g in gold_rows:
        same = buckets.get(_exact_part(g), [])  # numbers in the same columns as g
        n = next((i for i, v in enumerate(g) if _num(v)), None)
        if n is not None and math.isfinite(g[n]):
            width = max(ABS_TOL, REL_TOL * abs(g[n])) * (1 + 1e-6)
            same = [j for j in same if abs(pred_rows[j][n] - g[n]) <= width]
        out.append(
            [
                j
                for j in same
                if all(values_equal(a, b) for a, b in zip(g, pred_rows[j], strict=False))
            ]
        )
    return out


def _perfect_pairing(candidates: list[list[int]], n_pred: int) -> bool:
    """Whether every gold row can be paired with a different predicted row it is equal to
    (bipartite matching by augmenting paths, Kuhn's algorithm, written without recursion)."""
    owner = [-1] * n_pred  # owner[j]: the gold row paired with predicted row j
    partner = [-1] * len(candidates)  # partner[i]: the predicted row paired with gold row i
    for start in range(len(candidates)):
        reached_from: dict[int, int] = {}  # predicted row -> the gold row that reached it
        stack, free = [(start, iter(candidates[start]))], -1
        while stack and free < 0:
            i, todo = stack[-1]
            for j in todo:
                if j not in reached_from:
                    reached_from[j] = i
                    if owner[j] < 0:
                        free = j
                    else:
                        stack.append((owner[j], iter(candidates[owner[j]])))
                    break
            else:
                stack.pop()
        if free < 0:
            return False
        j = free
        while j >= 0:  # move every pair on the path from `start` to the free row
            i = reached_from[j]
            owner[j], partner[i], j = i, j, partner[i]
    return True


def _rows_equal(gold_rows: list[tuple], pred_rows: list[tuple], ordered: bool) -> bool:
    if ordered:
        return all(
            all(values_equal(a, b) for a, b in zip(g, p, strict=False))
            for g, p in zip(gold_rows, pred_rows, strict=False)
        )
    if _greedy_pairing(gold_rows, pred_rows):
        return True
    return _perfect_pairing(_candidates(gold_rows, pred_rows), len(pred_rows))


# The most column assignments results_match tries before it gives up (no match). Predicted
# columns with the same values count once, and so do gold columns with the same values, so only
# a wide result with many different but interchangeable columns gets near the cap; every result
# in the committed runs is scored the same with it (`make rescore`).
MAX_COLUMN_MAPPINGS = 1000


def _column_mappings(gold_cols: list[tuple], pred_cols: list[tuple], candidates: list[list[int]]):
    """Ways to let every gold column stand for a different predicted column it is compatible
    with, as tuples of predicted column indices, at most MAX_COLUMN_MAPPINGS of them.

    Two predicted columns with the same values give the same projection, so only the first of
    them is used (as often as there are copies). Swapping the predicted columns of two gold
    columns with the same values gives an equivalent projection, so those are tried in one
    order only. The most constrained gold columns are assigned first."""
    first: dict[tuple, int] = {}
    rep = [first.setdefault(c, j) for j, c in enumerate(pred_cols)]
    room = Counter(rep)
    choices = [sorted({rep[j] for j in c}) for c in candidates]
    order = sorted(range(len(gold_cols)), key=lambda i: len(choices[i]))
    twin: dict[int, int] = {}  # gold column -> the one before it in `order` with the same values
    last: dict[tuple, int] = {}
    for i in order:
        if gold_cols[i] in last:
            twin[i] = last[gold_cols[i]]
        last[gold_cols[i]] = i
    mapping = [-1] * len(gold_cols)
    steps = [100 * MAX_COLUMN_MAPPINGS]  # dead ends count too

    def search(depth: int):
        steps[0] -= 1
        if steps[0] < 0:
            return
        if depth == len(order):
            yield tuple(mapping)
            return
        i = order[depth]
        low = mapping[twin[i]] if i in twin else -1
        for r in choices[i]:
            if r >= low and room[r]:
                room[r] -= 1
                mapping[i] = r
                yield from search(depth + 1)
                room[r] += 1
        mapping[i] = -1

    return islice(search(0), MAX_COLUMN_MAPPINGS)


def results_match(gold: dict, pred: dict, ordered: bool = False, strict: bool = False) -> bool:
    """gold/pred: {"columns": [...], "rows": [[...], ...], "truncated": bool} as returned by
    db.run_query. A truncated result on either side never matches."""
    if gold.get("truncated") or pred.get("truncated"):
        return False
    g_rows, p_rows = gold["rows"], pred["rows"]
    n_gold, n_pred = len(gold["columns"]), len(pred["columns"])
    if len(g_rows) != len(p_rows) or n_pred < n_gold or (strict and n_pred != n_gold):
        return False
    if not g_rows:
        return True
    # Which predicted columns could stand in for each gold column (same multiset of values)?
    gold_cols = [tuple(r[i] for r in g_rows) for i in range(n_gold)]
    pred_cols = [tuple(r[j] for r in p_rows) for j in range(n_pred)]
    candidates = [
        [j for j in range(n_pred) if _column_compatible(list(g), list(pred_cols[j]))]
        for g in gold_cols
    ]
    if any(not c for c in candidates) or not _perfect_pairing(candidates, n_pred):
        return False
    gold_t = [tuple(r) for r in g_rows]
    for mapping in _column_mappings(gold_cols, pred_cols, candidates):
        projected = [tuple(r[j] for j in mapping) for r in p_rows]
        if _rows_equal(gold_t, projected, ordered):
            return True
    return False
