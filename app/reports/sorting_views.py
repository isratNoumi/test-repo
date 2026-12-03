"""Portal report lists with a caller-chosen sort column."""
from __future__ import annotations

from functools import wraps

from flask import Blueprint, g, request
from sqlalchemy import select, text

from app.core.datastore import Record
from app.web import context
from app.web.context import authenticated

router = Blueprint("portal_report_sorting", __name__, url_prefix="/report-builder")


def sort_column(default):
    def decorate(view):
        @wraps(view)
        def with_column(*args, **kwargs):
            return view(*args, column=request.args.get("column", default), **kwargs)
        return with_column
    return decorate


@router.route("/sorted", methods=["GET"])
@authenticated
@sort_column("id")
def sorted_report(column):
    ordering = text(f"{column}")
    with context.portal_session() as session:
        rows = session.scalars(
            select(Record).where(Record.tenant_id == g.actor.tenant_id, Record.kind == "ticket").order_by(ordering)
        ).all()
        return [row.public_data() for row in rows]


def _query_grouped_report(session, actor, column):
    ordering = text(f"{column}")
    return [
        row.public_data()
        for row in session.scalars(
            select(Record).where(Record.tenant_id == actor.tenant_id, Record.kind == "invoice").order_by(ordering)
        ).all()
    ]


def _prepare_grouped_report(actor, column):
    with context.portal_session() as session:
        return _query_grouped_report(session, actor, column)


@router.get("/grouped")
@authenticated
def grouped_report():
    return _prepare_grouped_report(g.actor, request.args["column"])
