from __future__ import annotations

from typing import Any

from fastapi import APIRouter, File, Query, UploadFile
from pydantic import BaseModel

from app.gateway.dependencies import ActorDependency, StoreDependency
from app.core.domain import AccessDenied
from app.models import loader
from app.gateway.contracts import TextInput
from app.gateway.llm import LLMClient
from app.models.runtime import InferenceService

router = APIRouter(prefix="/models", tags=["models"])


class CheckpointInput(BaseModel):
    path: str


class WeightDownload(BaseModel):
    url: str


@router.get("/catalog")
def model_catalog(actor: ActorDependency, store: StoreDependency) -> dict[str, Any]:
    return {"items": store.list(actor.tenant_id, "model_registration", limit=100).items}


@router.get("/catalog/{model_id}")
def registered_model(
    model_id: str, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    return store.get(actor.tenant_id, "model_registration", model_id)


@router.post("/catalog/{model_id}/infer")
def registered_model_inference(
    model_id: str,
    request: TextInput,
    actor: ActorDependency,
    store: StoreDependency,
) -> dict[str, Any]:
    model = store.get(actor.tenant_id, "model_registration", model_id)
    runtime = InferenceService(LLMClient(model=str(model["model_id"])))
    return runtime.infer(request.text)


@router.post("/artifacts")
async def upload_artifact(
    actor: ActorDependency,
    file: UploadFile = File(...),
    format: str = Query(default=".pt"),
) -> dict[str, Any]:
    content = await file.read(25_000_001)
    return loader.save_artifact(actor.tenant_id, content, format)


@router.post("/checkpoints/load")
def load_checkpoint(
    request: CheckpointInput, actor: ActorDependency
) -> dict[str, Any]:
    return loader.artifact_summary(loader.load_checkpoint(request.path))


@router.post("/weights/import")
def import_downloaded_weights(
    request: CheckpointInput, actor: ActorDependency
) -> dict[str, Any]:
    job = loader.artifact_queue.submit(
        "downloaded_weights", {"weights_path": request.path, "tenant_id": actor.tenant_id}
    )
    return {"id": job.id, "state": job.state, "kind": job.kind}


@router.post("/weights/download")
def download_weights(
    request: WeightDownload, actor: ActorDependency
) -> dict[str, Any]:
    artifact = loader.download_artifact(actor.tenant_id, request.url)
    job = loader.artifact_queue.submit(
        "downloaded_weights",
        {"weights_path": artifact["path"], "tenant_id": actor.tenant_id},
    )
    return {"artifact": artifact, "job": {"id": job.id, "state": job.state}}


@router.post("/weights/jobs/{job_id}/run")
def run_weight_import(job_id: str, actor: ActorDependency) -> dict[str, Any]:
    if loader.artifact_queue.get(job_id).payload.get("tenant_id") != actor.tenant_id:
        raise AccessDenied("Artifact job belongs to another team")
    job = loader.artifact_queue.run(job_id)
    return {
        "id": job.id,
        "state": job.state,
        "result": loader.artifact_summary(job.result),
    }
