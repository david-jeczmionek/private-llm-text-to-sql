"""Spider integration on a tiny fixture database (no Spider download, no model)."""

import sqlite3

import pytest

from eval import stats
from eval.run_spider import stage_results
from eval.spider_select import stratified_sample
from eval.spider_taxonomy import classify
from t2sql import db, pipeline, spider


@pytest.fixture()
def tiny_db(tmp_path):
    path = tmp_path / "pets.sqlite"
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE owner (owner_id INTEGER PRIMARY KEY, name TEXT, country TEXT);
        CREATE TABLE pet (pet_id INTEGER PRIMARY KEY, owner_id INTEGER REFERENCES owner(owner_id),
                          kind TEXT, age INTEGER);
        INSERT INTO owner VALUES (1, 'Ana', 'USA'), (2, 'Ben', 'France'), (3, 'Cleo', 'USA');
        INSERT INTO pet VALUES (1, 1, 'dog', 3), (2, 1, 'cat', 5), (3, 2, 'dog', 7), (4, 3, 'fish', 1);
    """)
    conn.execute(
        "INSERT INTO owner VALUES (4, CAST(X'4A6F73E9' AS TEXT), 'Spain')"
    )  # Latin-1 bytes, as in some Spider DBs
    conn.commit()
    conn.close()
    return path


class ScriptedLLM:
    def __init__(self, replies):
        self.replies, self.calls = list(replies), []

    def complete(self, messages, max_tokens=320, temperature=0.0):
        self.calls.append(messages)
        return {
            "text": self.replies.pop(0),
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "seconds": 0.0,
        }


def test_readonly_layers_hold_on_any_file(tiny_db):
    sdb = spider.SpiderDB(tiny_db)
    assert sdb.run("SELECT COUNT(*) FROM pet")["rows"] == [[4]]
    for sql in (
        "DELETE FROM pet",
        "WITH x AS (SELECT 1) DELETE FROM pet",
        "PRAGMA table_info(pet)",
    ):
        with pytest.raises(db.QueryError):
            sdb.run(sql)
    assert sdb.run("SELECT COUNT(*) FROM pet")["rows"] == [[4]]


def test_non_utf8_text_does_not_fail_the_query(tiny_db):
    rows = spider.SpiderDB(tiny_db).run("SELECT name FROM owner WHERE owner_id = 4")["rows"]
    assert rows[0][0].startswith("Jos")


def test_spider_row_cap_is_higher_than_api_cap(tiny_db):
    sdb = spider.SpiderDB(tiny_db, max_rows=2)
    r = sdb.run("SELECT * FROM pet")
    assert len(r["rows"]) == 2 and r["truncated"]
    assert spider.MAX_ROWS > db.MAX_ROWS


def test_schema_prompt_has_keys_and_example_rows(tiny_db):
    text = spider.schema_prompt(tiny_db)
    assert "CREATE TABLE pet (" in text and "PRIMARY KEY (pet_id)" in text
    assert "FOREIGN KEY (owner_id) REFERENCES owner(owner_id)" in text
    assert "3 example rows" in text and "Ana | USA" in text
    assert "Return only the columns" in spider.sql_system(tiny_db)


def test_empty_result_repair_replaces_query_when_it_runs(tiny_db):
    sdb = spider.SpiderDB(tiny_db)
    llm = ScriptedLLM(
        [
            "```sql\nSELECT name FROM owner WHERE country = 'United States'\n```",
            "```sql\nSELECT name FROM owner WHERE country = 'USA'\n```",
        ]
    )
    out = pipeline.write_and_run(
        llm, "Owners from the US?", system="s", run=sdb.run, repair_empty=True
    )
    assert out["before_repair"]["result"]["rows"] == []
    assert sorted(out["result"]["rows"]) == [["Ana"], ["Cleo"]]
    assert "returned no rows" in llm.calls[1][-1]["content"]
    stages = stage_results(out)
    assert stages["retry"][1]["rows"] == [] and stages["repair"][1]["rows"]


def test_failed_repair_keeps_original(tiny_db):
    sdb = spider.SpiderDB(tiny_db)
    llm = ScriptedLLM(
        [
            "```sql\nSELECT name FROM owner WHERE country = 'Mars'\n```",
            "```sql\nSELECT nme FROM owner\n```",
        ]
    )
    out = pipeline.write_and_run(llm, "q", system="s", run=sdb.run, repair_empty=True)
    assert out["result"]["rows"] == [] and out["repair"]["error"]


def test_no_repair_round_unless_asked_or_result_has_rows(tiny_db):
    sdb = spider.SpiderDB(tiny_db)
    llm = ScriptedLLM(["```sql\nSELECT name FROM owner WHERE country = 'Mars'\n```"])
    out = pipeline.write_and_run(llm, "q", system="s", run=sdb.run)
    assert "repair" not in out and len(llm.calls) == 1
    llm = ScriptedLLM(["```sql\nSELECT name FROM owner\n```"])
    assert "repair" not in pipeline.write_and_run(
        llm, "q", system="s", run=sdb.run, repair_empty=True
    )


def test_first_stage_is_wrong_when_first_attempt_errored(tiny_db):
    sdb = spider.SpiderDB(tiny_db)
    llm = ScriptedLLM(["```sql\nSELECT nme FROM owner\n```", "```sql\nSELECT name FROM owner\n```"])
    stages = stage_results(pipeline.write_and_run(llm, "q", system="s", run=sdb.run))
    assert stages["first"][1] is None and stages["retry"][1] is not None


def test_stratified_sample_is_balanced_and_deterministic():
    levels = ["easy"] * 30 + ["medium"] * 40 + ["hard"] * 12 + ["extra"] * 18
    a, b = stratified_sample(levels, 10, seed=1), stratified_sample(levels, 10, seed=1)
    assert a == b and len(a) == 40
    assert {h: sum(levels[i] == h for i in a) for h in spider.HARDNESS} == {
        h: 10 for h in spider.HARDNESS
    }
    assert stratified_sample(levels, 10, seed=2) != a


def test_wilson_interval():
    lo, hi = stats.wilson(43, 50)
    assert lo < 86 < hi and lo >= 0 and hi <= 100
    assert stats.wilson(0, 50)[0] == 0.0


def test_bayesian_interval_is_not_zero_width_at_100_percent():
    k, n, pop = {"a": 50, "b": 40}, {"a": 50, "b": 50}, {"a": 446, "b": 248}
    lo, hi = stats.stratified_bayes(k, n, pop, draws=20_000)
    assert stats.stratified(k, n, pop)["se"] > 0  # only from stratum b
    assert lo < 100 * (446 + 0.8 * 248) / 694 < hi and hi < 100
    lo_a, hi_a = stats.stratified_bayes({"a": 50}, {"a": 50}, {"a": 446}, draws=20_000)
    assert hi_a - lo_a > 1.0  # the normal approximation gives zero width here
    assert stats.stratified_bayes({"a": 5}, {"a": 10}, {"a": 10}) == (50.0, 50.0)  # fully sampled
    assert all(
        v != v for v in stats.stratified_bayes({"a": 5}, {"a": 10}, {"a": 10, "b": 5})
    )  # NaN


def test_stratified_estimate_weights_by_population():
    k, n = {"a": 10, "b": 0}, {"a": 10, "b": 10}
    est = stats.stratified(k, n, {"a": 75, "b": 25})
    assert est["estimate"] == 75.0 and est["se"] == 0.0
    est = stats.stratified({"a": 5}, {"a": 10}, {"a": 10})
    assert est["se"] == 0.0  # the whole stratum was sampled: no sampling error


@pytest.mark.parametrize(
    "gold, pred, executable, repo, strict, label",
    [
        (
            "SELECT name FROM owner",
            "SELECT nme FROM owner",
            False,
            False,
            False,
            "syntax/execution error",
        ),
        ("SELECT name FROM owner", "SELECT kind FROM pet", True, False, False, "schema linking"),
        (
            "SELECT name FROM owner WHERE owner_id IN (SELECT owner_id FROM pet)",
            "SELECT name FROM owner",
            True,
            False,
            False,
            "nesting/set ops",
        ),
        (
            "SELECT T1.name FROM owner AS T1 JOIN pet AS T2 ON T1.owner_id = T2.owner_id",
            "SELECT name FROM owner",
            True,
            False,
            False,
            "join path",
        ),
        (
            "SELECT country, count(*) FROM owner GROUP BY country",
            "SELECT country, sum(owner_id) FROM owner GROUP BY country",
            True,
            False,
            False,
            "aggregation/grouping",
        ),
        (
            "SELECT name FROM owner WHERE country = 'USA'",
            "SELECT name FROM owner WHERE country = 'US'",
            True,
            False,
            False,
            "filter/value",
        ),
        (
            "SELECT name FROM owner ORDER BY name LIMIT 1",
            "SELECT name FROM owner ORDER BY name DESC LIMIT 1",
            True,
            False,
            False,
            "ordering/limit",
        ),
        (
            "SELECT name FROM owner",
            "SELECT name, country FROM owner",
            True,
            True,
            False,
            "output shape",
        ),
    ],
)
def test_taxonomy_rules(gold, pred, executable, repo, strict, label):
    assert classify(gold, pred, executable, repo, strict)[0] == label


def test_official_scripts_if_downloaded(tiny_db):
    """Runs only where scripts/download_spider.sh has fetched the official evaluation code and
    requirements-spider.txt is installed."""
    pytest.importorskip("nltk")
    try:
        off = spider.load_official()
    except FileNotFoundError:
        pytest.skip("official Spider evaluation not downloaded")
    gold = "SELECT name FROM owner WHERE country = 'USA'"
    assert spider.official_hardness(tiny_db, gold, off) == "easy"
    assert spider.official_exec_match(
        tiny_db, "SELECT name FROM owner WHERE country = 'USA'", gold, off
    )
    assert not spider.official_exec_match(
        tiny_db, "SELECT name, country FROM owner WHERE country = 'USA'", gold, off
    )
