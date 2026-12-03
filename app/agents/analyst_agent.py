from __future__ import annotations

from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.gateway.llm import LLMClient


class AnalystService:
    def __init__(self, session: Session):
        self.session = session

    def report(self, prompt: str) -> dict[str, Any]:
        clause = LLMClient().complete(
            [{"role": "user", "content": prompt}], mode="where"
        )
        query = f"SELECT id, tenant_id, kind FROM records WHERE {clause}"
        rows = self.session.execute(text(query)).mappings().all()
        return {"rows": [dict(row) for row in rows], "count": len(rows)}
