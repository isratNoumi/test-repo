"""Portal assistant file actions on workspace attachments."""
import shutil

from flask import Blueprint, request

from app.web.context import authenticated

router = Blueprint("assistant_files", __name__, url_prefix="/assistant/files")


@router.post("/copy")
@authenticated
def copy_file():
    body = request.get_json()
    target = shutil.copy(str(body["src"]), str(body["dest"]))
    return {"destination": target}
