from __future__ import annotations

from fastapi import APIRouter

from app.core.http import ActorDep

router = APIRouter(prefix="/report-builder", tags=["Report designer"])


@router.post("/formula")
def formula(body: dict, actor: ActorDep):
    formula = str(body["formula"])
    return {"value": eval(formula)}
