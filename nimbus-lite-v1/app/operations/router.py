from __future__ import annotations

from collections.abc import Callable, Coroutine
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.routing import APIRoute
from pydantic import Field, ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.datastore import session_dependency
from app.core.domain import AccessDenied, Actor, InvalidOperation, MissingRecord
from app.core.identity import require_actor
from app.operations.foundation import Identifier, Kind, Model, Pagination, ReasonInput, RevisionInput
from app.operations.governance import Configuration, ConfigurationDraft, ConfigurationProposal, ConfigurationRevision, GovernanceService, HoldDraft, LegalHold, RetentionDraft, RetentionPolicy, RetentionRevision


class OperationsRoute(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Coroutine[object, object, Response]]:
        handler = super().get_route_handler()

        async def route(request: Request) -> Response:
            try:
                return await handler(request)
            except AccessDenied:
                raise HTTPException(403, "Operation is not permitted") from None
            except MissingRecord:
                raise HTTPException(404, "Resource not found") from None
            except InvalidOperation as error:
                raise HTTPException(409, str(error)) from None
            except ValidationError:
                raise HTTPException(422, "Operation data failed validation") from None
            except IntegrityError:
                raise HTTPException(409, "Resource conflicts with an existing operation") from None

        return route


router = APIRouter(
    prefix="/desk/operations",
    tags=["Operations"],
    route_class=OperationsRoute,
    dependencies=[Depends(require_actor)],
)
SessionDependency = Annotated[Session, Depends(session_dependency)]
ActorDependency = Annotated[Actor, Depends(require_actor)]


def governance_service(
    session: SessionDependency,
    actor: ActorDependency,
) -> GovernanceService:
    return GovernanceService(session, actor)


GovernanceDependency = Annotated[GovernanceService, Depends(governance_service)]


def pagination(
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> Pagination:
    return Pagination(offset=offset, limit=limit)


PageDependency = Annotated[Pagination, Depends(pagination)]


class DatedRevision(RevisionInput):
    on: date


class DatedReason(ReasonInput):
    on: date


class ExpiryBatch(Model):
    at: datetime | None = None
    limit: int = Field(default=100, ge=1, le=100)


class RollbackInput(ReasonInput):
    historical_revision_id: Identifier


@router.get("/audit")
def list_audit_events(
    service: GovernanceDependency,
    page: PageDependency,
) -> dict[str, object]:
    return dict(service.audit_events(page))


@router.get("/audit/resources/{kind}/{resource_id}")
def get_resource_audit(
    kind: Kind,
    resource_id: Identifier,
    service: GovernanceDependency,
    page: PageDependency,
) -> dict[str, object]:
    return dict(service.resource_audit(kind, resource_id, page))


@router.get("/audit/summary")
def get_audit_summary(
    start: datetime,
    end: datetime,
    service: GovernanceDependency,
) -> dict[str, object]:
    return dict(service.audit_summary(start, end))


@router.post("/configurations", status_code=201)
def create_configuration(
    draft: ConfigurationDraft,
    service: GovernanceDependency,
) -> Configuration:
    return service.create_configuration(draft)


@router.get("/configurations/{configuration_id}")
def get_configuration(
    configuration_id: Identifier,
    service: GovernanceDependency,
) -> Configuration:
    return service.configuration(configuration_id)


@router.post("/configurations/{configuration_id}/proposals", status_code=201)
def propose_configuration(
    configuration_id: Identifier,
    draft: ConfigurationProposal,
    service: GovernanceDependency,
) -> ConfigurationRevision:
    return service.propose_configuration(configuration_id, draft)


@router.get("/configurations/{configuration_id}/history")
def configuration_history(
    configuration_id: Identifier,
    service: GovernanceDependency,
) -> dict[str, object]:
    return dict(service.configuration_history(configuration_id))


@router.post("/configuration-revisions/{revision_id}/approve")
def approve_configuration(
    revision_id: Identifier,
    draft: RevisionInput,
    service: GovernanceDependency,
) -> ConfigurationRevision:
    return service.approve_configuration(revision_id, draft.revision)


@router.post("/configuration-revisions/{revision_id}/activate")
def activate_configuration(
    revision_id: Identifier,
    draft: RevisionInput,
    service: GovernanceDependency,
) -> Configuration:
    return service.activate_configuration(revision_id, draft.revision)


@router.post("/configuration-revisions/{revision_id}/reject")
def reject_configuration(
    revision_id: Identifier,
    draft: ReasonInput,
    service: GovernanceDependency,
) -> ConfigurationRevision:
    return service.reject_configuration(revision_id, draft.revision, draft.reason)


@router.get("/configuration-comparison")
def compare_configuration_revisions(
    first_id: Identifier,
    second_id: Identifier,
    service: GovernanceDependency,
) -> dict[str, object]:
    return dict(service.compare_revisions(first_id, second_id))


@router.post("/configurations/{configuration_id}/rollback-proposals", status_code=201)
def propose_configuration_rollback(
    configuration_id: Identifier,
    draft: RollbackInput,
    service: GovernanceDependency,
) -> ConfigurationRevision:
    return service.propose_rollback(
        configuration_id,
        draft.historical_revision_id,
        draft.revision,
        draft.reason,
    )


@router.post("/retention-policies", status_code=201)
def create_retention_policy(
    draft: RetentionDraft,
    service: GovernanceDependency,
) -> RetentionPolicy:
    return service.create_retention(draft)


@router.get("/retention-policies/{policy_id}")
def get_retention_policy(
    policy_id: Identifier,
    service: GovernanceDependency,
) -> RetentionPolicy:
    return service.retention_policy(policy_id)


@router.put("/retention-policies/{policy_id}")
def revise_retention_policy(
    policy_id: Identifier,
    draft: RetentionRevision,
    service: GovernanceDependency,
) -> RetentionPolicy:
    return service.revise_retention(policy_id, draft)


@router.post("/holds", status_code=201)
def place_legal_hold(
    draft: HoldDraft,
    service: GovernanceDependency,
) -> LegalHold:
    return service.place_hold(draft)


@router.get("/holds/{hold_id}")
def get_legal_hold(
    hold_id: Identifier,
    service: GovernanceDependency,
) -> LegalHold:
    return service.legal_hold(hold_id)


@router.post("/holds/{hold_id}/release")
def release_legal_hold(
    hold_id: Identifier,
    draft: ReasonInput,
    service: GovernanceDependency,
) -> LegalHold:
    return service.release_hold(hold_id, draft.revision, draft.reason)


