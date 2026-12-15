from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.agents.approvals import ApprovalService
from app.agents.workflows import WorkflowService
from app.gateway.contracts import RunCreate, WorkflowCreate
from app.gateway.dependencies import ActorDependency, StoreDependency
from app.gateway.drafts import DraftService
from app.gateway.evaluations import EvaluationService
from app.gateway.templates import PromptTemplateService

router = APIRouter(tags=["assistant workspace"])


class WorkflowRevision(BaseModel):
    steps: list[dict[str, Any]] = Field(min_length=1, max_length=12)


class DraftCreate(BaseModel):
    subject: str = Field(min_length=1, max_length=300)
    customer_text: str = Field(min_length=1, max_length=24_000)
    recipient: str = Field(min_length=3, max_length=300)


class DraftEdit(BaseModel):
    body: str = Field(min_length=1, max_length=32_000)
    subject: str | None = Field(default=None, max_length=300)


class ApprovalReview(BaseModel):
    accepted: bool
    note: str = Field(default="", max_length=2000)


class DeliveryInput(BaseModel):
    approval_id: str


class TemplateCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    policy: str = "support"
    template: str = Field(min_length=1, max_length=16_000)


class TemplateVariables(BaseModel):
    variables: dict[str, str] = Field(default_factory=dict)


class SuiteCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)


class EvaluationExample(BaseModel):
    prompt: str = Field(min_length=1, max_length=24_000)
    expected: str = Field(max_length=8000)
    rules: dict[str, Any] = Field(default_factory=dict)


class EvaluationRun(BaseModel):
    idempotency_key: str | None = None


