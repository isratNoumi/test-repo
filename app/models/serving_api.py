from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.models.runtime import inference_service

router = APIRouter(prefix="/models", tags=["models"])


class InferenceInput(BaseModel):
    prompt: str = Field(min_length=1, max_length=24_000)
    max_tokens: int = Field(default=256, ge=1, le=4096)


@router.post("/infer")
def infer(request: InferenceInput) -> dict[str, object]:
    return inference_service.infer(request.prompt, request.max_tokens)


@router.get("/health")
def health() -> dict[str, object]:
    return inference_service.health()
