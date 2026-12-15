from __future__ import annotations

from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Response

from app.core.http import ActorDep, SessionDep
from app.workspace.contracts import (
    AppointmentDraft, AssetAction, AssetDraft, AttachmentDraft, BulkStatusDraft,
    InviteAcceptance, MemberInviteDraft, MemberRoleDraft, NotificationDraft, PresenceDraft,
    QuoteDecision, QuoteDraft, SavedViewDraft, ServicePolicyDraft, TimeBillingDraft,
    TimeEntryDraft, TimerDraft,
)
from app.workspace.service import WorkService

router = APIRouter(prefix="/desk/work", tags=["Workspace management"])


def work_service(actor: ActorDep, session: SessionDep):
    return WorkService(session, actor)


WorkDep = Annotated[WorkService, Depends(work_service)]


@router.post("/time", status_code=201)
def add_time(body: TimeEntryDraft, work: WorkDep):
    return work.add_time(body.model_dump(mode="json"))


@router.get("/time")
def time_summary(work: WorkDep, ticket_id: str | None = None, user_id: str | None = None):
    return work.time_summary(ticket_id, user_id)


@router.delete("/time/{identifier}", status_code=204)
def delete_time(identifier: str, work: WorkDep):
    work.remove_time(identifier)


@router.post("/time/bill", status_code=201)
def bill_time(body: TimeBillingDraft, work: WorkDep):
    return work.bill_time(body.contact_id, body.ticket_ids, body.hourly_rate, body.currency)


@router.post("/timers", status_code=201)
def start_timer(body: TimerDraft, work: WorkDep):
    return work.start_timer(body.model_dump())


@router.get("/timers/current")
def current_timer(work: WorkDep):
    return work.current_timer()


@router.post("/timers/{identifier}/stop")
def stop_timer(identifier: str, work: WorkDep):
    return work.stop_timer(identifier)


@router.post("/assets", status_code=201)
def register_asset(body: AssetDraft, work: WorkDep):
    return work.register_asset(body.model_dump(mode="json"))


@router.get("/assets")
def list_assets(work: WorkDep, state: str | None = None, category: str | None = None):
    return work.assets(state, category)


@router.get("/assets/warranty")
def warranty_report(work: WorkDep, days: int = Query(30, ge=1, le=365)):
    return work.warranty_report(days)


@router.get("/assets/{identifier}")
def asset_detail(identifier: str, work: WorkDep):
    return work.asset_detail(identifier)


@router.post("/assets/{identifier}/actions")
def asset_action(identifier: str, body: AssetAction, work: WorkDep):
    return work.asset_action(identifier, body.action, body.user_id, body.note)


@router.post("/quotes", status_code=201)
def create_quote(body: QuoteDraft, work: WorkDep):
    return work.create_quote(body.model_dump(mode="json"))


@router.post("/quotes/{identifier}/send")
def send_quote(identifier: str, work: WorkDep):
    return work.send_quote(identifier)


@router.post("/quotes/{identifier}/decision")
def quote_decision(identifier: str, body: QuoteDecision, work: WorkDep):
    return work.decide_quote(identifier, body.decision, body.note)


@router.post("/quotes/{identifier}/invoice", status_code=201)
def convert_quote(identifier: str, work: WorkDep):
    return work.convert_quote(identifier)


@router.post("/appointments", status_code=201)
def create_appointment(body: AppointmentDraft, work: WorkDep):
    return work.schedule_appointment(body.model_dump(mode="json"))


@router.put("/appointments/{identifier}")
def reschedule_appointment(identifier: str, body: AppointmentDraft, work: WorkDep):
    return work.reschedule_appointment(identifier, body.model_dump(mode="json"))


@router.post("/appointments/{identifier}/complete")
def complete_appointment(identifier: str, work: WorkDep):
    return work.finish_appointment(identifier, "completed")


@router.post("/appointments/{identifier}/cancel")
def cancel_appointment(identifier: str, work: WorkDep):
    return work.finish_appointment(identifier, "cancelled")


@router.get("/calendar")
def calendar(work: WorkDep, start: str, end: str, user_id: str | None = None):
    return work.calendar(start, end, user_id)


@router.post("/notifications", status_code=201)
def notify(body: NotificationDraft, work: WorkDep):
    return work.notify(body.model_dump())


@router.get("/notifications")
def notifications(work: WorkDep, unread_only: bool = False):
    return work.notifications(unread_only)


@router.post("/notifications/read")
def acknowledge_all(work: WorkDep):
    return work.acknowledge_all()


@router.post("/notifications/{identifier}/read")
def acknowledge_notification(identifier: str, work: WorkDep):
    return work.acknowledge(identifier)


@router.post("/views", status_code=201)
def save_view(body: SavedViewDraft, work: WorkDep):
    return work.save_view(body.model_dump())


@router.get("/views")
def list_views(work: WorkDep):
    return work.views()


@router.get("/views/{identifier}/tickets")
def run_view(identifier: str, work: WorkDep):
    return work.run_view(identifier)


@router.delete("/views/{identifier}", status_code=204)
def delete_view(identifier: str, work: WorkDep):
    work.delete_view(identifier)


@router.put("/service-policy")
def configure_policy(body: ServicePolicyDraft, work: WorkDep):
    return work.configure_policy(body.model_dump())


@router.get("/tickets/{identifier}/targets")
def ticket_targets(identifier: str, work: WorkDep):
    return work.ticket_targets(identifier)


@router.get("/queue-health")
def queue_health(work: WorkDep):
    return work.queue_health()


@router.post("/members/invites", status_code=201)
def invite_member(body: MemberInviteDraft, work: WorkDep):
    return work.invite_member(body.model_dump())


@router.post("/members/invites/{identifier}/accept")
def accept_invitation(identifier: str, body: InviteAcceptance, work: WorkDep):
    return work.accept_member_invite(identifier, body.token)


@router.post("/members/invites/{identifier}/cancel")
def cancel_invitation(identifier: str, work: WorkDep):
    return work.cancel_member_invite(identifier)


@router.put("/members/{identifier}/role")
def change_member_role(identifier: str, body: MemberRoleDraft, work: WorkDep):
    return work.change_member_role(identifier, body.role)


@router.put("/presence")
def set_presence(body: PresenceDraft, work: WorkDep):
    return work.set_presence(body.model_dump())


@router.get("/presence")
def team_presence(work: WorkDep):
    return work.team_presence()


@router.post("/tickets/bulk-status")
def bulk_status(body: BulkStatusDraft, work: WorkDep):
    return work.bulk_status(body.ticket_ids, body.status, body.reason)


@router.post("/attachments", status_code=201)
def create_attachment(body: AttachmentDraft, work: WorkDep):
    return work.save_attachment(body.model_dump())


@router.get("/attachments/{identifier}/content")
def attachment_content(identifier: str, work: WorkDep):
    row, content = work.attachment_content(identifier)
    filename = quote(row["name"], safe="")
    return Response(content, media_type="application/octet-stream", headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{filename}",
        "X-Content-Type-Options": "nosniff",
    })


@router.delete("/attachments/{identifier}", status_code=204)
def delete_attachment(identifier: str, work: WorkDep):
    work.remove_attachment(identifier)
