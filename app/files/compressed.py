"""Portal import of gzip-compressed attachments."""
from gzip import decompress as inflate

from flask import Blueprint, request

from app.web.context import authenticated

router = Blueprint("portal_compressed", __name__, url_prefix="/archives")


def _inflate_attachment(content):
    expanded = inflate(content)
    return {"bytes": len(expanded), "content": expanded.decode("utf-8", errors="replace")}


def _decode_attachment(content):
    return _inflate_attachment(content)


@router.post("/compressed-import")
@authenticated
def compressed_import():
    return _decode_attachment(request.files["archive"].read())
