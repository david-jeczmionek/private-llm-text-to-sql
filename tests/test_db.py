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
    old = db.FLOAT_DECIMALS
    try:
        db.FLOAT_DECIMALS = 6
        assert db.execute(conn, "SELECT 1.23456789")["rows"] == [[1.234568]]
    finally:
        db.FLOAT_DECIMALS = old
