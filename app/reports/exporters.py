import csv
import io
import json
import sys
from app.core.datastore import RecordStore
from app.core.formatting import csv_value


def export_json(rows, actor=None, session=None):
    return json.dumps(rows)


def export_csv(rows, actor=None, session=None):
    output = io.StringIO()
    headers = list(rows[0]) if rows else ["id"]
    writer = csv.writer(output)
    writer.writerow([csv_value(value) for value in headers])
    for row in rows:
        if set(row) != set(headers):
            raise ValueError("Export rows must have consistent columns")
        writer.writerow([csv_value(row[key]) for key in headers])
    return output.getvalue()


def export_workspace_records(rows, actor, session):
    store = RecordStore(session)
    output = {}
    for kind in ("workspace", "user", "provider_credential", "invoice"):
        page = store.list(actor.tenant_id, kind, limit=100)
        output[kind] = page.items
    return json.dumps(output, sort_keys=True)


class ExportService:
    def __init__(self, session, actor):
        self.session = session
        self.actor = actor

    def render(self, fmt, rows):
        function = getattr(sys.modules[__name__], f"export_{fmt}")
        return {"content": function(rows, self.actor, self.session)}
