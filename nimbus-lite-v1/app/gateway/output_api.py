from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter(prefix="/output", tags=["assistant output"])


class QueryInput(BaseModel):
    query: str


class ReportQuestion(BaseModel):
    question: str


