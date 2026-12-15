"""Spider 1.0 (Yu et al., 2018) on the same read-only database layer and agent loop.

Spider is a public cross-domain text-to-SQL benchmark: 20 dev databases that the prompt was not
written for, questions written by students, gold SQL, and an official hardness level for every
question. Here the model gets each database's schema as CREATE TABLE statements with three
example rows per table, the format that worked best for zero-shot prompting in Rajkumar et al.
(2022). Example rows matter because many Spider questions filter on a value ("dogs from the
USA") whose stored spelling the model cannot otherwise know.

The official evaluation code (taoyds/test-suite-sql-eval, Apache-2.0) is not copied into this
repository. scripts/download_spider.sh fetches it at a pinned commit and load_official() imports
it from there.
"""

import functools
import importlib
import os
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

from . import db

DATA_DIR = Path(os.environ.get("SPIDER_DATA", Path.home() / "data" / "private-llm-text-to-sql"))
SPIDER_DIR = DATA_DIR / "spider_data"
OFFICIAL_DIR = DATA_DIR / "test-suite-sql-eval"
HARDNESS = ("easy", "medium", "hard", "extra")
# Spider results can be long ("list all ..."): compare full results, not the API's 200-row cap.
MAX_ROWS = 100_000
TIMEOUT_S = 30.0
SAMPLE_ROWS = 3
MAX_VALUE_CHARS = 40

SQL_SYSTEM = """You write SQLite queries that answer questions about this database.

{schema}

Rules:
- Write one read-only SELECT (or WITH ... SELECT) using only the tables and columns above.
- Return only the columns the question asks for, in the order it asks for them.
- Write filter values the way they are stored, as in the example rows.
- Reply with only the SQL in a ```sql block."""


def db_path(db_id: str, spider_dir: Path = SPIDER_DIR) -> Path:
    """Location of a Spider database file."""
    return Path(spider_dir) / "database" / db_id / f"{db_id}.sqlite"


def _quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _short(v) -> str:
    text = "NULL" if v is None else str(v).replace("\n", " ")
    return text if len(text) <= MAX_VALUE_CHARS else text[: MAX_VALUE_CHARS - 3] + "..."


def schema_prompt(path: str | os.PathLike, sample_rows: int = SAMPLE_ROWS) -> str:
    """CREATE TABLE statements rebuilt from PRAGMA (so the formatting is uniform across the
    hand-written Spider DDL), with primary and foreign keys and a few example rows."""
    conn = db.connect_readonly(path, authorizer=False)
    try:
        tables = [
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY rowid"
            )
        ]
        blocks = []
        for t in tables:
            cols = conn.execute(f"PRAGMA table_info({_quote(t)})").fetchall()
            pk = [c[1] for c in sorted(cols, key=lambda c: c[5]) if c[5]]
            lines = [f"  {c[1]} {c[2] or ''}".rstrip() for c in cols]
            if pk:
                lines.append(f"  PRIMARY KEY ({', '.join(pk)})")
            for fk in conn.execute(f"PRAGMA foreign_key_list({_quote(t)})").fetchall():
                target = f"{fk[2]}({fk[4]})" if fk[4] else fk[2]
                lines.append(f"  FOREIGN KEY ({fk[3]}) REFERENCES {target}")
            block = f"CREATE TABLE {t} (\n" + ",\n".join(lines) + "\n)"
            if sample_rows:
                try:
                    rows = conn.execute(
                        f"SELECT * FROM {_quote(t)} LIMIT {int(sample_rows)}"
                    ).fetchall()
                except sqlite3.Error:
                    rows = []
                if rows:
                    block += (
                        f"\n/* {len(rows)} example rows:\n"
                        + " | ".join(c[1] for c in cols)
                        + "\n"
                        + "\n".join(" | ".join(_short(v) for v in r) for r in rows)
                        + "\n*/"
                    )
            blocks.append(block)
    finally:
        conn.close()
    return "\n\n".join(blocks)


def sql_system(path: str | os.PathLike) -> str:
    """System prompt for one Spider database, with its schema filled in."""
    return SQL_SYSTEM.format(schema=schema_prompt(path))


class SpiderDB:
    """One locked-down connection per Spider database; run() is what the agent loop calls."""

    def __init__(
        self, path: str | os.PathLike, max_rows: int = MAX_ROWS, timeout_s: float = TIMEOUT_S
    ):
        self.path = Path(path)
        self.max_rows, self.timeout_s = max_rows, timeout_s
        self._conn = db.connect_readonly(self.path)

    def run(self, sql: str) -> dict:
        """Validate and execute one query under the same limits as the demo database."""
        return db.execute(
            self._conn, db.validate(sql), max_rows=self.max_rows, timeout_s=self.timeout_s
        )

    def close(self) -> None:
        """Close the database connection."""
        self._conn.close()


@functools.lru_cache(maxsize=1)
def load_official(official_dir: str = str(OFFICIAL_DIR)) -> SimpleNamespace:
    """Imports the official Spider evaluation modules (evaluation, exec_eval, process_sql).

    One change: their parser calls nltk.word_tokenize, which first splits text into sentences
    with a model (punkt) that must be downloaded separately. preserve_line=True skips that step;
    a SQL query is a single "sentence" and the word tokenizer is the same.
    """
    official_dir = str(Path(official_dir).resolve())
    if not Path(official_dir, "evaluation.py").exists():
        raise FileNotFoundError(
            f"official Spider evaluation not found in {official_dir}: run scripts/download_spider.sh"
        )
    if official_dir not in sys.path:
        sys.path.insert(0, official_dir)
    import nltk

    process_sql = importlib.import_module("process_sql")
    process_sql.word_tokenize = functools.partial(nltk.word_tokenize, preserve_line=True)
    exec_eval = importlib.import_module("exec_eval")
    evaluation = importlib.import_module("evaluation")
    return SimpleNamespace(evaluation=evaluation, exec_eval=exec_eval, process_sql=process_sql)


def official_hardness(
    path: str | os.PathLike, gold_sql: str, official: SimpleNamespace | None = None
) -> str:
    """The hardness level exactly as the official evaluation script computes it."""
    off = official or load_official()
    schema = off.process_sql.Schema(off.process_sql.get_schema(str(path)))
    return off.evaluation.Evaluator().eval_hardness(off.process_sql.get_sql(schema, gold_sql))


def official_exec_match(
    path: str | os.PathLike, pred_sql: str, gold_sql: str, official: SimpleNamespace | None = None
) -> bool:
    """Official Spider execution match (test-suite-sql-eval, default flags).

    Uses exec_eval.eval_exec_match: DISTINCT removed from both queries, same number of columns,
    exact values, column order free, row order only checked when the gold query has ORDER BY,
    bag semantics otherwise.
    """
    off = official or load_official()
    return bool(
        off.exec_eval.eval_exec_match(
            db=str(path),
            p_str=pred_sql,
            g_str=gold_sql,
            plug_value=False,
            keep_distinct=False,
            progress_bar_for_each_datapoint=False,
        )
    )
