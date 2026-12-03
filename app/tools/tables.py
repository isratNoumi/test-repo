from __future__ import annotations

import csv
import io
from collections import Counter
from decimal import Decimal, InvalidOperation
from typing import Any

from app.core.datastore import RecordStore
from app.core.domain import Actor, utc_now


def numeric_value(value: str) -> Decimal | None:
    if not value.strip():
        return None
    try:
        result = Decimal(value)
    except InvalidOperation:
        return None
    return result if result.is_finite() else None


def parse_table(content: str, delimiter: str = ",") -> tuple[list[str], list[dict[str, str]]]:
    if delimiter not in {",", ";", "\t"}:
        raise ValueError("Table delimiter not recognized")
    if len(content) > 1_000_000:
        raise ValueError("Table content exceeds supported size")
    reader = csv.DictReader(io.StringIO(content), delimiter=delimiter)
    columns = list(reader.fieldnames or [])
    if not 1 <= len(columns) <= 30 or len(set(columns)) != len(columns):
        raise ValueError("Table columns must be unique and within supported limits")
    if any(not column.strip() or len(column) > 100 for column in columns):
        raise ValueError("Table column name outside supported size")
    rows = []
    for row in reader:
        if len(rows) >= 500:
            raise ValueError("Table row limit has been reached")
        if None in row or any(value is None for value in row.values()):
            raise ValueError("Table rows must have the same number of columns")
        if any(len(value) > 2000 for value in row.values()):
            raise ValueError("Table cell exceeds supported size")
        rows.append(dict(row))
    return columns, rows


def column_profile(rows: list[dict[str, str]], column: str) -> dict[str, Any]:
    values = [row[column] for row in rows]
    present = [value for value in values if value.strip()]
    counts = Counter(present)
    numbers = [numeric_value(value) for value in present]
    numeric = bool(present) and all(value is not None for value in numbers)
    profile: dict[str, Any] = {
        "column": column,
        "rows": len(rows),
        "present": len(present),
        "missing": len(values) - len(present),
        "unique": len(counts),
        "type": "number" if numeric else "text",
        "top_values": [{"value": value, "count": count} for value, count in counts.most_common(5)],
    }
    if numeric:
        valid = [value for value in numbers if value is not None]
        total = sum(valid, Decimal("0"))
        profile.update(
            {
                "minimum": str(min(valid)),
                "maximum": str(max(valid)),
                "sum": str(total),
                "mean": str(total / len(valid)),
            }
        )
    return profile


class TableService:
    def __init__(self, store: RecordStore):
        self.store = store

    def create(self, actor: Actor, title: str, content: str, delimiter: str = ",") -> dict[str, Any]:
        columns, rows = parse_table(content, delimiter)
        return self.store.create(
            actor.tenant_id,
            "assistant_table",
            {
                "title": title,
                "columns": columns,
                "rows": rows,
                "row_count": len(rows),
                "owner_id": actor.id,
                "created_at": utc_now().isoformat(),
            },
        )

    def profile(self, actor: Actor, table_id: str) -> dict[str, Any]:
        table = self.store.get(actor.tenant_id, "assistant_table", table_id)
        return {
            "table_id": table_id,
            "title": table["title"],
            "row_count": table["row_count"],
            "columns": [column_profile(table["rows"], column) for column in table["columns"]],
        }

    def select(
        self,
        actor: Actor,
        table_id: str,
        columns: list[str] | None = None,
        equals: dict[str, str] | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> dict[str, Any]:
        table = self.store.get(actor.tenant_id, "assistant_table", table_id)
        columns = columns or list(table["columns"])
        equals = equals or {}
        if not set(columns).issubset(table["columns"]) or not set(equals).issubset(table["columns"]):
            raise ValueError("Table column not recognized")
        if offset < 0 or not 1 <= limit <= 100:
            raise ValueError("Table pagination outside supported range")
        rows = [
            row for row in table["rows"] if all(row[column] == value for column, value in equals.items())
        ]
        return {
            "columns": columns,
            "rows": [{column: row[column] for column in columns} for row in rows[offset : offset + limit]],
            "total": len(rows),
            "offset": offset,
            "limit": limit,
        }

    def aggregate(
        self,
        actor: Actor,
        table_id: str,
        group_column: str,
        value_column: str | None = None,
    ) -> dict[str, Any]:
        table = self.store.get(actor.tenant_id, "assistant_table", table_id)
        if group_column not in table["columns"]:
            raise ValueError("Grouping column not recognized")
        if value_column is not None and value_column not in table["columns"]:
            raise ValueError("Value column not recognized")
        groups: dict[str, list[dict[str, str]]] = {}
        for row in table["rows"]:
            groups.setdefault(row[group_column], []).append(row)
        results = []
        for group, rows in sorted(groups.items()):
            item: dict[str, Any] = {"group": group, "count": len(rows)}
            if value_column:
                numbers = [numeric_value(row[value_column]) for row in rows]
                valid = [value for value in numbers if value is not None]
                item["numeric_count"] = len(valid)
                item["sum"] = str(sum(valid, Decimal("0")))
            results.append(item)
        return {"group_column": group_column, "value_column": value_column, "groups": results}

    def export(self, actor: Actor, table_id: str) -> str:
        table = self.store.get(actor.tenant_id, "assistant_table", table_id)
        output = io.StringIO(newline="")
        writer = csv.writer(output, lineterminator="\n")

        def cell(value: str) -> str:
            return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value

        writer.writerow([cell(str(column)) for column in table["columns"]])
        for row in table["rows"]:
            writer.writerow([cell(str(row[column])) for column in table["columns"]])
        return output.getvalue()
