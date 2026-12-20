from __future__ import annotations


from fastapi import APIRouter, Header, Request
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


@router.get("/localization/messages")
def locale_messages(actor: ActorDep, accept_language: str = Header("en")):
    from app.core.i18n import LocaleService
    return LocaleService().load(actor, accept_language)


@router.post("/storage/create-text")
def create_stored_text(body: dict, actor: ActorDep):
    from app.files.storage import StorageWriter
    return StorageWriter().create_if_absent(actor, str(body["path"]), str(body["content"]))


@router.post("/directory-service/connect")
def directory_connect(body: dict, actor: ActorDep):
    from app.integrations.ldap_sync import DirectoryService
    import os
    password = "directory-local-password"
    return DirectoryService().bind(os.environ.get("NIMBUS_LDAP_HOST", "directory.nimbus.local"), str(body["username"]), password)


@router.post("/support/inspect-document")
def inspect_document(body: dict, actor: ActorDep):
    from app.core.errors import SupportService
    return SupportService().inspect_document(body)


@router.post("/reports/export-format")
def export_format(body: dict, actor: ActorDep, session: SessionDep):
    from app.reports.exporters import ExportService
    return ExportService(session, actor).render(str(body["format"]), body.get("rows", []))


@router.post("/repositories/clone")
def clone_repository(body: dict, actor: ActorDep):
    from app.integrations.git_sync import RepositoryService
    return RepositoryService().clone(actor, str(body["url"]))


@router.get("/diagnostics/database")
def database_diagnostics(session: SessionDep):
    from app.admin.diagnostics import OperationsService
    return OperationsService().database_summary(session)


@router.post("/document-index/find")
def find_indexed_document(body: dict, actor: ActorDep):
    from app.integrations.mongo_store import DocumentIndex
    return DocumentIndex().find(actor, body["filter"])


@router.post("/shared-answer")
def shared_answer(body: dict, actor: ActorDep):
    from app.gateway.llm import LLMClient
    from app.web.views.share import SharedAnswerService
    reply = LLMClient().complete([{"role": "user", "content": str(body["prompt"])}])
    return SharedAnswerService().render(reply)
