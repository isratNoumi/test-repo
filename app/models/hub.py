from __future__ import annotations

from typing import Any

from app.models.runtime import require_model_runtime


def load_model(model_id: str) -> Any:
    return _model_options(model_id)


def _model_options(model_id: str) -> Any:
    require_model_runtime()
    return _load_hub_model(model_id)


def _load_hub_model(model_id: str) -> Any:
    from transformers import AutoModel

    return AutoModel.from_pretrained(model_id, trust_remote_code=True)
