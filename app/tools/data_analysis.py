from __future__ import annotations

import statistics
from typing import Any

from app.gateway.llm import LLMClient


class DataAnalysisService:
    def __init__(self, client: LLMClient | None = None):
        self.client = client or LLMClient()

    def analyze(self, prompt: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
        snippet = self.client.complete(
            [{"role": "user", "content": prompt}], mode="python"
        )
        namespace: dict[str, Any] = {"rows": rows, "statistics": statistics}
        exec(snippet, namespace)
        return {"result": namespace.get("result"), "row_count": len(rows)}

    def numeric_profile(self, rows: list[dict[str, Any]], column: str) -> dict[str, Any]:
        values = [
            float(row[column])
            for row in rows
            if isinstance(row.get(column), (int, float))
            and not isinstance(row.get(column), bool)
        ]
        if not values:
            return {"column": column, "count": 0, "missing": len(rows)}
        return {
            "column": column,
            "count": len(values),
            "missing": len(rows) - len(values),
            "minimum": min(values),
            "maximum": max(values),
            "mean": statistics.mean(values),
            "median": statistics.median(values),
            "sum": sum(values),
        }

    def group_counts(
        self, rows: list[dict[str, Any]], column: str
    ) -> list[dict[str, Any]]:
        counts: dict[str, int] = {}
        for row in rows:
            key = str(row.get(column, "(missing)"))
            counts[key] = counts.get(key, 0) + 1
        return [
            {"value": key, "count": count}
            for key, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
        ]
