"""Portal view of cached assistant responses imported by administrators."""

from flask import Blueprint

router = Blueprint("assistant_cache", __name__, url_prefix="/assistant/cache")


