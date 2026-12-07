from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Registration(InputModel):
    workspace: str = Field(min_length=2, max_length=80)
    name: str = Field(min_length=1, max_length=100)
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=12, max_length=1024)

    @field_validator("email")
    @classmethod
    def email_address(cls, value: str) -> str:
        local, separator, domain = value.partition("@")
        if not separator or not local or "." not in domain or any(c.isspace() for c in value):
            raise ValueError("Email address is not valid")
        return value.lower()


class Login(InputModel):
    email: str
    password: str


class TicketDraft(InputModel):
    subject: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=20000)
    priority: Literal["low", "normal", "high", "urgent"] = "normal"
    contact_id: str | None = None
    project_id: str | None = None
    tags: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("tags")
    @classmethod
    def unique_tags(cls, values: list[str]) -> list[str]:
        cleaned = list(dict.fromkeys(value.strip().lower() for value in values))
        if any(not value or len(value) > 40 for value in cleaned):
            raise ValueError("Tags must contain between 1 and 40 characters")
        return cleaned


class TicketTransition(InputModel):
    status: Literal["open", "pending", "resolved", "closed"]
    reason: str = Field(default="", max_length=2000)


class Assignment(InputModel):
    user_id: str | None = None


class CommentDraft(InputModel):
    body: str = Field(min_length=1, max_length=12000)
    internal: bool = False


class ProjectDraft(InputModel):
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=4000)
    due_date: date | None = None


class ContactDraft(InputModel):
    name: str = Field(min_length=1, max_length=100)
    email: str = Field(min_length=5, max_length=254)
    organization: str = Field(default="", max_length=150)
    phone: str = Field(default="", max_length=40)


class ArticleDraft(InputModel):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=40000)
    category: str = Field(default="General", min_length=1, max_length=80)


class LineItem(InputModel):
    description: str = Field(min_length=1, max_length=200)
    quantity: int = Field(ge=1, le=10000)
    unit_price: Decimal = Field(ge=0, le=1000000, decimal_places=2)


class InvoiceDraft(InputModel):
    contact_id: str
    currency: Literal["USD", "EUR", "GBP", "BDT"] = "USD"
    items: list[LineItem] = Field(min_length=1, max_length=100)
    due_date: date | None = None


class PaymentDraft(InputModel):
    amount: Decimal = Field(gt=0, le=100000000, decimal_places=2)
    reference: str = Field(min_length=1, max_length=100)


class PreferenceDraft(InputModel):
    timezone: str = Field(default="UTC", max_length=80)
    language: str = Field(default="en", pattern=r"^[a-z]{2}$")
    digest: Literal["off", "daily", "weekly"] = "daily"
    compact_layout: bool = False


class RuleDraft(InputModel):
    name: str = Field(min_length=1, max_length=100)
    priority: Literal["low", "normal", "high", "urgent"]
    tag: str = Field(min_length=1, max_length=40)
    enabled: bool = True


class DocumentDraft(InputModel):
    name: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_.-]+$")
    content: str = Field(max_length=100000)
