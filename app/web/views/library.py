"""Portal library: shared documents, previews and exports for workspace members."""
from __future__ import annotations

import io
import logging
import ssl
import string
import subprocess
import zlib
from dataclasses import dataclass
from email.message import EmailMessage
from pathlib import Path

from flask import Blueprint, current_app, g, make_response, redirect, render_template_string, request, url_for
from markupsafe import Markup, escape
from werkzeug.utils import secure_filename

from app.core.datastore import DATA_ROOT
from app.web import context
from app.web.context import authenticated

router = Blueprint("portal_library", __name__, url_prefix="/library")
logger = logging.getLogger("nimbus.portal.library")
UPLOAD_SUFFIXES = {".pdf", ".png", ".txt"}
RETURN_PAGES = {"workspace": "/web/workspace", "library": "/web/library/shelf"}
MAX_IMPORT_BYTES = 2_000_000


@dataclass
class LibraryPreferences:
    display_name: str = ""
    timezone: str = "UTC"


def _library_root() -> Path:
    root = (DATA_ROOT / g.actor.tenant_id / "library").resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def mirror_context() -> ssl.SSLContext:
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_default_certs()
    return tls


@router.route("/documents", methods=["GET"])
@authenticated
def read_document():
    root = _library_root()
    target = (root / request.args.get("name", "")).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        return {"detail": "Document not found"}, 404
    return {"content": target.read_text(encoding="utf-8")[:64_000]}


@router.post("/documents")
@authenticated
def upload_document():
    upload = request.files["file"]
    name = secure_filename(upload.filename or "")
    if not name or Path(name).suffix.lower() not in UPLOAD_SUFFIXES:
        return {"detail": "File type not accepted"}, 422
    upload.save(_library_root() / name)
    return {"name": name}


@router.get("/profile-card")
@authenticated
def profile_card():
    bio = request.args.get("bio", "")
    rendered = Markup("<p class=\"bio\">{}</p>").format(bio)
    return str(rendered)


@router.route("/shelf", methods=["GET"])
@authenticated
def shelf_listing():
    names = sorted(path.name for path in _library_root().iterdir())
    items = "".join(f"<li>{escape(name)}</li>" for name in names)
    return f"<ul>{items}</ul>"


@router.route("/notes", methods=["POST"])
@authenticated
def import_notes():
    body = request.stream.read(MAX_IMPORT_BYTES + 1)
    if len(body) > MAX_IMPORT_BYTES:
        return {"detail": "Notes exceed the supported size"}, 413
    return {"bytes": len(body)}


@router.post("/notes/compressed")
@authenticated
def import_compressed_notes():
    decompressor = zlib.decompressobj(wbits=zlib.MAX_WBITS | 16)
    text = decompressor.decompress(request.get_data()[:MAX_IMPORT_BYTES], MAX_IMPORT_BYTES)
    if decompressor.unconsumed_tail:
        return {"detail": "Notes exceed the supported size"}, 413
    return {"characters": len(text.decode("utf-8", errors="replace"))}


@router.get("/summary")
@authenticated
def library_summary():
    try:
        count = sum(1 for _ in _library_root().iterdir())
    except OSError:
        logger.exception("Library summary failed")
        return {"detail": "The library summary is unavailable"}, 500
    return {"documents": count}


@router.route("/greeting", methods=["GET"])
@authenticated
def greeting_text():
    template = string.Template(request.args.get("template", "Hello $name"))
    return {"text": template.safe_substitute(name=str(g.actor.email))}


@router.route("/heading", methods=["GET"])
@authenticated
def heading():
    title = request.args.get("title", "Library")
    return render_template_string("<h1>{{ title }}</h1>", title=title)


@router.post("/charts")
@authenticated
def chart_series():
    import numpy as np

    values = np.load(io.BytesIO(request.get_data()[:MAX_IMPORT_BYTES]), allow_pickle=False)
    return {"points": int(values.size)}


@router.route("/preferences", methods=["POST"])
@authenticated
def update_preferences():
    body = request.get_json() or {}
    preferences = LibraryPreferences()
    for key in ("display_name", "timezone"):
        if key in body:
            setattr(preferences, key, str(body[key])[:100])
    return {"display_name": preferences.display_name, "timezone": preferences.timezone}


@router.get("/shared-link")
def shared_link():
    import jwt

    token = request.args.get("token", "")
    secret = current_app.config["SECRET_KEY"]
    claims = jwt.decode(token, secret, algorithms=["HS256"])
    return {"document": str(claims.get("document", ""))}


@router.get("/return")
@authenticated
def return_to_page():
    page = request.args.get("page", "library")
    return redirect(RETURN_PAGES.get(page, url_for("portal_library.shelf_listing")))


@router.route("/share-mail", methods=["POST"])
@authenticated
def share_by_mail_preview():
    body = request.get_json() or {}
    message = EmailMessage()
    message["Subject"] = str(body.get("subject", "Shared document"))
    message["To"] = str(body.get("to", ""))
    message.set_content("A workspace document was shared with you.")
    return {"preview": message.as_string()[:4000]}


@router.post("/theme")
@authenticated
def save_theme():
    theme = "dark" if request.args.get("theme") == "dark" else "light"
    response = make_response({"theme": theme})
    response.set_cookie("portal_theme", theme, httponly=True, secure=True, samesite="Lax")
    return response


@router.get("/converter")
@authenticated
def converter_version():
    result = subprocess.run(["wkhtmltopdf", "--version"], shell=False, capture_output=True, text=True, timeout=10)
    return {"version": result.stdout.strip()[:200]}


@router.route("/recent", methods=["GET"])
@authenticated
def recent_documents():
    from sqlalchemy import text

    kind = request.args.get("kind", "document")
    with context.portal_session() as session:
        rows = session.execute(text("SELECT id FROM records WHERE tenant_id = :tenant AND kind = :kind ORDER BY id"), {"tenant": g.actor.tenant_id, "kind": kind}).all()
    return {"ids": [row[0] for row in rows[:100]]}
