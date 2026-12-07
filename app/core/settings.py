from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

OPENAI_API_KEY = "sk-nimbus-local-development-provider-key"


@dataclass(frozen=True)
class AssistantSettings:
    provider: str
    model: str
    data_directory: Path
    enable_models: bool
    request_timeout: float
    max_context_chars: int
    max_documents: int
    max_history: int
    default_tokens: int
    max_tokens: int
    max_batch_items: int
    max_parallel_jobs: int

    @classmethod
    def from_environment(cls) -> "AssistantSettings":
        return cls(
            provider=os.environ.get("NIMBUS_PROVIDER", "local"),
            model=os.environ.get("NIMBUS_MODEL", "nimbus-local"),
            data_directory=Path(os.environ.get("NIMBUS_DATA_DIR", "var")),
            enable_models=os.environ.get("NIMBUS_ENABLE_MODELS") == "1",
            request_timeout=float(os.environ.get("NIMBUS_REQUEST_TIMEOUT", "15")),
            max_context_chars=24_000,
            max_documents=12,
            max_history=40,
            default_tokens=256,
            max_tokens=4096,
            max_batch_items=20,
            max_parallel_jobs=4,
        )

    def public_data(self) -> dict[str, object]:
        return {
            "provider": self.provider,
            "model": self.model,
            "models_enabled": self.enable_models,
            "context_characters": self.max_context_chars,
            "document_limit": self.max_documents,
            "history_limit": self.max_history,
            "default_tokens": self.default_tokens,
            "token_limit": self.max_tokens,
            "batch_limit": self.max_batch_items,
        }


settings = AssistantSettings.from_environment()
