import itertools
import random
import time

import pytest

from t2sql import evaluate
from t2sql.evaluate import _greedy_pairing, _rows_equal, decimals, results_match, values_equal


def res(cols, rows):
    return {"columns": cols, "rows": rows}


def test_column_names_and_row_order_ignored():
    gold = res(["region", "rev"], [["A", 10.0], ["B", 20.0]])
    pred = res(["r", "revenue_eur"], [["B", 20.0], ["A", 10.0]])
    assert results_match(gold, pred)


def test_column_order_ignored():
    gold = res(["region", "rev"], [["A", 10.0], ["B", 20.0]])
    pred = res(["rev", "region"], [[20.0, "B"], [10.0, "A"]])
    assert results_match(gold, pred)


def test_extra_columns_allowed_unless_strict():
    gold = res(["product"], [["Tent"], ["Boot"]])
    pred = res(["product", "revenue"], [["Tent", 5.0], ["Boot", 3.0]])
    assert results_match(gold, pred)
    assert not results_match(gold, pred, strict=True)


def test_rounding_tolerated_but_wrong_numbers_not():
    gold = res(["pct"], [[12.3]])
    assert results_match(gold, res(["p"], [[12.34]]))
    assert not results_match(gold, res(["p"], [[12.5]]))
    assert values_equal(9737370.3, 9737370.0)  # rounded to whole euros
    assert not values_equal(9737370.3, 9700000.0)


@pytest.mark.parametrize(
    "gold, pred, equal",
    [
        (15.01, 14.97, False),  # benchmark q29: a wrong filter 0.04 away at the same precision
        (15.0, 14.6, False),  # a whole-number float does not absorb up to 0.5
        (12.3, 12.34, True),  # ROUND(x, 1) vs ROUND(x, 2) of the same x
        (12.3, 12.5, False),
        (41.47, 41.5, True),
        (41.45, 41.4, True),  # 41.45 can round down to 41.4
        (41.47, 41.48, False),  # same precision: must be equal
        (9737370.3, 9737370.0, True),  # rounded to whole euros
        (9737370.3, 9737000.0, False),
        (2598, 2598.0, True),
        (2, 2.04, False),  # an integer (a count) must match exactly, whichever side it is on
        (2.04, 2, False),
        (0.04, 0.0, True),  # 0.0 counts as 0 decimals and 0.04 rounds to 0
    ],
)
def test_values_compared_at_the_coarser_printed_precision(gold, pred, equal):
    assert values_equal(gold, pred) is equal


def test_decimals_from_shortest_repr():
    assert [decimals(v) for v in (41.47, 15.0, 1500.0, 1.5e-05, 7)] == [2, 0, 0, 6, 0]


def test_counts_must_be_exact():
    assert not results_match(res(["n"], [[8]]), res(["n"], [[9]]))


def test_missing_row_or_value_fails():
    gold = res(["c"], [["A"], ["B"], ["C"]])
    assert not results_match(gold, res(["c"], [["A"], ["B"]]))
    assert not results_match(gold, res(["c"], [["A"], ["B"], ["D"]]))


def test_ordered_questions_check_order():
    gold = res(["c"], [["A"], ["B"]])
    swapped = res(["c"], [["B"], ["A"]])
    assert results_match(gold, swapped)
    assert not results_match(gold, swapped, ordered=True)


def test_text_vs_number_not_equal():
    assert not values_equal("2025", 2025)


def test_text_matching_is_case_insensitive_and_trimmed():
    cols = ["name"]
    gold = {"columns": cols, "rows": [["Nordics"]]}
    assert results_match(gold, {"columns": cols, "rows": [["  NORDICS "]]})
    assert not results_match(gold, {"columns": cols, "rows": [["Benelux"]]})


def test_truncated_results_never_match():
    # Only the first rows up to the cap were fetched; the rest could differ.
    rows = [[i] for i in range(3)]
    full, cut = res(["n"], rows), dict(res(["n"], rows), truncated=True)
    assert results_match(full, dict(full, truncated=False))
    assert not results_match(cut, cut)
    assert not results_match(full, cut)
    assert not results_match(cut, full)


