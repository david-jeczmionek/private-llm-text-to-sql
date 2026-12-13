"""Execution accuracy: does the model's query return the same answer as the gold query?

Both queries run on the same database. They match when they return the same rows, compared as a
multiset (row order is ignored unless the question is marked "ordered"). Column names and column
order are ignored. By default the model may return extra columns (a count next to a total, say):
every gold column must be found among the predicted columns. strict=True requires the same
number of columns.

Numbers match within max(ABS_TOL, REL_TOL * |gold|), so ROUND(x, 1) and ROUND(x, 2) agree but a
wrong filter does not. Integers (counts) must match exactly.
"""
from itertools import permutations

ABS_TOL = 0.051
REL_TOL = 1e-4


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def values_equal(gold, pred) -> bool:
    if gold is None or pred is None:
        return gold is None and pred is None
    if _num(gold) and _num(pred):
        if isinstance(gold, int) and isinstance(pred, int):
            return gold == pred
        return abs(gold - pred) <= max(ABS_TOL, REL_TOL * abs(gold))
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
    return all(values_equal(a, b) for a, b in zip(g, p))


def _rows_equal(gold_rows: list[tuple], pred_rows: list[tuple], ordered: bool) -> bool:
    if ordered:
        return all(all(values_equal(a, b) for a, b in zip(g, p)) for g, p in zip(gold_rows, pred_rows))
    unused = sorted(pred_rows, key=lambda r: tuple(_key(v) for v in r))
    for g in sorted(gold_rows, key=lambda r: tuple(_key(v) for v in r)):
        for i, p in enumerate(unused):
            if all(values_equal(a, b) for a, b in zip(g, p)):
                del unused[i]
                break
        else:
            return False
    return True


def results_match(gold: dict, pred: dict, ordered: bool = False, strict: bool = False) -> bool:
    """gold/pred: {"columns": [...], "rows": [[...], ...]} as returned by db.run_query."""
    g_rows, p_rows = gold["rows"], pred["rows"]
    n_gold, n_pred = len(gold["columns"]), len(pred["columns"])
    if len(g_rows) != len(p_rows) or n_pred < n_gold or (strict and n_pred != n_gold):
        return False
    if not g_rows:
        return True
    # Which predicted columns could stand in for each gold column (same multiset of values)?
    candidates = [[j for j in range(n_pred)
                   if _column_compatible([r[i] for r in g_rows], [r[j] for r in p_rows])]
                  for i in range(n_gold)]
    if any(not c for c in candidates):
        return False
    gold_t = [tuple(r) for r in g_rows]
    for mapping in permutations(range(n_pred), n_gold):
        if all(mapping[i] in candidates[i] for i in range(n_gold)):
            projected = [tuple(r[j] for j in mapping) for r in p_rows]
            if _rows_equal(gold_t, projected, ordered):
                return True
    return False
