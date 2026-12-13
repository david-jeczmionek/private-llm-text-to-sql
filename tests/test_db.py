"""The read-only guarantees do not depend on the model behaving."""
import pytest

from t2sql import db


def run(sql):
    return db.run_query(db.validate(sql))


def test_select_works():
    assert run("SELECT COUNT(*) FROM customers")["rows"] == [[260]]


@pytest.mark.parametrize("sql", [
    "DELETE FROM customers",
    "UPDATE products SET list_price = 0",
    "DROP TABLE orders",
    "INSERT INTO customers (customer_id) VALUES (999)",
    "PRAGMA table_info(orders)",
    "ATTACH DATABASE 'x.db' AS x",
])
def test_non_select_rejected(sql):
    with pytest.raises(db.QueryError):
        run(sql)


def test_second_statement_rejected():
    with pytest.raises(db.QueryError, match="single SQL statement"):
        db.validate("SELECT 1; DELETE FROM customers")


def test_semicolon_inside_literal_allowed():
    assert run("SELECT 'a;b'")["rows"] == [["a;b"]]


def test_write_inside_cte_denied_by_authorizer():
    with pytest.raises(db.QueryError):
        run("WITH x AS (SELECT 1) DELETE FROM customers")


def test_results_capped():
    r = run("SELECT order_id FROM orders")
    assert len(r["rows"]) == db.MAX_ROWS and r["truncated"]


def test_schema_prompt_has_business_rules():
    text = db.schema_prompt()
    assert "VIEW sales_lines" in text and "revenue excludes cancelled and returned" in text
