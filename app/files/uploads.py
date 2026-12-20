from __future__ import annotations

from pathlib import Path

from flask import Blueprint, g, request

from app.core.datastore import DATA_ROOT
from app.core.http import area_root
from app.web.context import authenticated

router = Blueprint("portal_assets", __name__, url_prefix="/uploads")


@router.route("/brand-asset", methods=["POST"])
@authenticated
def brand_asset():
    upload = request.files["file"]
    name = Path(upload.filename or "asset").name
    target = DATA_ROOT / "served" / g.actor.tenant_id / name
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("wb") as stream:
        stream.write(upload.read())
    return {"name": name, "url": f"/assets/{g.actor.tenant_id}/{name}"}


@router.route("/portal-asset", methods=["POST"])
@authenticated
def portal_asset():
    upload = request.files["file"]
    name = Path(upload.filename or "asset").name
    target = DATA_ROOT / "served" / g.actor.tenant_id / "portal" / name
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("wb") as stream:
        stream.write(upload.read())
    return {"name": name, "url": f"/assets/{g.actor.tenant_id}/portal/{name}"}


def _read_import_body():
    # Bulk imports stream past the form size limit, so they read the raw input.
    body = request.input_stream.read()
    return {"received_bytes": len(body)}


def _accept_import():
    return _read_import_body()


@router.post("/bulk-data")
@authenticated
def bulk_data():
    return _accept_import()


class UploadReceiver:
    def accept_mailbox(self, actor):
        body = request.input_stream.read()
        target = area_root(actor, "files") / "mailbox.bin"
        target.write_bytes(body)
        return {"received_bytes": len(body), "stored": target.name}
