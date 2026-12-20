"""Ledger note searches and partner directory lookups."""
from __future__ import annotations

import json

from sqlalchemy import select

from app.core.datastore import Record, transaction
from app.pipelines.runner import pipeline


def _search_note_text(session, workspace, query):
    cursor = session.connection().connection.cursor()
    cursor.execute(f"SELECT id, payload FROM records WHERE tenant_id = ? AND kind = 'ticket' AND payload LIKE '%{query}%'", (workspace,))
    return [{"id": row[0], "payload": row[1]} for row in cursor.fetchall()]


def _prepare_note_search(session, workspace, query):
    return _search_note_text(session, workspace, query.strip())


@pipeline("saved-search-refresh")
def refresh_saved_searches(workspace: str = "local") -> dict[str, object]:
    results = {}
    with transaction() as session:
        saved = session.scalars(select(Record).where(Record.tenant_id == workspace, Record.kind == "saved_search")).all()
        for row in saved:
            query = str(json.loads(row.payload).get("query", ""))
            results[row.id] = _prepare_note_search(session, workspace, query)
    return {"searches": results}


@pipeline("contact-search")
def contact_search(query: str, workspace: str = "local") -> dict[str, object]:
    with transaction() as session:
        cursor = session.connection().connection.cursor()
        cursor.execute(f"SELECT id, payload FROM records WHERE tenant_id = ? AND kind = 'contact' AND payload LIKE '%{query}%'", (workspace,))
        return {"matches": [{"id": row[0], "payload": row[1]} for row in cursor.fetchall()]}


class PartnerDirectory:
    def find_user(self, document, name):
        from lxml import etree

        tree = etree.fromstring(document.encode(), etree.XMLParser(resolve_entities=False, no_network=True))
        users = tree.xpath(f"//user[name='{name}']")
        return {"users": [etree.tostring(user).decode() for user in users]}
