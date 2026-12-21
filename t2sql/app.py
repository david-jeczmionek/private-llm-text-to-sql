"""HTTP API around the pipeline.

    uvicorn t2sql.app:app --port 8000
    curl -s localhost:8000/ask -H 'Content-Type: application/json' \\
         -d '{"question": "Top 5 products by revenue in 2026"}'

Any caller of /ask can read every table through the SQL the model writes. With T2SQL_API_KEY set,
/ask and /schema need an X-API-Key header with that value (compared in constant time); unset,
they are open, which suits 127.0.0.1 only. T2SQL_MAX_CONCURRENT (default 2) caps the questions
answered at once: each holds a worker thread while the model writes, so a question over the cap
gets 429 instead of waiting. There is no rate limit.
"""

import hmac
import os
import threading
from typing import Annotated

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from . import db, pipeline
from .llm import LLMClient

API_KEY = os.environ.get("T2SQL_API_KEY", "")
MAX_CONCURRENT = int(os.environ.get("T2SQL_MAX_CONCURRENT", "2"))

app = FastAPI(title="Private LLM text-to-SQL")
llm = LLMClient()
_slots = threading.BoundedSemaphore(MAX_CONCURRENT)


def require_api_key(x_api_key: Annotated[str | None, Header()] = None) -> None:
    """Rejects the request unless T2SQL_API_KEY is unset or the X-API-Key header equals it."""
    if API_KEY and not hmac.compare_digest((x_api_key or "").encode(), API_KEY.encode()):
        raise HTTPException(401, "Missing or wrong X-API-Key header.")


class Turn(BaseModel):
    """One earlier question and the SQL it produced, sent back for follow-up questions."""

    question: str = Field(max_length=1000)
    sql: str = Field(max_length=4000)


class AskRequest(BaseModel):
    """Body of POST /ask: a question plus up to six earlier turns."""

    question: str = Field(min_length=1, max_length=1000)
    history: list[Turn] = Field(default_factory=list, max_length=6)


@app.post("/ask", dependencies=[Depends(require_api_key)])
def ask(req: AskRequest) -> dict:
    if not _slots.acquire(blocking=False):
        raise HTTPException(
            429,
            f"{MAX_CONCURRENT} questions are already being answered; try again shortly.",
            headers={"Retry-After": "10"},
        )
    try:
        out = pipeline.ask(llm, req.question, [t.model_dump() for t in req.history])
    except httpx.HTTPError as e:
        raise HTTPException(
            503, f"The model server at {llm.url} did not answer ({type(e).__name__})."
        ) from e
    finally:
        _slots.release()
    if out["result"] is None:
        raise HTTPException(422, {"message": out["answer"], "attempts": out["attempts"]})
    return {
        "answer": out["answer"],
        "sql": out["sql"],
        "columns": out["result"]["columns"],
        "rows": out["result"]["rows"],
        "truncated": out["result"]["truncated"],
        "unverified_numbers": out["unverified"],
        "attempts": len(out["attempts"]),
        "seconds": out["total_seconds"],
    }


@app.get("/schema", dependencies=[Depends(require_api_key)])
def schema() -> list[dict]:
    return db.schema()


@app.get("/health")
def health() -> dict:
    return {"ok": True}
