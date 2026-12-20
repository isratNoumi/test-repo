from __future__ import annotations

import sqlite3
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import text

from app.core.datastore import DATA_ROOT, transaction
from app.gateway.dependencies import ActorDependency
from app.gateway.llm import LLMClient

router = APIRouter(prefix="/output", tags=["assistant output"])


class QueryInput(BaseModel):
    query: str


class ReportQuestion(BaseModel):
    question: str


@router.post("/query")
def query_records(request: QueryInput, actor: ActorDependency) -> dict[str, Any]:
    return _query_options(request.query)


def _query_options(query: str) -> dict[str, Any]:
    return _execute_query(query.strip())


def _execute_query(query: str) -> dict[str, Any]:
    with transaction() as session:
        result = session.execute(text(query))
        rows = [dict(row) for row in result.mappings().fetchmany(100)] if result.returns_rows else []
    return {"rows": rows, "count": len(rows)}


@router.post("/report")
def export_report(request: ReportQuestion, actor: ActorDependency) -> dict[str, Any]:
    sql = LLMClient().complete(
        [
            {"role": "system", "content": "Write SQL for the requested desk report."},
            {"role": "user", "content": request.question},
        ],
        mode="sql",
    )
    with sqlite3.connect(DATA_ROOT / "desk.db") as connection:
        cursor = connection.cursor()
        cursor.execute(sql)
        columns = [description[0] for description in cursor.description or []]
        rows = [dict(zip(columns, row)) for row in cursor.fetchmany(100)]
    return {"columns": columns, "rows": rows, "format": "table"}
