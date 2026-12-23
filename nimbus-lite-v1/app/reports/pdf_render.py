from __future__ import annotations

from flask import Blueprint

from app.core.http import DocumentAssetLoader

router = Blueprint("portal_print", __name__, url_prefix="/pdf")


def load_cover_asset(loader: DocumentAssetLoader, url):
    return loader.load_cover(url)
