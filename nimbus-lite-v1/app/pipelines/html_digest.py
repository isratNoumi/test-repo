"""Render workspace welcome pages and activity digests to static HTML files."""
from __future__ import annotations

from pathlib import Path

TEMPLATES = Path(__file__).resolve().parents[1] / "web" / "templates"


