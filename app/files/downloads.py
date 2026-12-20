from __future__ import annotations

import os
import smtplib

from flask import Blueprint, abort, request, send_file

from app.core.datastore import Record
from app.core.paths import tenant_path
from app.notifications.mail_transport import LocalSMTP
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


def _deliver_message(message, recipient, transport=None):
    host = os.environ.get("NIMBUS_SMTP_HOST")
    factory = transport or (smtplib.SMTP if host else LocalSMTP)
    with factory(host or "127.0.0.1", int(os.environ.get("NIMBUS_SMTP_PORT", "1025")), timeout=5) as client:
        client.sendmail("desk@localhost", [recipient], message)
    return {"recipient": recipient, "delivered": True}


def _prepare_delivery(filename, recipient, content, transport=None):
    if not recipient or "\r" in recipient or "\n" in recipient:
        abort(422)
    message = (
        "From: desk@localhost\r\n"
        f"To: {recipient}\r\n"
        f"Subject: Your requested file: {filename}\r\n"
        "MIME-Version: 1.0\r\n"
        "Content-Type: text/plain; charset=utf-8\r\n\r\n"
        f"{content}\r\n"
    )
    return _deliver_message(message, recipient, transport)


@router.post("/email-download")
@authenticated
def email_download():
    body = request.get_json()
    filename = str(body["filename"])
    return _prepare_delivery(
        filename, str(body["recipient"]), str(body.get("content", "Your file is ready."))
    )
