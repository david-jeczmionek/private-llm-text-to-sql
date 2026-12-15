"""HTTP API around the pipeline.

    uvicorn t2sql.app:app --port 8000
    curl -s localhost:8000/ask -H 'Content-Type: application/json' \\
         -d '{"question": "Top 5 products by revenue in 2026"}'
"""

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from . import db, pipeline
from .llm import LLMClient

app = FastAPI(title="Private LLM text-to-SQL")
llm = LLMClient()


class Turn(BaseModel):
    """One earlier question and the SQL it produced, sent back for follow-up questions."""

    question: str = Field(max_length=1000)
    sql: str = Field(max_length=4000)


class AskRequest(BaseModel):
    """Body of POST /ask: a question plus up to six earlier turns."""

    question: str = Field(min_length=1, max_length=1000)
    history: list[Turn] = Field(default_factory=list, max_length=6)


@app.post("/ask")
def ask(req: AskRequest) -> dict:
    try:
        out = pipeline.ask(llm, req.question, [t.model_dump() for t in req.history])
    except httpx.HTTPError as e:
        raise HTTPException(
            503, f"The model server at {llm.url} did not answer ({type(e).__name__})."
        ) from e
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


@app.get("/schema")
def schema() -> list[dict]:
    return db.schema()


@app.get("/health")
def health() -> dict:
    return {"ok": True}
