"""Portal assistant access: scoped tokens and knowledge retrieval."""
from __future__ import annotations

from flask import Blueprint

router = Blueprint("assistant_access", __name__, url_prefix="/assistant")


