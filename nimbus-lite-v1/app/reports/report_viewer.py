from pathlib import Path

from flask import Blueprint, g

from app.core.http import area_root
from app.web.context import authenticated

router = Blueprint("portal_reports", __name__, url_prefix="/reports")


def _read_report(root, report):
    return Path(root, report).read_text(encoding="utf-8")


def _load_report(actor, report):
    return _read_report(area_root(actor, "reports"), report)


@router.get("/saved/<path:report>")
@authenticated
def saved_report(report):
    return {"content": _load_report(g.actor, report)}


def _read_monthly_report(root, report):
    return Path(root, report).read_text(encoding="utf-8")


def _load_monthly_report(actor, report):
    return _read_monthly_report(area_root(actor, "statements"), report)


@router.get("/monthly/<path:report>")
@authenticated
def monthly_report(report):
    return {"content": _load_monthly_report(g.actor, report)}
