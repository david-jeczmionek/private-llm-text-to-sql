"""Pipeline logic with a scripted stand-in for the model (no LLM server needed)."""

from t2sql import pipeline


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


def test_database_error_is_fed_back_and_fixed():
    llm = ScriptedLLM(
        [
            "```sql\nSELECT COUNT(*) FROM customer\n```",
            "```sql\nSELECT COUNT(*) FROM customers\n```",
        ]
    )
    out = pipeline.write_and_run(llm, "How many customers?")
    assert out["result"]["rows"] == [[260]]
    assert len(out["attempts"]) == 2 and "no such table" in out["attempts"][0]["error"]
    assert "no such table" in llm.calls[1][-1]["content"]


def test_gives_up_after_max_attempts():
    llm = ScriptedLLM(["DELETE FROM customers"] * pipeline.MAX_SQL_ATTEMPTS)
    out = pipeline.write_and_run(llm, "Delete everything")
    assert out["result"] is None and len(out["attempts"]) == pipeline.MAX_SQL_ATTEMPTS


def test_history_is_replayed_for_follow_ups():
    llm = ScriptedLLM(["```sql\nSELECT 1\n```"])
    pipeline.write_and_run(
        llm, "And in 2025?", history=[{"question": "Revenue 2026", "sql": "SELECT 2"}]
    )
    roles = [m["role"] for m in llm.calls[0]]
    assert roles == ["system", "user", "assistant", "user"]


def test_extract_sql():
    assert pipeline.extract_sql("Here:\n```sql\nSELECT 1;\n```\nDone") == "SELECT 1;"
    assert pipeline.extract_sql("SELECT 2") == "SELECT 2"


def test_unverified_numbers_flags_invented_figures():
    result = {"columns": ["revenue"], "rows": [[9225600.55]], "truncated": False}
    assert pipeline.unverified_numbers("Revenue was EUR 9.2 million.", result, "", "") == []
    assert pipeline.unverified_numbers("Revenue was EUR 9,225,600.55.", result, "", "") == []
    assert pipeline.unverified_numbers("Revenue was EUR 8.1 million.", result, "", "") == [
        "8.1 million"
    ]


def test_written_as_compares_at_the_written_precision_without_float_slack():
    assert not pipeline.written_as("0.3", 0.3, 1, 0.2)  # passed with the old float tolerance
    assert not pipeline.written_as("41.6", 41.6, 1, 41.47)
    assert pipeline.written_as("41.5", 41.5, 1, 41.47)
    assert pipeline.written_as("9.2 million", 9.2, 1e6, 9225600.55)
    assert not pipeline.written_as("9.3 million", 9.3, 1e6, 9225600.55)
    assert not pipeline.written_as("1,288,656.87", 1288656.87, 1, 1287656.87)
    assert pipeline.written_as("1,287,656.87", 1287656.87, 1, 1287656.87)
    assert pipeline.written_as("2.68", 2.68, 1, 2.675)  # half up
    assert pipeline.written_as("0.2", 0.2, 1, 0.25) and pipeline.written_as("0.3", 0.3, 1, 0.25)
    assert pipeline.written_as("-1.4", -1.4, 1, -1.43) and not pipeline.written_as(
        "1.4", 1.4, 1, -1.43
    )
    assert pipeline.written_as("2598", 2598.0, 1, 2598) and not pipeline.written_as(
        "2599", 2599.0, 1, 2598
    )
    assert not pipeline.written_as("1", 1.0, 1, float("nan"))


def test_no_sum_for_top_n():
    result = {
        "columns": ["product", "revenue_eur"],
        "rows": [["A", 3.0], ["B", 2.0]],
        "truncated": False,
    }
    assert "sum of" not in pipeline.computed_facts(result, "SELECT ... LIMIT 2")
    assert "sum of revenue_eur" in pipeline.computed_facts(result, "SELECT ...")


def test_v2_answers_empty_results_without_the_model():
    llm = ScriptedLLM([])
    for rows in ([], [[None]]):
        out = pipeline.explain(
            llm, "q", "SELECT ...", {"columns": ["x"], "rows": rows, "truncated": False}
        )
        assert out["answer"] == pipeline.NO_DATA
    assert llm.calls == []


def test_v2_shows_one_row_as_column_value_lines():
    llm = ScriptedLLM(["There were 2,598 orders."])
    pipeline.explain(
        llm, "q", "SELECT ...", {"columns": ["num_orders"], "rows": [[2598]], "truncated": False}
    )
    prompt = llm.calls[0][-1]["content"]
    assert "num_orders: 2598" in prompt
    assert "If the result is empty" not in llm.calls[0][0]["content"]


def test_v1_prompt_is_the_original():
    assert "Durations" not in pipeline.sql_system("v1")
    assert "Durations" in pipeline.sql_system("v2")


def test_sign_dropped_in_words_is_not_flagged():
    result = {"columns": ["region", "growth_pct"], "rows": [["Nordics", -1.43]], "truncated": False}
    assert pipeline.unverified_numbers("Nordics fell by 1.4%.", result, "", "") == []


def test_states_result_needs_the_number_at_its_printed_precision():
    from eval.run_eval import states_result

    assert states_result("Revenue in 2025 was EUR 9.7 million.", [9737370.3])
    assert states_result("Revenue in 2025 was EUR 9,737,370.30.", [9737370.3])
    assert not states_result("Revenue was EUR 1,288,656.87.", [1287656.87])  # off by 0.08 %
    assert not states_result("Mateo Schmidt, with EUR 2,049,224.43.", ["Mateo Schmidt", 3049224.43])
    assert states_result("Mateo Schmidt, with EUR 3,049,224.43.", ["Mateo Schmidt", 3049224.43])
    assert states_result("The top region is Nordics.", ["Nordics"])


def test_states_result_row_without_numbers_matches_text_case_insensitively():
    from eval.run_eval import states_result

    assert states_result("the top region is NORDICS.", ["Nordics"])
    assert states_result("Top: nordics", [" Nordics ", None])
    assert not states_result("The top region is Benelux.", ["Nordics"])
    assert not states_result("Anything at all.", [None, ""])


def test_number_check_exempts_small_and_year_like_integers_only():
    result = {"columns": ["n"], "rows": [[999.5]], "truncated": False}

    def flag(text):
        return pipeline.unverified_numbers(text, result, "", "")

    assert flag("There were 12 of them.") == []  # <= 12
    assert flag("There were 13 of them.") == ["13"]
    assert flag("In 1990 and 2100.") == []  # year-like
    assert flag("In 1989.") == ["1989"]
    assert flag("In 2101.") == ["2101"]
    assert flag("About 2.5 of them.") == ["2.5"]  # not an integer
    assert flag("About 999.5 of them.") == []
