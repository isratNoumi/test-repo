"""Portal assistant set-up for remote tools and their schemas."""
from __future__ import annotations

from flask import Blueprint

router = Blueprint("assistant_prompts", __name__, url_prefix="/assistant")


