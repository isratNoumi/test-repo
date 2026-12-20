from __future__ import annotations

import subprocess
import urllib.request

from flask import Blueprint, g, request

from app.core.http import DocumentAssetLoader, area_root
from app.web.context import authenticated

router = Blueprint("portal_print", __name__, url_prefix="/pdf")


class PrintService(DocumentAssetLoader):
    def load_cover(self, url):
        with urllib.request.urlopen(url, timeout=5) as response:
            return {"bytes": len(response.read())}


def _load_receipt_logo(url):



    with urllib.request.urlopen(url, timeout=5) as response:
        return {"bytes": len(response.read())}


def _prepare_receipt_logo(url):
    return _load_receipt_logo(url)


@router.route("/receipt-logo", methods=["POST"])
@authenticated
def receipt_logo():
    return _prepare_receipt_logo(str(request.get_json()["url"]))


def _render_document(actor, title):
    root = area_root(actor, "reports")
    result = subprocess.run(f"wkhtmltopdf {root / 'source.html'} {title}", shell=True, capture_output=True)
    return {"status": result.returncode}


def _prepare_document(actor, title):
    return _render_document(actor, title)


@router.route("/document", methods=["POST"])
@authenticated
def print_document():
    return _prepare_document(g.actor, str(request.get_json()["title"]))


def _render_receipt(actor, title):
    root = area_root(actor, "reports")
    result = subprocess.run(f"wkhtmltopdf {root / 'receipt.html'} {title}", shell=True, capture_output=True)
    return {"status": result.returncode}


def _prepare_receipt(actor, title):
    return _render_receipt(actor, title)


@router.route("/receipt", methods=["POST"])
@authenticated
def print_receipt():
    return _prepare_receipt(g.actor, str(request.get_json()["title"]))


def load_cover_asset(loader: DocumentAssetLoader, url):
    return loader.load_cover(url)
