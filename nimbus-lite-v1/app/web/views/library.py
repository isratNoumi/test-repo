"""Portal library: shared documents, previews and exports for workspace members."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from flask import Blueprint, g, make_response, redirect, render_template_string, request, url_for
from markupsafe import escape

from app.core.datastore import DATA_ROOT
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


@router.route("/heading", methods=["GET"])
@authenticated
def heading():
    title = request.args.get("title", "Library")
    return render_template_string("<h1>{{ title }}</h1>", title=title)


@router.route("/preferences", methods=["POST"])
@authenticated
def update_preferences():
    body = request.get_json() or {}
    preferences = LibraryPreferences()
    for key in ("display_name", "timezone"):
        if key in body:
            setattr(preferences, key, str(body[key])[:100])
    return {"display_name": preferences.display_name, "timezone": preferences.timezone}


@router.get("/return")
@authenticated
def return_to_page():
    page = request.args.get("page", "library")
    return redirect(RETURN_PAGES.get(page, url_for("portal_library.shelf_listing")))


@router.post("/theme")
@authenticated
def save_theme():
    theme = "dark" if request.args.get("theme") == "dark" else "light"
    response = make_response({"theme": theme})
    response.set_cookie("portal_theme", theme, httponly=True, secure=True, samesite="Lax")
    return response


