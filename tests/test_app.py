"""The HTTP API with a scripted stand-in for the model (no LLM server needed)."""

import threading

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from t2sql import app as api
from t2sql import db


class StubLLM:
    url = "http://127.0.0.1:8081"

    def __init__(self, replies):
        self.replies = list(replies)

    def complete(self, messages, max_tokens=320, temperature=0.0):
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return {"text": reply, "prompt_tokens": 0, "completion_tokens": 0, "seconds": 0.0}


def test_routes():
    routes = {(r.path, m) for r in api.app.routes for m in getattr(r, "methods", ())}
    assert {("/ask", "POST"), ("/schema", "GET"), ("/health", "GET")} <= routes


def test_ask_returns_sql_rows_and_answer(monkeypatch):
    llm = StubLLM(["```sql\nSELECT COUNT(*) AS n FROM customers\n```", "We have 260 customers."])
    monkeypatch.setattr(api, "llm", llm)
    out = api.ask(api.AskRequest(question="How many customers do we have?"))
    assert out["columns"] == ["n"] and out["rows"] == [[260]]
    assert out["answer"] == "We have 260 customers." and out["unverified_numbers"] == []
    assert out["attempts"] == 1 and out["truncated"] is False


def test_ask_returns_unrounded_rows_and_explains_from_the_rounded_ones(monkeypatch):
    sql = "SELECT ROUND(AVG(list_price), 6) AS avg_price FROM products"
    raw = db.run_query(sql, raw=True)["rows"][0][0]
    assert raw != round(raw, 2)  # the data has more than two decimals
    llm = StubLLM([f"```sql\n{sql}\n```", f"The average list price is EUR {round(raw, 2)}."])
    monkeypatch.setattr(api, "llm", llm)
    out = api.ask(api.AskRequest(question="Average list price?"))
    assert out["rows"] == [[raw]]  # the user gets the value as the database computed it
    assert out["unverified_numbers"] == []  # the answer step saw it at two decimals
    assert db.run_query(sql)["rows"] == [[round(raw, 2)]]  # scoring still rounds


def test_no_working_query_is_a_422_with_the_attempts(monkeypatch):
    monkeypatch.setattr(api, "llm", StubLLM(["DELETE FROM customers"] * 3))
    with pytest.raises(HTTPException) as e:
        api.ask(api.AskRequest(question="Delete everything"))
    assert e.value.status_code == 422 and len(e.value.detail["attempts"]) == 3


def test_unreachable_model_server_is_a_503(monkeypatch):
    monkeypatch.setattr(api, "llm", StubLLM([httpx.ConnectError("connection refused")]))
    with pytest.raises(HTTPException) as e:
        api.ask(api.AskRequest(question="How many customers do we have?"))
    assert e.value.status_code == 503 and "did not answer (ConnectError)" in e.value.detail


def test_request_limits():
    with pytest.raises(ValidationError):
        api.AskRequest(question="")
    turn = {"question": "Revenue by region in 2026", "sql": "SELECT 1"}
    api.AskRequest(question="And in 2025?", history=[turn] * 6)
    with pytest.raises(ValidationError):
        api.AskRequest(question="And in 2025?", history=[turn] * 7)


def test_schema_and_health():
    names = {t["name"] for t in api.schema()}
    assert {"customers", "orders", "sales_lines"} <= names
    assert api.health() == {"ok": True}


def test_api_key_is_off_by_default_and_required_when_set(monkeypatch):
    client = TestClient(api.app)
    monkeypatch.setattr(api, "API_KEY", "")  # T2SQL_API_KEY unset
    assert client.get("/schema").status_code == 200
    monkeypatch.setattr(api, "API_KEY", "test-key")
    for headers in ({}, {"X-API-Key": "wrong"}, {"X-API-Key": ""}):
        assert client.get("/schema", headers=headers).status_code == 401
        assert client.post("/ask", json={"question": "?"}, headers=headers).status_code == 401
    assert client.get("/schema", headers={"X-API-Key": "test-key"}).status_code == 200
    assert client.get("/health").status_code == 200  # no key needed
    llm = StubLLM(["```sql\nSELECT COUNT(*) AS n FROM customers\n```", "We have 260 customers."])
    monkeypatch.setattr(api, "llm", llm)
    r = client.post("/ask", json={"question": "Customers?"}, headers={"X-API-Key": "test-key"})
    assert r.status_code == 200 and r.json()["rows"] == [[260]]


def test_questions_over_the_concurrency_cap_get_a_429_and_slots_are_released(monkeypatch):
    monkeypatch.setattr(api, "_slots", threading.BoundedSemaphore(1))
    assert api._slots.acquire(blocking=False)  # one question is being answered
    with pytest.raises(HTTPException) as e:
        api.ask(api.AskRequest(question="How many customers do we have?"))
    assert e.value.status_code == 429 and e.value.headers == {"Retry-After": "10"}
    api._slots.release()
    replies = [httpx.ConnectError("refused"), "DELETE FROM customers", "x", "y"]
    monkeypatch.setattr(api, "llm", StubLLM(replies))
    for status in (503, 422):  # the slot is given back after a failure as well
        with pytest.raises(HTTPException) as e:
            api.ask(api.AskRequest(question="How many customers do we have?"))
        assert e.value.status_code == status
    assert api._slots.acquire(blocking=False)