def test_rows_are_paired_optimally_not_greedily():
    # 15.0 matches both predicted values, 15.04 only 15.04: taking the first match for 15.0
    # leaves 15.04 with 15.05, which it does not match; the other pairing works.
    gold = res(["x"], [[15.0], [15.04]])
    assert results_match(gold, res(["x"], [[15.04], [15.05]]))
    assert not results_match(gold, res(["x"], [[15.05], [15.05]]))
    assert not _greedy_pairing([(15.0,), (15.04,)], [(15.04,), (15.05,)])


def test_row_pairing_agrees_with_trying_every_pairing():
    rng = random.Random(7)
    values = [15.0, 15.04, 15.05, 14.96, 15.1, 15, "a", "A ", None, 14.95, 15.06]
    for _ in range(3000):
        n, k = rng.randint(1, 5), rng.randint(1, 2)
        gold = [tuple(rng.choice(values) for _ in range(k)) for _ in range(n)]
        pred = [tuple(rng.choice(values) for _ in range(k)) for _ in range(n)]
        brute = any(
            all(all(map(values_equal, g, p)) for g, p in zip(gold, order, strict=True))
            for order in itertools.permutations(pred)
        )
        assert _rows_equal(gold, pred, ordered=False) == brute, (gold, pred)
        if k == 1:
            assert results_match(res(["x"], gold), res(["x"], pred)) == brute, (gold, pred)


def every_column_mapping(gold: dict, pred: dict, ordered: bool) -> bool:
    """The rule without shortcuts: try every injective column mapping."""
    if len(gold["rows"]) != len(pred["rows"]) or len(pred["columns"]) < len(gold["columns"]):
        return False
    g = [tuple(r) for r in gold["rows"]]
    return any(
        _rows_equal(g, [tuple(r[j] for j in m) for r in pred["rows"]], ordered)
        for m in itertools.permutations(range(len(pred["columns"])), len(gold["columns"]))
    )


def test_column_mapping_agrees_with_trying_every_mapping():
    rng = random.Random(11)
    values = [1, 2, 15.0, 15.04, 15.05, "a", None]
    for _ in range(3000):
        n, kg = rng.randint(1, 4), rng.randint(1, 3)
        kp = kg + rng.randint(0, 2)
        gold = res(list("abc")[:kg], [[rng.choice(values) for _ in range(kg)] for _ in range(n)])
        pred = res(list("vwxyz")[:kp], [[rng.choice(values) for _ in range(kp)] for _ in range(n)])
        for ordered in (False, True):
            want = every_column_mapping(gold, pred, ordered)
            assert results_match(gold, pred, ordered=ordered) == want, (gold, pred, ordered)


def test_wide_results_are_matched_in_bounded_time(monkeypatch):
    rows = [[r * 10 + c for c in range(12)] for r in range(3)]
    shuffled = [list(reversed(r)) for r in rows]
    started = time.monotonic()
    assert results_match(res(list("abcdefghijkl"), rows), res(list("mnopqrstuvwx"), shuffled))
    # 12 interchangeable columns: every column holds a permutation of the same four values, so
    # every gold column is compatible with every predicted one (12! mappings) and none matches.
    perms = list(itertools.permutations(range(4)))
    gold = [[p[r] for p in perms[:12]] for r in range(4)]
    pred = [[p[r] for p in perms[12:24]] for r in range(4)]
    tried = []
    rows_equal = evaluate._rows_equal
    monkeypatch.setattr(evaluate, "_rows_equal", lambda *a: tried.append(1) or rows_equal(*a))
    assert not results_match(res(list("abcdefghijkl"), gold), res(list("mnopqrstuvwx"), pred))
    assert len(tried) <= evaluate.MAX_COLUMN_MAPPINGS
    assert time.monotonic() - started < 5
