"""Read-only SQLite access for "ask the database" mode.

Defence in depth for LLM-written SQL:
  1. the file is opened read-only and immutable (mode=ro&immutable=1), with PRAGMA query_only;
  2. an authorizer lets the engine read and run functions, and nothing else
     (no writes, ATTACH, PRAGMA, schema changes, ...);
  3. only a single SELECT/WITH statement is accepted;
  4. a progress handler aborts queries after a time budget, no string or blob may grow past
     MAX_VALUE_BYTES (SQLITE_LIMIT_LENGTH: `randomblob(500000000)` would otherwise allocate
     500 MB), and results are capped.

The same four layers protect any SQLite file (connect_readonly + execute), which is how the
Spider benchmark databases are queried as well.
"""

import os
import re
import sqlite3
import threading
import time
import urllib.parse
from pathlib import Path

from . import seed

DB_PATH = os.environ.get(
    "DB_PATH",
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "company.db"),
)
MAX_ROWS = 200
# Longest string or blob a query may build, far above any stored value: the scores of every
# committed run are unchanged with the cap (`make rescore`).
MAX_VALUE_BYTES = 1_000_000
TIMEOUT_S = 5.0
# Scoring compares floats at this many decimals: execute() and run_query() round every float
# they return unless raw=True, for the model's query and the gold query alike. /ask returns the
# raw values to the user; the model's answer step sees them rounded (rounded()). Set
# T2SQL_FLOAT_DECIMALS=6 to measure how much the rounding matters (results/rounding_check).
FLOAT_DECIMALS = int(os.environ.get("T2SQL_FLOAT_DECIMALS", "2"))

_ALLOWED = {
    sqlite3.SQLITE_SELECT,
    sqlite3.SQLITE_READ,
    sqlite3.SQLITE_FUNCTION,
    sqlite3.SQLITE_RECURSIVE,
}
_local = threading.local()
_schema_cache: list[dict] | None = None
_date_range: tuple[str, str] = ("", "")


class QueryError(Exception):
    """The SQL was rejected by validation, the authorizer, the time budget or the engine."""


def _authorizer(action, *_):
    return sqlite3.SQLITE_OK if action in _ALLOWED else sqlite3.SQLITE_DENY


def ensure_db() -> str:
    """Builds the demo database on first use."""
    if not os.path.exists(DB_PATH):
        seed.build(Path(DB_PATH), seed.END)
    return DB_PATH


def connect_readonly(path: str | os.PathLike, authorizer: bool = True) -> sqlite3.Connection:
    """Read-only, immutable connection to any SQLite file (layers 1 and 2).

    authorizer=False is for trusted code that reads the schema; model SQL always runs with it.
    Text that is not valid UTF-8 (a few Spider databases have Latin-1 bytes) is decoded with
    replacement characters instead of failing the whole query.
    """
    conn = sqlite3.connect(f"file:{urllib.parse.quote(str(path))}?mode=ro&immutable=1", uri=True)
    conn.text_factory = lambda b: b.decode("utf-8", errors="replace")
    conn.execute("PRAGMA query_only = ON")
    conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_VALUE_BYTES)
    if authorizer:
        conn.set_authorizer(_authorizer)
    return conn


def _open() -> sqlite3.Connection:
    ensure_db()
    return connect_readonly(DB_PATH, authorizer=False)


def _query_conn() -> sqlite3.Connection:
    """One locked-down connection per worker thread."""
    conn = getattr(_local, "conn", None)
    if conn is None:
        conn = _open()
        conn.set_authorizer(_authorizer)
        _local.conn = conn
    return conn


def schema() -> list[dict]:
    """Tables and views with their real columns and types, plus business-rule docs. Cached."""
    global _schema_cache, _date_range
    if _schema_cache is None:
        docs = seed.docs()
        conn = _open()
        try:
            objects = conn.execute(
                "SELECT name, type FROM sqlite_master WHERE type IN ('table', 'view') "
                "AND name NOT LIKE 'sqlite_%' ORDER BY type = 'table', name"
            ).fetchall()
            result = []
            for name, kind in objects:
                doc, col_docs = docs.get(name, ("", {}))
                cols = [
                    {"name": c[1], "type": c[2] or "", "comment": col_docs.get(c[1], "")}
                    for c in conn.execute(f"PRAGMA table_info({name})")
                ]
                result.append({"name": name, "kind": kind, "comment": doc, "columns": cols})
            first, last = conn.execute(
                "SELECT min(order_date), max(order_date) FROM orders"
            ).fetchone()
        finally:
            conn.close()
        _schema_cache, _date_range = result, (first, last)
    return _schema_cache


