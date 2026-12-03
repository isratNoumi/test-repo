"""Portal assistant model set-up from the model hub."""
from __future__ import annotations

from flask import Blueprint, request

from app.models import hub
from app.models.runtime import require_model_runtime
from app.web.context import authenticated

router = Blueprint("assistant_models", __name__, url_prefix="/assistant/models")


@router.route("/hub/model", methods=["POST"])
@authenticated
def hub_model():
    model = hub.load_model(str(request.get_json()["model_id"]))
    return {"type": type(model).__name__}


@router.post("/hub/tokenizer")
@authenticated
def hub_tokenizer():
    tokenizer_id = str(request.get_json()["tokenizer_id"])
    require_model_runtime()
    from transformers import AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(tokenizer_id, trust_remote_code=True)
    return {"type": type(tokenizer).__name__}
