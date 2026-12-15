from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import Field, field_validator

from app.core.schemas import InputModel, LineItem


class TimeEntryDraft(InputModel):
    ticket_id: str
    minutes: int = Field(ge=1, le=1440)
    description: str = Field(min_length=1, max_length=2000)
    billable: bool = True
    worked_on: date


class TimerDraft(InputModel):
    ticket_id: str
    description: str = Field(default="", max_length=2000)
    billable: bool = True


class AssetDraft(InputModel):
    name: str = Field(min_length=1, max_length=100)
    serial: str = Field(min_length=1, max_length=100)
    category: Literal["computer", "phone", "printer", "network", "furniture", "other"]
    purchased_on: date | None = None
    warranty_until: date | None = None
    notes: str = Field(default="", max_length=4000)


class AssetAction(InputModel):
    action: Literal["assign", "return", "repair", "restore", "retire"]
    user_id: str | None = None
    note: str = Field(default="", max_length=2000)


class QuoteDraft(InputModel):
    contact_id: str
    currency: Literal["USD", "EUR", "GBP", "BDT"] = "USD"
    items: list[LineItem] = Field(min_length=1, max_length=100)
    tax_percent: Decimal = Field(default=Decimal("0"), ge=0, le=100, decimal_places=2)
    valid_until: date
    terms: str = Field(default="", max_length=4000)


class QuoteDecision(InputModel):
    decision: Literal["accept", "decline"]
    note: str = Field(default="", max_length=2000)


class AppointmentDraft(InputModel):
    title: str = Field(min_length=1, max_length=150)
    starts_at: datetime
    ends_at: datetime
    assigned_to: str
    ticket_id: str | None = None
    contact_id: str | None = None
    location: str = Field(default="", max_length=300)

    @field_validator("starts_at", "ends_at")
    @classmethod
    def timezone_required(cls, value):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Appointments need an explicit timezone")
        return value


class NotificationDraft(InputModel):
    user_id: str
    title: str = Field(min_length=1, max_length=150)
    body: str = Field(max_length=4000)
    ticket_id: str | None = None


class SavedViewDraft(InputModel):
    name: str = Field(min_length=1, max_length=80)
    statuses: list[Literal["open", "pending", "resolved", "closed"]] = Field(default_factory=list, max_length=4)
    priorities: list[Literal["low", "normal", "high", "urgent"]] = Field(default_factory=list, max_length=4)
    tags: list[str] = Field(default_factory=list, max_length=20)
    assigned_to_me: bool = False
    shared: bool = False
    sort: Literal["newest", "oldest", "priority"] = "newest"


class ServicePolicyDraft(InputModel):
    name: str = Field(min_length=1, max_length=80)
    priority: Literal["low", "normal", "high", "urgent"]
    response_minutes: int = Field(ge=1, le=43200)
    resolution_minutes: int = Field(ge=1, le=86400)
    weekdays: list[int] = Field(default=[0, 1, 2, 3, 4], min_length=1, max_length=7)
    start_hour: int = Field(default=9, ge=0, le=23)
    end_hour: int = Field(default=17, ge=1, le=24)
    timezone: str = Field(default="UTC", max_length=80)

    @field_validator("weekdays")
    @classmethod
    def valid_weekdays(cls, values):
        if any(value < 0 or value > 6 for value in values):
            raise ValueError("Weekdays must be between zero and six")
        return sorted(set(values))


class MemberInviteDraft(InputModel):
    email: str = Field(min_length=5, max_length=254)
    role: Literal["agent", "viewer"] = "viewer"
    name: str = Field(min_length=1, max_length=100)


class MemberRoleDraft(InputModel):
    role: Literal["admin", "agent", "viewer"]


class PresenceDraft(InputModel):
    status: Literal["available", "busy", "away", "offline"]
    message: str = Field(default="", max_length=200)


class BulkStatusDraft(InputModel):
    ticket_ids: list[str] = Field(min_length=1, max_length=100)
    status: Literal["open", "pending", "resolved", "closed"]
    reason: str = Field(default="", max_length=2000)


class AttachmentDraft(InputModel):
    ticket_id: str
    name: str = Field(min_length=1, max_length=150)
    content_base64: str = Field(max_length=2800000)
    content_type: Literal["text/plain", "application/pdf"]


class TimeBillingDraft(InputModel):
    contact_id: str
    ticket_ids: list[str] = Field(min_length=1, max_length=100)
    hourly_rate: Decimal = Field(gt=0, le=100000, decimal_places=2)
    currency: Literal["USD", "EUR", "GBP", "BDT"] = "USD"


class InviteAcceptance(InputModel):
    token: str = Field(min_length=20, max_length=200)
