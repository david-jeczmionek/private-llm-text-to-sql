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

A truncated result (db.execute stopped at its row cap: 200 rows on the demo database, 100,000 in
the Spider runs) is never a match, on either side: the rows past the cap are unknown, so the two
answers cannot be compared in full.

Rounding before the comparison: db.execute rounds every float in a result to 2 decimals (the
gold query's and the model's), so results_match sees 2-decimal values and a difference below
0.005 is invisible to it. results/rounding_check compares this with 6 decimals.
"""

import math
from decimal import Decimal
from itertools import permutations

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
    g, p = sorted(gold_col, key=_key), sorted(pred_col, key=_key)
    return all(values_equal(a, b) for a, b in zip(g, p, strict=False))


def _rows_equal(gold_rows: list[tuple], pred_rows: list[tuple], ordered: bool) -> bool:
    if ordered:
        return all(
            all(values_equal(a, b) for a, b in zip(g, p, strict=False))
            for g, p in zip(gold_rows, pred_rows, strict=False)
        )
    unused = sorted(pred_rows, key=lambda r: tuple(_key(v) for v in r))
    for g in sorted(gold_rows, key=lambda r: tuple(_key(v) for v in r)):
        for i, p in enumerate(unused):
            if all(values_equal(a, b) for a, b in zip(g, p, strict=False)):
                del unused[i]
                break
        else:
            return False
    return True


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
    candidates = [
        [
            j
            for j in range(n_pred)
            if _column_compatible([r[i] for r in g_rows], [r[j] for r in p_rows])
        ]
        for i in range(n_gold)
    ]
    if any(not c for c in candidates):
        return False
    gold_t = [tuple(r) for r in g_rows]
    for mapping in permutations(range(n_pred), n_gold):
        if all(mapping[i] in candidates[i] for i in range(n_gold)):
            projected = [tuple(r[j] for j in mapping) for r in p_rows]
            if _rows_equal(gold_t, projected, ordered):
                return True
    return False
