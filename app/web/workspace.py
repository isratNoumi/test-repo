from __future__ import annotations

from flask import Blueprint, g, redirect, render_template, request, url_for
from pydantic import ValidationError

from app.core.datastore import RecordStore, transaction
from app.core.domain import AccessDenied, InvalidOperation
from app.core.schemas import TicketDraft
from app.core.services import DeskService
from app.web.context import authenticated

router = Blueprint("workspace", __name__, url_prefix="/workspace")


@router.route("/", methods=["GET"])
@authenticated
def dashboard():
    with transaction() as session:
        desk = DeskService(session, g.actor)
        summary = desk.dashboard()
        tickets = desk.tickets(limit=10)
        activity = desk.activity()[:10]
    return render_template(
        "workspace.html", page="dashboard", actor=g.actor, summary=summary,
        tickets=tickets["items"], activity=activity,
    )


@router.get("/tickets")
@authenticated
def tickets():
    status = request.args.get("status") or None
    priority = request.args.get("priority") or None
    with transaction() as session:
        rows = DeskService(session, g.actor).tickets(status=status, priority=priority, limit=50)
    return render_template(
        "workspace.html", page="tickets", actor=g.actor, tickets=rows["items"],
        total=rows["total"], status=status or "", priority=priority or "",
    )


@router.route("/tickets/new", methods=["GET"])
@authenticated
def new_ticket_form():
    if g.actor.role not in {"admin", "agent"}:
        return render_template("workspace.html", page="message", actor=g.actor, message="An agent role is required"), 403
    return render_template("workspace.html", page="new_ticket", actor=g.actor, values={})


@router.route("/tickets/new", methods=["POST"])
@authenticated
def new_ticket():
    values = {
        "subject": request.form.get("subject", ""),
        "description": request.form.get("description", ""),
        "priority": request.form.get("priority", "normal"),
        "tags": [tag.strip() for tag in request.form.get("tags", "").split(",") if tag.strip()],
    }
    try:
        draft = TicketDraft(**values)
        with transaction() as session:
            row = DeskService(session, g.actor).create_ticket(draft.model_dump())
    except ValidationError:
        return render_template(
            "workspace.html", page="new_ticket", actor=g.actor, values=values,
            error="Check the subject, priority, and tags before saving.",
        ), 422
    except AccessDenied:
        return render_template("workspace.html", page="message", actor=g.actor, message="An agent role is required"), 403
    return redirect(url_for("portal_records.ticket_detail", identifier=row["id"]))


@router.get("/contacts")
@authenticated
def contacts():
    with transaction() as session:
        page = RecordStore(session).list(g.actor.tenant_id, "contact", limit=50)
    return render_template("workspace.html", page="contacts", actor=g.actor, contacts=page.items, total=page.total)


@router.get("/projects")
@authenticated
def projects():
    with transaction() as session:
        rows = RecordStore(session).list(g.actor.tenant_id, "project", limit=50)
        desk = DeskService(session, g.actor)
        summaries = [desk.project_summary(row["id"]) for row in rows.items]
    return render_template("workspace.html", page="projects", actor=g.actor, projects=summaries, total=rows.total)


@router.route("/invoices", methods=["GET"])
@authenticated
def invoices():
    with transaction() as session:
        rows = RecordStore(session).list(g.actor.tenant_id, "invoice", limit=50)
    return render_template("workspace.html", page="invoices", actor=g.actor, invoices=rows.items, total=rows.total)


@router.route("/knowledge", methods=["GET"])
@authenticated
def knowledge():
    query = request.args.get("q", "")[:100]
    with transaction() as session:
        articles = DeskService(session, g.actor).articles(query)[:50]
    return render_template("workspace.html", page="knowledge", actor=g.actor, articles=articles, query=query)
