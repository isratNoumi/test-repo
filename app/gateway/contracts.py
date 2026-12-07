from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class ChatInput(BaseModel):
    message: str = Field(min_length=1, max_length=24_000)
    persona: str = Field(default="You help the Nimbus Desk support team.", max_length=8000)
    language: str = Field(default="English", min_length=1, max_length=1000)
    max_tokens: int | None = 256
    conversation_id: str | None = None
    mode: str = "text"


class FunctionInput(BaseModel):
    function_call: dict[str, Any]


class TextInput(BaseModel):
    text: str = Field(min_length=1, max_length=64_000)


class ToolInput(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    arguments: dict[str, Any] = Field(default_factory=dict)


class BatchInput(BaseModel):
    prompts: list[str]
    model: str | None = None


class ProviderInput(BaseModel):
    api_base: str
    api_key: str = "local-key"
    model: str = "nimbus-local"
    prompt: str = "Hello"


class ConversationCreate(BaseModel):
    title: str = Field(default="New conversation", min_length=1, max_length=200)
    labels: list[str] = Field(default_factory=list, max_length=12)


class ConversationPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    status: Literal["open", "archived"] | None = None
    labels: list[str] | None = Field(default=None, max_length=12)


class MessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=24_000)
    parent_id: str | None = None
    idempotency_key: str | None = Field(default=None, max_length=100)


class DocumentCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=128_000)
    tags: list[str] = Field(default_factory=list, max_length=20)
    source: str = Field(default="manual", max_length=200)


class SearchInput(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    limit: int = Field(default=5, ge=1, le=20)
    tags: list[str] = Field(default_factory=list)
    tenant_id: str | None = None


class FeedbackInput(BaseModel):
    message_id: str
    rating: Literal[-1, 1]
    note: str = Field(default="", max_length=2000)


class WorkflowCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    steps: list[dict[str, Any]] = Field(min_length=1, max_length=12)
    description: str = Field(default="", max_length=2000)


class RunCreate(BaseModel):
    inputs: dict[str, str] = Field(default_factory=dict)
    idempotency_key: str | None = Field(default=None, max_length=100)
