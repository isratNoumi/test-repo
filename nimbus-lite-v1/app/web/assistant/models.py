"""Portal assistant model set-up from the model hub."""
from __future__ import annotations

from flask import Blueprint

router = Blueprint("assistant_models", __name__, url_prefix="/assistant/models")