@router.post("/workflows")
def create_workflow(
    request: WorkflowCreate, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    return WorkflowService(store).create(actor, request.title, request.steps, request.description)


@router.get("/workflows")
def list_workflows(
    actor: ActorDependency,
    store: StoreDependency,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
) -> dict[str, Any]:
    return WorkflowService(store).list(actor, offset, limit)


@router.get("/workflows/statistics")
def workflow_statistics(actor: ActorDependency, store: StoreDependency) -> dict[str, Any]:
    return WorkflowService(store).statistics(actor)


@router.get("/workflows/{workflow_id}")
def workflow_detail(
    workflow_id: str, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    return WorkflowService(store).detail(actor, workflow_id)


@router.put("/workflows/{workflow_id}/steps")
def revise_workflow(
    workflow_id: str,
    request: WorkflowRevision,
    actor: ActorDependency,
    store: StoreDependency,
) -> dict[str, Any]:
    return WorkflowService(store).revise(actor, workflow_id, request.steps)


@router.post("/workflows/{workflow_id}/publish")
def publish_workflow(
    workflow_id: str, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    return WorkflowService(store).publish(actor, workflow_id)


@router.post("/workflows/{workflow_id}/archive")
def archive_workflow(
    workflow_id: str, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    return WorkflowService(store).archive(actor, workflow_id)


@router.post("/workflows/{workflow_id}/runs")
def enqueue_workflow(
    workflow_id: str,
    request: RunCreate,
    actor: ActorDependency,
    store: StoreDependency,
) -> dict[str, Any]:
    return WorkflowService(store).enqueue(
        actor, workflow_id, request.inputs, request.idempotency_key
    )


@router.get("/workflow-runs/{run_id}")
def workflow_run_detail(
    run_id: str, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    return store.get(actor.tenant_id, "workflow_run", run_id)


@router.post("/workflow-runs/{run_id}/start")
def start_workflow_run(
    run_id: str, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    return WorkflowService(store).run(actor, run_id)


@router.post("/workflow-runs/{run_id}/cancel")
def cancel_workflow_run(
    run_id: str, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    return WorkflowService(store).cancel(actor, run_id)


@router.post("/drafts")
def create_draft(
    request: DraftCreate, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    return DraftService(store).create(
        actor, request.subject, request.customer_text, request.recipient
    )


@router.get("/drafts")
def list_drafts(actor: ActorDependency, store: StoreDependency) -> dict[str, Any]:
    return {"items": store.list(actor.tenant_id, "assistant_draft", limit=100).items}


@router.get("/drafts/{draft_id}")
def draft_detail(
    draft_id: str, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    return store.get(actor.tenant_id, "assistant_draft", draft_id)


@router.patch("/drafts/{draft_id}")
def edit_draft(
    draft_id: str,
    request: DraftEdit,
    actor: ActorDependency,
    store: StoreDependency,
) -> dict[str, Any]:
    return DraftService(store).edit(actor, draft_id, request.body, request.subject)


@router.post("/drafts/{draft_id}/submit")
def submit_draft(
    draft_id: str, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    return DraftService(store).submit(actor, draft_id)


@router.post("/drafts/{draft_id}/deliver")
def deliver_draft(
    draft_id: str,
    request: DeliveryInput,
    actor: ActorDependency,
    store: StoreDependency,
) -> dict[str, Any]:
    return DraftService(store).deliver(actor, draft_id, request.approval_id)


@router.get("/approvals")
def list_approvals(
    actor: ActorDependency, store: StoreDependency, state: str | None = None
) -> dict[str, Any]:
    return ApprovalService(store).list(actor, state)


@router.post("/approvals/{approval_id}/review")
def review_approval(
    approval_id: str,
    request: ApprovalReview,
    actor: ActorDependency,
    store: StoreDependency,
) -> dict[str, Any]:
    return ApprovalService(store).review(actor, approval_id, request.accepted, request.note)


@router.post("/approvals/{approval_id}/withdraw")
def withdraw_approval(
    approval_id: str, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    return ApprovalService(store).withdraw(actor, approval_id)


@router.post("/templates")
def create_template(
    request: TemplateCreate, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    return PromptTemplateService(store).create(
        actor, request.title, request.policy, request.template
    )


@router.get("/templates")
def list_templates(actor: ActorDependency, store: StoreDependency) -> dict[str, Any]:
    return PromptTemplateService(store).list(actor)


@router.post("/templates/{template_id}/render")
def render_template(
    template_id: str,
    request: TemplateVariables,
    actor: ActorDependency,
    store: StoreDependency,
) -> dict[str, Any]:
    return PromptTemplateService(store).render(actor, template_id, request.variables)


@router.post("/templates/{template_id}/complete")
def complete_template(
    template_id: str,
    request: TemplateVariables,
    actor: ActorDependency,
    store: StoreDependency,
) -> dict[str, Any]:
    return PromptTemplateService(store).complete(actor, template_id, request.variables)


@router.post("/templates/{template_id}/archive")
def archive_template(
    template_id: str, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    return PromptTemplateService(store).archive(actor, template_id)


@router.post("/evaluations")
def create_evaluation(
    request: SuiteCreate, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    return EvaluationService(store).create_suite(actor, request.title, request.description)


@router.get("/evaluations")
def list_evaluations(actor: ActorDependency, store: StoreDependency) -> dict[str, Any]:
    return {"items": store.list(actor.tenant_id, "evaluation_suite", limit=100).items}


@router.post("/evaluations/{suite_id}/examples")
def add_evaluation_example(
    suite_id: str,
    request: EvaluationExample,
    actor: ActorDependency,
    store: StoreDependency,
) -> dict[str, Any]:
    return EvaluationService(store).add_example(
        actor, suite_id, request.prompt, request.expected, request.rules
    )


@router.get("/evaluations/{suite_id}/examples")
def list_evaluation_examples(
    suite_id: str, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    return {"items": EvaluationService(store).examples(actor, suite_id)}


@router.post("/evaluations/{suite_id}/runs")
def run_evaluation(
    suite_id: str,
    request: EvaluationRun,
    actor: ActorDependency,
    store: StoreDependency,
) -> dict[str, Any]:
    return EvaluationService(store).run(actor, suite_id, request.idempotency_key)


@router.get("/evaluation-runs/{run_id}")
def evaluation_run_detail(
    run_id: str, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    return store.get(actor.tenant_id, "evaluation_run", run_id)


@router.get("/evaluation-runs/{first_id}/compare/{second_id}")
def compare_evaluations(
    first_id: str, second_id: str, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    return EvaluationService(store).compare(actor, first_id, second_id)


@router.post("/evaluations/{suite_id}/archive")
def archive_evaluation(
    suite_id: str, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    return EvaluationService(store).archive(actor, suite_id)
