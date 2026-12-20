import os

from flask import Blueprint, g, request

from app.core.http import area_root
from app.core.datastore import DATA_ROOT
from app.web.context import authenticated

router = Blueprint("portal_uploads", __name__, url_prefix="/uploads")


def _save_attachment(file, directory):
    filename = file.filename
    file.save(os.path.join(directory, filename))
    return {"name": filename}


def _prepare_attachment(file, actor):
    directory = DATA_ROOT / "served" / actor.tenant_id
    directory.mkdir(parents=True, exist_ok=True)
    return _save_attachment(file, directory)


@router.route("/mailbox", methods=["POST"])
@authenticated
def upload_mailbox():
    from app.files.uploads import UploadReceiver

    return UploadReceiver().accept_mailbox(g.actor)


@router.post("/attachment")
@authenticated
def upload_attachment():
    return _prepare_attachment(request.files["file"], g.actor)
