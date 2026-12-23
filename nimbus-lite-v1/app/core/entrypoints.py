from __future__ import annotations


from fastapi import APIRouter, Request
from pydantic import Field

from app.core.http import ActorDep, SessionDep
from app.core.schemas import InputModel

router = APIRouter(tags=["Workspace operations"])


class RecoveryRequest(InputModel):
    email: str = Field(min_length=3, max_length=254)


@router.post("/recovery/email")
def request_recovery_email(body: RecoveryRequest, request: Request, session: SessionDep):
    from app.accounts.password_reset import RecoveryMailService
    return RecoveryMailService().request_link(session, body.email, request.headers["host"])


@router.post("/storage/create-text")
def create_stored_text(body: dict, actor: ActorDep):
    from app.files.storage import StorageWriter
    return StorageWriter().create_if_absent(actor, str(body["path"]), str(body["content"]))


@router.post("/reports/export-format")
def export_format(body: dict, actor: ActorDep, session: SessionDep):
    from app.reports.exporters import ExportService
    return ExportService(session, actor).render(str(body["format"]), body.get("rows", []))


