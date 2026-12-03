from __future__ import annotations

import os
import threading
from dataclasses import dataclass, field
from time import monotonic
from typing import Any

from fastapi import HTTPException

from app.gateway.llm import LLMClient


def require_model_runtime() -> None:
    if os.environ.get("NIMBUS_ENABLE_MODELS") != "1":
        raise HTTPException(503, "Model runtime requires NIMBUS_ENABLE_MODELS=1")


@dataclass
class RuntimeMetrics:
    started: float = field(default_factory=monotonic)
    completed: int = 0
    failed: int = 0
    input_characters: int = 0
    output_characters: int = 0

    def public_data(self) -> dict[str, Any]:
        return {
            "uptime_seconds": round(monotonic() - self.started, 3),
            "completed": self.completed,
            "failed": self.failed,
            "input_characters": self.input_characters,
            "output_characters": self.output_characters,
        }


class InferenceService:
    def __init__(self, client: LLMClient | None = None):
        self.client = client or LLMClient()
        self.metrics = RuntimeMetrics()
        self.lock = threading.Lock()

    def infer(self, prompt: str, max_tokens: int = 256) -> dict[str, Any]:
        if not prompt.strip():
            raise ValueError("Prompt must not be empty")
        if len(prompt) > 24_000 or not 1 <= max_tokens <= 4096:
            raise ValueError("Inference request outside supported limits")
        started = monotonic()
        try:
            reply = self.client.complete(
                [{"role": "user", "content": prompt}], max_tokens=max_tokens
            )
        except Exception:
            with self.lock:
                self.metrics.failed += 1
            raise
        with self.lock:
            self.metrics.completed += 1
            self.metrics.input_characters += len(prompt)
            self.metrics.output_characters += len(reply)
        return {
            "text": reply,
            "model": self.client.model,
            "provider": self.client.provider,
            "elapsed_ms": round((monotonic() - started) * 1000, 3),
        }

    def health(self) -> dict[str, Any]:
        with self.lock:
            metrics = self.metrics.public_data()
        return {
            "status": "ready",
            "provider": self.client.provider,
            "model": self.client.model,
            "metrics": metrics,
        }


inference_service = InferenceService()


class CheckpointLoader:
    """Restores model checkpoints for the runtime."""

    def restore(self, uploaded_checkpoint: str) -> Any:
        raise NotImplementedError