def date_range() -> tuple[str, str]:
    """First and last order date in the database, as YYYY-MM-DD strings."""
    schema()
    return _date_range


def schema_prompt(v3_views: bool = False) -> str:
    """Compact rendering for the LLM. A view lists its column names, then the columns that have a
    comment. The views of seed.V3_VIEWS are left out unless v3_views is true (prompt v3)."""
    out = []
    for t in schema():
        if t["name"] in seed.V3_VIEWS and not v3_views:
            continue
        out.append(
            f"{t['kind'].upper()} {t['name']}" + (f" -- {t['comment']}" if t["comment"] else "")
        )
        if t["kind"] == "view":
            out.append("  " + ", ".join(c["name"] for c in t["columns"]))
            out += [f"  {c['name']} -- {c['comment']}" for c in t["columns"] if c["comment"]]
        else:
            for c in t["columns"]:
                out.append(
                    f"  {c['name']} {c['type']}" + (f" -- {c['comment']}" if c["comment"] else "")
                )
        out.append("")
    return "\n".join(out)


def validate(sql: str) -> str:
    """Return the stripped statement, or raise QueryError unless it is one SELECT/WITH.

    A semicolon or keyword inside a string, a quoted identifier or a comment does not count:
    "SELECT 1 AS \"a;b\" -- c; d" is one statement, "SELECT 1; DELETE ..." is two."""
    sql = sql.strip().rstrip(";").strip()
    if not sql:
        raise QueryError("The model did not return a SQL query.")
    code = _code_only(sql).strip().rstrip(";")  # a trailing "; -- comment" ends one statement
    if ";" in code:
        raise QueryError("Only a single SQL statement is allowed.")
    if not re.match(r"(?is)^\s*(select|with)\b", code):
        raise QueryError("Only SELECT queries are allowed.")
    return sql


def run_query(sql: str, raw: bool = False) -> dict:
    """Run already validated SQL on the demo database and return columns, rows and truncation.
    Floats are rounded to FLOAT_DECIMALS for scoring unless raw is true."""
    return execute(_query_conn(), sql, raw=raw)


def rounded(result: dict) -> dict:
    """A copy of a query result with every float rounded to FLOAT_DECIMALS."""
    return {
        **result,
        "rows": [
            [round(v, FLOAT_DECIMALS) if isinstance(v, float) else v for v in r]
            for r in result["rows"]
        ],
    }


def execute(
    conn: sqlite3.Connection,
    sql: str,
    max_rows: int = MAX_ROWS,
    timeout_s: float = TIMEOUT_S,
    raw: bool = False,
) -> dict:
    """Runs one query on a connection from connect_readonly (layer 4 lives here). Callers pass the
    SQL through validate() first (layer 3), as run_query's callers and SpiderDB.run do. Floats
    are rounded to FLOAT_DECIMALS (the precision scoring compares at) unless raw is true."""
    deadline = time.monotonic() + timeout_s
    conn.set_progress_handler(lambda: time.monotonic() > deadline, 10_000)
    try:
        cur = conn.execute(sql)
        columns = [d[0] for d in cur.description or []]
        rows = cur.fetchmany(max_rows + 1)
    except sqlite3.Error as e:
        msg = str(e)
        if msg == "interrupted":
            msg = f"query took longer than {timeout_s:.0f} s and was stopped"
        elif "not authorized" in msg:
            msg = "not authorized: this connection can only read data"
        raise QueryError(msg) from e
    finally:
        conn.set_progress_handler(None, 0)
    result = {
        "columns": columns,
        "rows": [list(r) for r in rows[:max_rows]],
        "truncated": len(rows) > max_rows,
    }
    return result if raw else rounded(result)


# What SQLite's tokenizer reads as one token or comment, so a semicolon inside does not end the
# statement: 'string' (and x'blob'), "identifier", `identifier`, [identifier], -- comment to the
# end of the line, /* comment */. An unterminated one runs to the end of the text, as in SQLite
# (which rejects an unterminated string or identifier and ends an unterminated comment there).
_TOKENS_WITH_TEXT = re.compile(
    r"""'(?:[^']|'')*'?|"(?:[^"]|"")*"?|`(?:[^`]|``)*`?|\[[^\]]*\]?|--[^\n]*|/\*.*?(?:\*/|\Z)""",
    re.S,
)


def _code_only(sql: str) -> str:
    """sql with every string, quoted identifier and comment replaced by a space."""
    return _TOKENS_WITH_TEXT.sub(" ", sql)
