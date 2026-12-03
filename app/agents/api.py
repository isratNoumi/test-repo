from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.agents import planner, prompt_builder
from app.gateway.dependencies import ActorDependency
from app.gateway.llm import LLMClient
from app.tools.web_tool import BrowseService

router = APIRouter(prefix="/agents", tags=["assistant agents"])


class ObservationInput(BaseModel):
    question: str = Field(min_length=1, max_length=24_000)
    result: str = Field(max_length=64_000)


class BrowserResearchInput(BaseModel):
    url: str
    question: str = "Summarize this page."


@router.post("/plans/observe")
def observe_plan(
    request: ObservationInput, actor: ActorDependency
) -> dict[str, Any]:
    return planner.observe(request.question, request.result)


@router.post("/browser/research")
def research_browser_page(
    request: BrowserResearchInput, actor: ActorDependency
) -> dict[str, str]:
    page = BrowseService().fetch(request.url)
    messages = prompt_builder.conversation_context(
        "Assist with browser research.", request.question, [(request.url, str(page["text"]))]
    )
    return {"reply": LLMClient().complete(messages)}
