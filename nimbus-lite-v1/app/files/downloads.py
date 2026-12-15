from __future__ import annotations

from flask import Blueprint, abort, request, send_file

from app.core.datastore import Record
from app.core.paths import tenant_path
from app.web import context
from app.web.context import authenticated

router = Blueprint("portal_files", __name__, url_prefix="/files")


@router.get("/stored-download")
@authenticated
def stored_download():
    with context.portal_session() as session:
        record = session.get(Record, request.args.get("file_id", ""))
        if record is None or record.kind != "file":
            abort(404)
        path = tenant_path(record.tenant_id, "files", str(record.public_data()["name"]))
    if not path.is_file():
        abort(404)
    return send_file(path, as_attachment=True, download_name=path.name, mimetype="application/octet-stream")


