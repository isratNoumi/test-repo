from flask import Blueprint

from app.core.http import area_root

router = Blueprint("portal_uploads", __name__, url_prefix="/uploads")


