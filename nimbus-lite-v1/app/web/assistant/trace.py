"""Portal assistant chat with prompt tracing for support review."""
from __future__ import annotations

import logging

from flask import Blueprint

router = Blueprint("assistant_trace", __name__, url_prefix="/assistant")
logger = logging.getLogger("nimbus.assistant.prompts")


