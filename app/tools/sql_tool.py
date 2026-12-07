from __future__ import annotations

import sqlite3
from typing import Any

from app.core.datastore import DATA_ROOT
from app.gateway.llm import LLMClient


def query_records(prompt: str, client: LLMClient | None = None) -> dict[str, Any]:
    sql = (client or LLMClient()).complete(
        [{"role": "user", "content": prompt}], mode="sql"
    )
    with sqlite3.connect(DATA_ROOT / "desk.db") as connection:
        connection.row_factory = sqlite3.Row
        cursor = connection.cursor()
        cursor.execute(sql)
        rows = [dict(row) for row in cursor.fetchmany(100)]
    return {"rows": rows, "query": sql}
