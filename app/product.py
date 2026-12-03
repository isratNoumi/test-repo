from __future__ import annotations

import secrets
import json
from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session
from sqlalchemy import select

from app.core.datastore import Record, RecordStore, session_dependency
from app.core.domain import InvalidOperation
from app.core.domain import Actor
from app.core.identity import authenticate, create_session, hash_password, public_profile, require_actor
from app.core.schemas import (
    ArticleDraft, Assignment, CommentDraft, ContactDraft, DocumentDraft, InvoiceDraft,
    Login, PaymentDraft, PreferenceDraft, ProjectDraft, Registration, RuleDraft,
    TicketDraft, TicketTransition,
)
from app.core.services import DeskService

router = APIRouter(prefix="/desk", tags=["Workspace"])
SessionDep = Annotated[Session, Depends(session_dependency)]
ActorDep = Annotated[Actor, Depends(require_actor)]


def service(session: SessionDep, actor: ActorDep):
    return DeskService(session, actor)


ServiceDep = Annotated[DeskService, Depends(service)]


@router.post("/register", status_code=201)
def register(body: Registration, session: SessionDep):
    users = session.scalars(select(Record).where(Record.kind == "user")).all()
    if any(json.loads(user.payload).get("email") == body.email for user in users):
        raise InvalidOperation("This email is already registered")
    tenant_id = secrets.token_hex(12)
    store = RecordStore(session)
    tenant = store.create(tenant_id, "workspace", {"name": body.workspace}, tenant_id)
    user = store.create(
        tenant_id, "user",
        {"name": body.name, "email": body.email, "role": "admin", "password_hash": hash_password(body.password)},
    )
    actor = Actor(str(user["id"]), tenant_id, body.email, "admin")
    return {"workspace": tenant, "user": public_profile(user), "token": create_session(session, actor)}


@router.post("/login")
def login(body: Login, session: SessionDep):
    actor = authenticate(body.email, body.password, session)
    return {"token": create_session(session, actor), "user": asdict(actor)}


@router.get("/me")
def me(actor: ActorDep):
    return asdict(actor)


@router.get("/dashboard")
def dashboard(desk: ServiceDep):
    return desk.dashboard()


@router.post("/tickets", status_code=201)
def create_ticket(body: TicketDraft, desk: ServiceDep):
    return desk.create_ticket(body.model_dump(mode="json"))


@router.get("/tickets")
def list_tickets(desk: ServiceDep, status: str | None = None, priority: str | None = None,
                 tag: str | None = None, offset: int = Query(0, ge=0), limit: int = Query(25, ge=1, le=100)):
    return desk.tickets(status, priority, tag, offset, limit)


@router.get("/tickets/{identifier}")
def ticket(identifier: str, desk: ServiceDep):
    return desk.ticket(identifier)


@router.post("/tickets/{identifier}/status")
def transition(identifier: str, body: TicketTransition, desk: ServiceDep):
    return desk.transition(identifier, body.status, body.reason)


@router.post("/tickets/{identifier}/assignment")
def assign(identifier: str, body: Assignment, desk: ServiceDep):
    return desk.assign(identifier, body.user_id)


@router.post("/tickets/{identifier}/comments", status_code=201)
def comment(identifier: str, body: CommentDraft, desk: ServiceDep):
    return desk.comment(identifier, body.body, body.internal)


@router.post("/projects", status_code=201)
def create_project(body: ProjectDraft, desk: ServiceDep):
    return desk.create_project(body.model_dump(mode="json"))


@router.get("/projects/{identifier}")
def project(identifier: str, desk: ServiceDep):
    return desk.project_summary(identifier)


@router.post("/projects/{identifier}/archive")
def archive(identifier: str, desk: ServiceDep):
    return desk.archive_project(identifier)


@router.post("/contacts", status_code=201)
def create_contact(body: ContactDraft, desk: ServiceDep):
    return desk.create_contact(body.model_dump())


@router.get("/contacts/{identifier}")
def contact(identifier: str, desk: ServiceDep):
    return desk.contact_history(identifier)


@router.delete("/contacts/{identifier}", status_code=204)
def delete_contact(identifier: str, desk: ServiceDep):
    desk.delete_contact(identifier)


@router.get("/contacts/{identifier}/balance")
def balance(identifier: str, desk: ServiceDep):
    return desk.balance(identifier)


@router.post("/articles", status_code=201)
def create_article(body: ArticleDraft, desk: ServiceDep):
    return desk.create_article(body.model_dump())


@router.put("/articles/{identifier}")
def revise_article(identifier: str, body: ArticleDraft, desk: ServiceDep):
    return desk.revise_article(identifier, body.model_dump())


@router.post("/articles/{identifier}/publish")
def publish_article(identifier: str, desk: ServiceDep):
    return desk.publish_article(identifier)


@router.get("/articles")
def list_articles(desk: ServiceDep, q: str = "", category: str | None = None):
    return desk.articles(q, category)


@router.post("/invoices", status_code=201)
def create_invoice(body: InvoiceDraft, desk: ServiceDep):
    return desk.create_invoice(body.model_dump(mode="json"))


@router.post("/invoices/{identifier}/issue")
def issue_invoice(identifier: str, desk: ServiceDep):
    return desk.issue_invoice(identifier)


@router.post("/invoices/{identifier}/payments", status_code=201)
def payment(identifier: str, body: PaymentDraft, desk: ServiceDep):
    return desk.record_payment(identifier, body.amount, body.reference)


@router.post("/invoices/{identifier}/void")
def void_invoice(identifier: str, desk: ServiceDep):
    return desk.void_invoice(identifier)


@router.get("/preferences")
def preferences(desk: ServiceDep):
    return desk.preferences()


@router.put("/preferences")
def set_preferences(body: PreferenceDraft, desk: ServiceDep):
    return desk.set_preferences(body.model_dump())


@router.post("/rules", status_code=201)
def create_rule(body: RuleDraft, desk: ServiceDep):
    return desk.create_rule(body.model_dump())


@router.get("/exports/tickets")
def export_tickets(desk: ServiceDep):
    return Response(desk.export_tickets(), media_type="text/csv")


@router.post("/documents", status_code=201)
def create_document(body: DocumentDraft, desk: ServiceDep):
    return desk.save_document(body.name, body.content)


@router.get("/activity")
def activity(desk: ServiceDep, resource_id: str | None = None):
    return desk.activity(resource_id)


@router.get("/search")
def search(desk: ServiceDep, q: str):
    return desk.search(q)
