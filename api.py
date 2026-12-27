"""FastAPI backend exposing POST /api/ask, GET /health, and /docs."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from typing import Any, Optional, Union

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from src.ai_analyst import answer_question
from src.database import get_connection

load_dotenv()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    con = get_connection(read_only=True)
    con.close()
    yield


app = FastAPI(
    title="Tomato Ads Intelligence API",
    description="Read-only analytical text-to-SQL API backed by DuckDB and semantic metric layer.",
    version="1.0.0",
    lifespan=lifespan,
)


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, description="Natural-language analytical question.")


class AskResponse(BaseModel):
    answer: str
    value: Optional[Union[float, int, str]] = None
    sql: Optional[str] = None


@app.get("/health")
def health() -> dict[str, Any]:
    """Health check verifying DuckDB connectivity."""
    try:
        con = get_connection(read_only=True)
        orders_cnt = int(con.execute("SELECT COUNT(*) FROM fact_orders").fetchone()[0])
        con.close()
        return {
            "status": "ok",
            "database": "connected",
            "fact_orders_rows": orders_cnt,
            "analyst_mode": "gemini_text_to_sql" if os.getenv("GEMINI_API_KEY", "").strip() else "semantic_sql_engine",
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Database health error: {exc}") from exc


@app.post("/api/ask", response_model=AskResponse)
def ask_endpoint(payload: AskRequest) -> AskResponse:
    """Answer a natural-language business question using validated read-only DuckDB SQL."""
    q = payload.question.strip()
    if not q:
        raise HTTPException(status_code=422, detail="Field 'question' must not be empty.")
    try:
        res = answer_question(q)
        val = res.get("value")
        if hasattr(val, "item"):
            val = val.item()
        return AskResponse(
            answer=str(res["answer"]),
            value=val,
            sql=res.get("sql"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Query execution error: {exc}") from exc
