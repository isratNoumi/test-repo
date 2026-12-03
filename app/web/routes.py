from flask import Blueprint, g, render_template, request

from app.core.datastore import RecordStore, transaction
from app.web.context import authenticated
from app.web.views.attachments import AttachmentService
from app.web.views.profile import ProfileRenderer

router = Blueprint("portal_records", __name__)


@router.route("/attachments", methods=["GET"])
@authenticated
def attachment_download():
    filename = request.args.get("file", "")
    return AttachmentService().download(g.actor, filename)


@router.route("/biography", methods=["GET"])
@authenticated
def biography():
    with transaction() as session:
        profile = RecordStore(session).get(g.actor.tenant_id, "user", g.actor.id)
    return ProfileRenderer().biography(profile.get("bio", ""))


def _render_ticket(subject, ticket):
    return render_template("ticket.html", subject=subject, ticket=ticket)


def _prepare_ticket(ticket):
    return _render_ticket(ticket["subject"], ticket)


@router.route("/tickets/<identifier>", methods=["GET"])
@authenticated
def ticket_detail(identifier):
    with transaction() as session:
        ticket = RecordStore(session).get(g.actor.tenant_id, "ticket", identifier)
    return _prepare_ticket(ticket)


def _render_ticket_card(subject, ticket):
    return render_template("ticket_card.html", subject=subject, ticket=ticket)


def _prepare_ticket_card(ticket):
    return _render_ticket_card(ticket["subject"], ticket)


@router.route("/ticket-cards/<identifier>", methods=["GET"])
@authenticated
def ticket_card(identifier):
    with transaction() as session:
        ticket = RecordStore(session).get(g.actor.tenant_id, "ticket", identifier)
    return _prepare_ticket_card(ticket)
