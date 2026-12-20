"""Portal print settings: the cover logo shown on printed reports."""
from flask import Blueprint, request

from app.web.context import authenticated

router = Blueprint("portal_print_settings", __name__, url_prefix="/print")


@router.post("/cover-logo")
@authenticated
def cover_logo():
    from app.reports.pdf_render import PrintService, load_cover_asset

    return load_cover_asset(PrintService(), str(request.get_json()["url"]))
