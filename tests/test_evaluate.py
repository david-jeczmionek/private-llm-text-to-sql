from t2sql.evaluate import results_match, values_equal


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
    assert values_equal(9737370.3, 9737370.0)          # rounded to whole euros
    assert not values_equal(9737370.3, 9700000.0)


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
