"""Portal audit history export."""
from __future__ import annotations

from flask import Blueprint

router = Blueprint("portal_history", __name__, url_prefix="/exports")


