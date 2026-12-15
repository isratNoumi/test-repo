"""Portal assistant reader for reference URLs."""

from flask import Blueprint

router = Blueprint("assistant_fetch", __name__, url_prefix="/assistant/references")


