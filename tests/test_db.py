"""The read-only guarantees do not depend on the model behaving."""

import sqlite3

import pytest

from t2sql import db


def run(sql):
    return db.run_query(db.validate(sql))


def test_select_works():
    assert run("SELECT COUNT(*) FROM customers")["rows"] == [[260]]


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM customers",
        "UPDATE products SET list_price = 0",
        "DROP TABLE orders",
        "INSERT INTO customers (customer_id) VALUES (999)",
        "PRAGMA table_info(orders)",
        "ATTACH DATABASE 'x.db' AS x",
    ],
)
def test_non_select_rejected(sql):
    with pytest.raises(db.QueryError):
        run(sql)


def test_second_statement_rejected():
    with pytest.raises(db.QueryError, match="single SQL statement"):
        db.validate("SELECT 1; DELETE FROM customers")


def test_semicolon_inside_literal_allowed():
    assert run("SELECT 'a;b'")["rows"] == [["a;b"]]


@pytest.mark.parametrize(
    "sql",
    [
        'SELECT 1 AS "a;b"',
        "SELECT 1 AS [a;b]",
        "SELECT 1 AS `a;b`",
        "SELECT 1 -- one; not two",
        "SELECT 1 /* ; */",
        "SELECT 1; -- trailing comment",
        "-- top customers; by revenue\nSELECT 1",
        "SELECT 'it''s; fine'  /* it's */",
    ],
)
def test_semicolon_inside_identifier_or_comment_allowed(sql):
    assert run(sql)["rows"][0][0] in (1, "it's; fine")


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT ';'; DELETE FROM customers",
        'SELECT 1 AS "a;b"; DELETE FROM customers',
        "SELECT 1 /* c */; SELECT 2",
        "SELECT 1 -- it's\n; DELETE FROM customers",  # the quote is inside the comment
        "SELECT '--'; DELETE FROM customers",  # the dashes are inside the string
        "SELECT [x]; SELECT 2",
    ],
)
def test_second_statement_after_quotes_or_comments_rejected(sql):
    with pytest.raises(db.QueryError, match="single SQL statement"):
        db.validate(sql)


def test_select_hidden_in_a_comment_does_not_count():
    with pytest.raises(db.QueryError, match="Only SELECT"):
        db.validate("/* SELECT */ DELETE FROM customers")


def test_write_inside_cte_denied_by_authorizer():
    with pytest.raises(db.QueryError, match="not authorized"):
        run("WITH x AS (SELECT 1) DELETE FROM customers")


def test_readonly_file_blocks_writes_without_the_authorizer():
    """Layer 1 on its own: even with the authorizer off, the engine refuses to write."""
    conn = db.connect_readonly(db.ensure_db(), authorizer=False)
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        conn.execute("DELETE FROM customers")
    conn.close()


def test_slow_query_is_stopped():
    conn = db.connect_readonly(db.ensure_db())
    endless = (
        "WITH RECURSIVE r(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM r) SELECT count(*) FROM r"
    )
    with pytest.raises(db.QueryError, match="longer than"):
        db.execute(conn, endless, timeout_s=0.2)
    conn.close()


def test_huge_values_are_refused_before_they_are_allocated():
    conn = db.connect_readonly(db.ensure_db())
    for sql in ("SELECT randomblob(500000000)", "SELECT length(zeroblob(2000000))"):
        with pytest.raises(db.QueryError, match="too big"):
            db.execute(conn, sql)
    assert db.execute(conn, f"SELECT length(randomblob({db.MAX_VALUE_BYTES}))")["rows"] == [
        [db.MAX_VALUE_BYTES]
    ]
    conn.close()


def test_results_capped():
    r = run("SELECT order_id FROM orders")
    assert len(r["rows"]) == db.MAX_ROWS and r["truncated"]


def test_schema_prompt_has_business_rules():
    text = db.schema_prompt()
    assert "VIEW sales_lines" in text and "revenue excludes cancelled and returned" in text


def test_pragma_denied_by_authorizer(tmp_path):
    conn = db.connect_readonly(db.ensure_db())
    with pytest.raises(db.QueryError, match="not authorized"):
        db.execute(conn, "PRAGMA table_info(customers)")
    conn.close()


def test_execute_rounds_floats_to_two_decimals():
    """results_match only ever sees 2-decimal floats; integers and text are untouched."""
    conn = sqlite3.connect(":memory:")
    out = db.execute(conn, "SELECT 1.23456, 2.0, 7, 'x', 0.004, 0.005, NULL")
    assert out["rows"] == [[1.23, 2.0, 7, "x", 0.0, 0.01, None]]
    raw = db.execute(conn, "SELECT 1.23456, 7", raw=True)
    assert raw["rows"] == [[1.23456, 7]] and db.rounded(raw)["rows"] == [[1.23, 7]]
    old = db.FLOAT_DECIMALS
    try:
        db.FLOAT_DECIMALS = 6
        assert db.execute(conn, "SELECT 1.23456789")["rows"] == [[1.234568]]
    finally:
        db.FLOAT_DECIMALS = old


def test_v3_views_only_in_the_v3_prompt_and_agree_with_the_tables():
    from t2sql import pipeline, seed

    for version in ("v1", "v2"):
        assert not any(f"VIEW {v}" in pipeline.sql_system(version) for v in seed.V3_VIEWS)
    v3 = pipeline.sql_system("v3")
    assert "VIEW order_overview" in v3 and "days_to_ship -- NULL if not shipped" in v3
    assert "VIEW ticket_overview" in v3 and pipeline.RULES_V2 in v3

    def one(sql):
        return run(sql)["rows"][0]

    assert one("SELECT COUNT(*) FROM order_overview") == one("SELECT COUNT(*) FROM orders")
    sold, revenue = one(
        "SELECT (SELECT SUM(order_value) FROM order_overview WHERE is_sold),"
        " (SELECT SUM(revenue) FROM sales_lines)"
    )
    assert abs(sold - revenue) < 0.01 * one("SELECT COUNT(*) FROM orders")[0]  # per-row rounding
    assert one(
        "SELECT COUNT(*) FROM order_overview v JOIN orders o USING (order_id)"
        " WHERE v.days_to_ship IS NOT julianday(o.shipped_date) - julianday(o.order_date)"
    ) == [0]
    assert one(
        "SELECT COUNT(*) FROM ticket_overview WHERE is_resolved != (hours_to_resolve IS NOT NULL)"
    ) == [0]
    assert one("SELECT COUNT(*) FROM ticket_overview") == one(
        "SELECT COUNT(*) FROM support_tickets"
    )
