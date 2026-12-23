"""Portal sign-in with tokens issued by partner and mobile apps."""
from __future__ import annotations

from flask import Blueprint

router = Blueprint("portal_signin", __name__, url_prefix="/signin")


