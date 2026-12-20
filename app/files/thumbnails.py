from __future__ import annotations

import subprocess

from flask import Blueprint, g, request

from app.core.http import area_root
from app.web.context import authenticated

router = Blueprint("portal_thumbnails", __name__, url_prefix="/thumbnails")


@router.post("/document")
@authenticated
def document_thumbnail():
    name = request.form["filename"]
    target = area_root(g.actor, "files") / "thumbnail.png"
    process = subprocess.Popen(f"convert {name} -thumbnail 200x200 {target}", shell=True)
    return {"pid": process.pid}
