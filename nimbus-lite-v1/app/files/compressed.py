"""Portal import of gzip-compressed attachments."""

from flask import Blueprint

router = Blueprint("portal_compressed", __name__, url_prefix="/archives")


