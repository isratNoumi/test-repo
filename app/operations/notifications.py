from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from datetime import datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import Field, field_validator, model_validator

from app.core.domain import AccessDenied, InvalidOperation, JsonValue
from app.operations.foundation import (
    Entity,
    Identifier,
    Model,
    Note,
    Pagination,
    RevisionInput,
    Service,
    Title,
    aware,
    json_data,
    moment,
    mutation,
    require_role,
)
from app.operations.governance import (
    NotificationConfiguration,
    active_configuration,
)
from app.operations.support import CalendarDraft, local_boundary

Channel = Literal["inbox", "email"]
EventType = Literal[
    "billing_due",
    "subscription_renewed",
    "support_escalated",
    "inventory_low",
    "report_ready",
    "general",
]
DeliveryStatus = Literal[
    "queued",
    "leased",
    "retry",
    "delivered",
    "dead",
    "cancelled",
    "suppressed",
]
TOKEN_PATTERN = re.compile(r"\{\{([a-z_]+)\}\}")
CONTEXT_FIELDS = frozenset(
    {
        "subject",
        "resource_id",
        "report_name",
        "amount",
        "currency",
        "status",
        "queue_name",
        "item_name",
    }
)


class PreferenceDraft(Model):
    channels: list[Channel] = Field(
        default_factory=lambda: ["inbox"],
        max_length=2,
    )
    events: list[EventType] = Field(
        default_factory=lambda: [
            "billing_due",
            "subscription_renewed",
            "support_escalated",
            "inventory_low",
            "report_ready",
            "general",
        ],
        max_length=6,
    )
    email: str | None = Field(default=None, max_length=254)
    timezone: str = Field(default="UTC", min_length=1, max_length=80)
    quiet_start: time | None = None
    quiet_end: time | None = None
    cadence: Literal["immediate", "daily"] = "immediate"
    digest_hour: int = Field(default=9, ge=0, le=23)
    enabled: bool = True

    @field_validator("email")
    @classmethod
    def bounded_address(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}", value):
            raise ValueError("A plain email address is required")
        local, domain = value.rsplit("@", 1)
        if len(local) > 64 or ".." in value or domain.startswith("."):
            raise ValueError("Email address is not valid")
        return f"{local}@{domain.lower()}"

    @field_validator("timezone")
    @classmethod
    def valid_timezone(cls, value: str) -> str:
        return CalendarDraft.recognized_timezone(value)

    @field_validator("quiet_start", "quiet_end")
    @classmethod
    def local_clock(cls, value: time | None) -> time | None:
        if value is not None:
            if value.tzinfo is not None or value.second or value.microsecond:
                raise ValueError("Quiet hours must use local minute precision")
        return value

    @model_validator(mode="after")
    def coherent_preferences(self) -> PreferenceDraft:
        if len(set(self.channels)) != len(self.channels):
            raise ValueError("Channels must be distinct")
        if len(set(self.events)) != len(self.events):
            raise ValueError("Events must be distinct")
        if "email" in self.channels and self.email is None:
            raise ValueError("Email channel requires an address")
        if (self.quiet_start is None) != (self.quiet_end is None):
            raise ValueError("Both quiet-hour boundaries are required")
        if self.quiet_start is not None and self.quiet_start == self.quiet_end:
            raise ValueError("Quiet hours cannot cover the full day")
        return self


class NotificationPreference(Entity):
    recipient_id: Identifier
    channels: list[Channel]
    events: list[EventType]
    email: str | None
    timezone: str
    quiet_start: time | None
    quiet_end: time | None
    cadence: Literal["immediate", "daily"]
    digest_hour: int
    enabled: bool


class TemplateDraft(Model):
    name: Title
    event: EventType
    channel: Channel
    subject: str = Field(min_length=1, max_length=160)
    body: str = Field(min_length=1, max_length=4000)

    @field_validator("subject")
    @classmethod
    def single_line(cls, value: str) -> str:
        if "\r" in value or "\n" in value or "\x00" in value:
            raise ValueError("Subject must be a single line")
        return value

    @field_validator("subject", "body")
    @classmethod
    def recognized_tokens(cls, value: str) -> str:
        tokens = TOKEN_PATTERN.findall(value)
        if any(token not in CONTEXT_FIELDS for token in tokens):
            raise ValueError("Template token is not supported")
        remainder = TOKEN_PATTERN.sub("", value)
        if "{{" in remainder or "}}" in remainder or "\x00" in value:
            raise ValueError("Template contains an invalid token")
        return value


class NotificationTemplate(Entity):
    name: Title
    event: EventType
    channel: Channel
    subject: str
    body: str
    active: bool = True
    version: int = 1


class TemplateRevision(TemplateDraft):
    revision: int = Field(ge=1)


class EventContext(Model):
    subject: str = Field(default="", max_length=160)
    resource_id: str = Field(default="", max_length=64)
    report_name: str = Field(default="", max_length=160)
    amount: str = Field(default="", max_length=30)
    currency: str = Field(default="", max_length=3)
    status: str = Field(default="", max_length=40)
    queue_name: str = Field(default="", max_length=160)
    item_name: str = Field(default="", max_length=160)

    @field_validator("*")
    @classmethod
    def plain_context(cls, value: str) -> str:
        if any(character in value for character in ("\r", "\n", "\x00")):
            raise ValueError("Notification values must be single-line text")
        return value


class NotificationDraft(Model):
    recipient_id: Identifier
    event: EventType
    context: EventContext
    key: Identifier
    expires_in_hours: int = Field(default=72, ge=1, le=168)


class Delivery(Entity):
    recipient_id: Identifier
    event: EventType
    channel: Channel
    destination: str
    subject: str
    body: str
    resource_id: str
    template_id: Identifier | None = None
    template_version: int = 0
    status: DeliveryStatus = "queued"
    next_attempt_at: datetime
    expires_at: datetime
    attempts: int = 0
    maximum_attempts: int = Field(ge=1, le=8)
    lease_owner: Identifier | None = None
    lease_digest: str = ""
    lease_until: datetime | None = None
    lease_started_at: datetime | None = None
    delivered_at: datetime | None = None
    read_at: datetime | None = None
    cancelled_at: datetime | None = None
    last_error: str = Field(default="", max_length=80)
    provider_reference: str = Field(default="", max_length=120)
    suppression_reason: str = Field(default="", max_length=80)


class DeliveryAttempt(Entity):
    delivery_id: Identifier
    attempt_number: int = Field(ge=1, le=8)
    worker_id: Identifier
    started_at: datetime
    finished_at: datetime
    outcome: Literal["delivered", "transient", "permanent", "timeout"]
    error_code: str = Field(default="", max_length=80)
    provider_reference: str = Field(default="", max_length=120)
    retry_at: datetime | None = None


class ClaimInput(Model):
    worker_id: Identifier
    channel: Channel = "inbox"
    limit: int = Field(default=20, ge=1, le=50)


class LeaseClaim(Model):
    delivery_id: Identifier
    revision: int
    lease_token: str
    lease_until: datetime
    recipient_id: Identifier
    channel: Channel
    destination: str
    subject: str
    body: str
    attempt_number: int


class DeliveryResult(RevisionInput):
    worker_id: Identifier
    lease_token: str = Field(min_length=20, max_length=128)
    outcome: Literal["delivered", "transient", "permanent"]
    error_code: str = Field(default="", pattern=r"^[a-z0-9_.-]{0,80}$")
    provider_reference: str = Field(default="", max_length=120)
    retry_after_seconds: int | None = Field(default=None, ge=10, le=86400)

    @field_validator("provider_reference")
    @classmethod
    def plain_reference(cls, value: str) -> str:
        if any(character in value for character in ("\r", "\n", "\x00")):
            raise ValueError("Provider reference must be plain text")
        return value

    @model_validator(mode="after")
    def error_for_failure(self) -> DeliveryResult:
        if self.outcome != "delivered" and not self.error_code:
            raise ValueError("A failure requires an error code")
        if self.outcome == "delivered" and self.error_code:
            raise ValueError("A successful result cannot include an error code")
        return self


class RetryInput(RevisionInput):
    reason: Note = Field(min_length=1)


def preference_id(tenant_id: str, recipient_id: str) -> str:
    return hashlib.sha256(
        f"{tenant_id}:preferences:{recipient_id}".encode()
    ).hexdigest()


def render_text(template: str, context: EventContext) -> str:
    fields = json_data(context)

    def replacement(match: re.Match[str]) -> str:
        value = fields.get(match.group(1))
        if not isinstance(value, str):
            raise InvalidOperation("Template value is not available")
        return value

    result = TOKEN_PATTERN.sub(replacement, template)
    if len(result) > 6000:
        raise InvalidOperation("Rendered notification exceeds size limit")
    return result


def permitted_delivery_time(
    preference: NotificationPreference,
    after: datetime,
    *,
    include_cadence: bool = True,
) -> datetime:
    after = aware(after)
    zone = ZoneInfo(preference.timezone)
    local = after.astimezone(zone)
    candidate = after
    if preference.cadence == "daily" and include_cadence:
        target = local_boundary(
            local.date(),
            time(preference.digest_hour),
            zone,
            closing=False,
        )
        if target <= after:
            target = local_boundary(
                local.date() + timedelta(days=1),
                time(preference.digest_hour),
                zone,
                closing=False,
            )
        candidate = target
    if preference.quiet_start is None or preference.quiet_end is None:
        return candidate
    local = candidate.astimezone(zone)
    clock = local.time().replace(tzinfo=None)
    start = preference.quiet_start
    end = preference.quiet_end
    if start < end:
        in_quiet = start <= clock < end
        end_day = local.date()
    else:
        in_quiet = clock >= start or clock < end
        end_day = local.date() + timedelta(days=1 if clock >= start else 0)
    if not in_quiet:
        return candidate
    return max(
        candidate,
        local_boundary(end_day, end, zone, closing=True),
    )


class NotificationService(Service):
    def configuration(self) -> NotificationConfiguration:
        value = active_configuration(self, "notifications")
        if not isinstance(value, NotificationConfiguration):
            raise InvalidOperation("Notification configuration has an unexpected section")
        return value

    def authorize_recipient(self, recipient_id: str) -> None:
        if self.actor.role != "admin" and self.actor.id != recipient_id:
            raise AccessDenied("Notification preferences belong to another recipient")

    def preference(
        self,
        recipient_id: str,
        *,
        authorize: bool = True,
    ) -> NotificationPreference:
        if authorize:
            self.authorize_recipient(recipient_id)
        record_id = preference_id(self.actor.tenant_id, recipient_id)
        existing = self.repo.maybe(
            "op_preference",
            record_id,
            NotificationPreference,
        )
        if existing is not None:
            return existing
        value = NotificationPreference.model_validate(
            {
                **self.identity(),
                **PreferenceDraft().model_dump(),
                "id": record_id,
                "recipient_id": recipient_id,
                "digest_hour": self.configuration().digest_hour,
            }
        )
        return value

    @mutation("admin", "agent", "viewer")
    def save_preference(
        self,
        recipient_id: str,
        draft: PreferenceDraft,
        expected: int | None,
    ) -> NotificationPreference:
        self.authorize_recipient(recipient_id)
        existing = self.repo.maybe(
            "op_preference",
            preference_id(self.actor.tenant_id, recipient_id),
            NotificationPreference,
        )
        if existing is None:
            if expected is not None:
                raise InvalidOperation("Preference does not yet have a stored revision")
            preference = self.preference(recipient_id)
            revised = NotificationPreference.model_validate(
                {
                    **preference.model_dump(),
                    **draft.model_dump(),
                }
            )
            self.repo.create("op_preference", revised)
        else:
            if expected is None:
                raise InvalidOperation("A revision is required for existing preferences")
            self.revision(existing, expected)
            revised = NotificationPreference.model_validate(
                {
                    **existing.model_dump(),
                    **draft.model_dump(),
                }
            )
            self.repo.save("op_preference", revised, expected)
        self.audit(
            "notifications.preferences.saved",
            "op_preference",
            revised.id,
            recipient_id=recipient_id,
            enabled=revised.enabled,
        )
        return revised

    @mutation("admin")
    def create_template(self, draft: TemplateDraft) -> NotificationTemplate:
        templates = self.repo.scan("op_template", NotificationTemplate)
        if any(
            template.active
            and template.event == draft.event
            and template.channel == draft.channel
            for template in templates
        ):
            raise InvalidOperation("An active template already exists for this event and channel")
        template = NotificationTemplate.model_validate(
            {**self.identity(), **json_data(draft)}
        )
        self.repo.create("op_template", template)
        self.audit("notifications.template.created", "op_template", template.id)
        return template

    @mutation("admin")
    def revise_template(
        self,
        template_id: str,
        draft: TemplateRevision,
    ) -> NotificationTemplate:
        template = self.repo.get("op_template", template_id, NotificationTemplate)
        self.revision(template, draft.revision)
        if not template.active:
            raise InvalidOperation("Template is archived")
        if draft.event != template.event or draft.channel != template.channel:
            raise InvalidOperation("Template routing cannot change")
        revised = NotificationTemplate.model_validate(
            {
                **template.model_dump(),
                **draft.model_dump(exclude={"revision"}),
                "version": template.version + 1,
            }
        )
        self.repo.save("op_template", revised, draft.revision)
        self.audit(
            "notifications.template.revised",
            "op_template",
            revised.id,
            version=revised.version,
        )
        return revised

    @mutation("admin")
    def archive_template(self, template_id: str, expected: int) -> NotificationTemplate:
        template = self.repo.get("op_template", template_id, NotificationTemplate)
        self.revision(template, expected)
        if not template.active:
            raise InvalidOperation("Template is already archived")
        template.active = False
        self.repo.save("op_template", template, expected)
        self.audit("notifications.template.archived", "op_template", template.id)
        return template

    def template_for(self, event: EventType, channel: Channel) -> NotificationTemplate | None:
        templates = [
            template
            for template in self.repo.scan("op_template", NotificationTemplate)
            if template.active and template.event == event and template.channel == channel
        ]
        if len(templates) > 1:
            raise InvalidOperation("Multiple active notification templates require review")
        return templates[0] if templates else None

    def daily_count(self, recipient_id: str, now: datetime) -> int:
        return sum(
            delivery.recipient_id == recipient_id
            and delivery.created_at >= now - timedelta(days=1)
            and delivery.status not in {"cancelled", "suppressed"}
            for delivery in self.repo.scan("op_delivery", Delivery)
        )

    def queue_channel(
        self,
        draft: NotificationDraft,
        channel: Channel,
        preference: NotificationPreference,
        configuration: NotificationConfiguration,
        now: datetime,
    ) -> Delivery:
        payload = {
            **json_data(draft),
            "channel": channel,
        }
        operation = f"notify_{channel}"
        previous = self.previous(operation, draft.key, payload)
        if previous is not None:
            return self.repo.get("op_delivery", previous.resource_id, Delivery)
        template = self.template_for(draft.event, channel)
        if template is None:
            subject = draft.context.subject or "Nimbus Desk notification"
            body = (
                f"{draft.context.report_name or subject}\n"
                f"Reference: {draft.context.resource_id}"
            )
        else:
            subject = render_text(template.subject, draft.context)
            body = render_text(template.body, draft.context)
        if len(subject) > 320:
            raise InvalidOperation("Rendered subject exceeds permitted length")
        expires_at = now + timedelta(hours=draft.expires_in_hours)
        next_attempt = permitted_delivery_time(preference, now)
        reason = ""
        if not configuration.delivery_enabled:
            reason = "delivery_disabled"
        elif not preference.enabled or draft.event not in preference.events:
            reason = "recipient_opted_out"
        elif channel not in preference.channels:
            reason = "channel_disabled"
        elif channel == "email" and preference.email is None:
            reason = "address_unavailable"
        elif self.daily_count(draft.recipient_id, now) >= configuration.daily_recipient_limit:
            reason = "daily_limit"
        elif next_attempt >= expires_at:
            reason = "expires_before_delivery_window"
        delivery = self.make(
            Delivery,
            recipient_id=draft.recipient_id,
            event=draft.event,
            channel=channel,
            destination=(
                preference.email
                if channel == "email"
                else draft.recipient_id
            ),
            subject=subject,
            body=body,
            resource_id=draft.context.resource_id,
            template_id=template.id if template else None,
            template_version=template.version if template else 0,
            status="suppressed" if reason else "queued",
            suppression_reason=reason,
            next_attempt_at=next_attempt.isoformat(),
            expires_at=expires_at.isoformat(),
            maximum_attempts=configuration.maximum_attempts,
        )
        self.repo.create("op_delivery", delivery)
        self.remember(
            operation,
            draft.key,
            payload,
            "op_delivery",
            delivery.id,
        )
        self.audit(
            "notifications.delivery.queued",
            "op_delivery",
            delivery.id,
            channel=channel,
            status=delivery.status,
        )
        return delivery

    @mutation("admin", "agent")
    def enqueue(self, draft: NotificationDraft) -> list[Delivery]:
        if self.actor.role != "admin" and self.actor.id != draft.recipient_id:
            raise AccessDenied("Only administrators may notify other recipients")
        configuration = self.configuration()
        preference = self.preference(draft.recipient_id, authorize=False)
        now = moment()
        channels = preference.channels or ["inbox"]
        return [
            self.queue_channel(
                draft,
                channel,
                preference,
                configuration,
                now,
            )
            for channel in channels
        ]

    @mutation("admin")
    def report_ready(
        self,
        recipient_id: str,
        name: str,
        run_id: str,
        token: str,
    ) -> list[Delivery]:
        key = hashlib.sha256(f"{token}:{recipient_id}".encode()).hexdigest()
        return self.enqueue(
            NotificationDraft(
                recipient_id=recipient_id,
                event="report_ready",
                context=EventContext(
                    subject="Scheduled report is ready",
                    report_name=name,
                    resource_id=run_id,
                    status="completed",
                ),
                key=key,
            )
        )

    def delivery(self, delivery_id: str) -> Delivery:
        delivery = self.repo.get("op_delivery", delivery_id, Delivery)
        self.authorize_recipient(delivery.recipient_id)
        return delivery

    def public_delivery(self, delivery: Delivery) -> dict[str, JsonValue]:
        data = json_data(delivery)
        data.pop("lease_digest", None)
        data.pop("lease_owner", None)
        return data

    def inbox(self, pagination: Pagination) -> dict[str, JsonValue]:
        deliveries = [
            delivery
            for delivery in self.repo.scan("op_delivery", Delivery)
            if delivery.recipient_id == self.actor.id
            and delivery.channel == "inbox"
            and delivery.status == "delivered"
        ]
        deliveries.sort(key=lambda value: (value.created_at, value.id), reverse=True)
        return {
            "items": [
                self.public_delivery(value)
                for value in deliveries[
                    pagination.offset:pagination.offset + pagination.limit
                ]
            ],
            "total": len(deliveries),
            "unread": sum(value.read_at is None for value in deliveries),
            "offset": pagination.offset,
            "limit": pagination.limit,
        }

    @mutation("admin", "agent", "viewer")
    def mark_read(self, delivery_id: str, expected: int) -> dict[str, JsonValue]:
        delivery = self.delivery(delivery_id)
        self.revision(delivery, expected)
        if delivery.recipient_id != self.actor.id:
            raise AccessDenied("Only the recipient may mark a notification read")
        if delivery.channel != "inbox" or delivery.status != "delivered":
            raise InvalidOperation("Only delivered inbox messages may be marked read")
        if delivery.read_at is not None:
            return self.public_delivery(delivery)
        delivery.read_at = moment()
        self.repo.save("op_delivery", delivery, expected)
        self.audit("notifications.delivery.read", "op_delivery", delivery.id)
        return self.public_delivery(delivery)

    def retry_delay(self, delivery: Delivery, base: int) -> int:
        raw = hashlib.sha256(
            f"{delivery.id}:{delivery.attempts}".encode()
        ).digest()
        jitter = int.from_bytes(raw[:2], "big") % max(base // 4, 1)
        return min(base * (2 ** max(delivery.attempts - 1, 0)) + jitter, 86400)

    def record_attempt(
        self,
        delivery: Delivery,
        worker_id: str,
        started: datetime,
        finished: datetime,
        outcome: Literal["delivered", "transient", "permanent", "timeout"],
        error: str = "",
        provider_reference: str = "",
    ) -> DeliveryAttempt:
        attempt = self.make(
            DeliveryAttempt,
            delivery_id=delivery.id,
            attempt_number=delivery.attempts,
            worker_id=worker_id,
            started_at=started.isoformat(),
            finished_at=finished.isoformat(),
            outcome=outcome,
            error_code=error,
            provider_reference=provider_reference,
            retry_at=(
                delivery.next_attempt_at.isoformat()
                if delivery.status == "retry"
                else None
            ),
        )
        return self.repo.create("op_attempt", attempt)

    def clear_lease(self, delivery: Delivery) -> None:
        delivery.lease_owner = None
        delivery.lease_digest = ""
        delivery.lease_until = None
        delivery.lease_started_at = None

    def expired_lease(
        self,
        delivery: Delivery,
        configuration: NotificationConfiguration,
        now: datetime,
    ) -> None:
        if delivery.status != "leased" or delivery.lease_until is None:
            return
        if delivery.lease_until > now:
            return
        expected = delivery.revision
        worker = delivery.lease_owner
        if worker is None:
            raise InvalidOperation("Leased delivery is missing its worker")
        started = delivery.lease_started_at
        if started is None:
            raise InvalidOperation("Leased delivery is missing its start timestamp")
        delivery.last_error = "lease_expired"
        if delivery.attempts >= delivery.maximum_attempts or delivery.expires_at <= now:
            delivery.status = "dead"
        else:
            delivery.status = "retry"
            delivery.next_attempt_at = now + timedelta(
                seconds=self.retry_delay(delivery, configuration.retry_base_seconds)
            )
        self.record_attempt(
            delivery,
            worker,
            started,
            now,
            "timeout",
            "lease_expired",
        )
        self.clear_lease(delivery)
        self.repo.save("op_delivery", delivery, expected)
        self.audit("notifications.delivery.lease_expired", "op_delivery", delivery.id)

    @mutation("admin")
    def claim(self, draft: ClaimInput) -> list[LeaseClaim]:
        configuration = self.configuration()
        if not configuration.delivery_enabled:
            return []
        now = moment()
        deliveries = self.repo.scan("op_delivery", Delivery)
        for delivery in deliveries:
            if delivery.channel == draft.channel:
                self.expired_lease(delivery, configuration, now)
        candidates = [
            delivery
            for delivery in deliveries
            if delivery.channel == draft.channel
            and delivery.status in {"queued", "retry"}
            and delivery.next_attempt_at <= now
        ]
        candidates.sort(key=lambda value: (value.next_attempt_at, value.id))
        claims: list[LeaseClaim] = []
        for delivery in candidates[:draft.limit]:
            expected = delivery.revision
            preference = self.preference(delivery.recipient_id, authorize=False)
            if delivery.expires_at <= now:
                delivery.status = "dead"
                delivery.last_error = "delivery_expired"
                self.repo.save("op_delivery", delivery, expected)
                self.audit("notifications.delivery.expired", "op_delivery", delivery.id)
                continue
            if (
                not preference.enabled
                or delivery.event not in preference.events
                or delivery.channel not in preference.channels
            ):
                delivery.status = "suppressed"
                delivery.suppression_reason = "recipient_preferences_changed"
                self.repo.save("op_delivery", delivery, expected)
                self.audit("notifications.delivery.suppressed", "op_delivery", delivery.id)
                continue
            if delivery.channel == "email" and preference.email != delivery.destination:
                delivery.status = "suppressed"
                delivery.suppression_reason = "recipient_address_changed"
                self.repo.save("op_delivery", delivery, expected)
                self.audit("notifications.delivery.suppressed", "op_delivery", delivery.id)
                continue
            permitted_at = permitted_delivery_time(
                preference,
                now,
                include_cadence=False,
            )
            if permitted_at > now:
                delivery.next_attempt_at = permitted_at
                self.repo.save("op_delivery", delivery, expected)
                self.audit("notifications.delivery.deferred", "op_delivery", delivery.id)
                continue
            token = secrets.token_urlsafe(32)
            delivery.attempts += 1
            delivery.status = "leased"
            delivery.lease_owner = draft.worker_id
            delivery.lease_digest = hashlib.sha256(token.encode()).hexdigest()
            delivery.lease_until = now + timedelta(seconds=configuration.lease_seconds)
            delivery.lease_started_at = now
            self.repo.save("op_delivery", delivery, expected)
            claims.append(
                LeaseClaim(
                    delivery_id=delivery.id,
                    revision=delivery.revision,
                    lease_token=token,
                    lease_until=delivery.lease_until,
                    recipient_id=delivery.recipient_id,
                    channel=delivery.channel,
                    destination=delivery.destination,
                    subject=delivery.subject,
                    body=delivery.body,
                    attempt_number=delivery.attempts,
                )
            )
            self.audit("notifications.delivery.claimed", "op_delivery", delivery.id)
        return claims

    def check_lease(self, delivery: Delivery, draft: DeliveryResult, now: datetime) -> None:
        self.revision(delivery, draft.revision)
        if delivery.status != "leased" or delivery.lease_until is None:
            raise InvalidOperation("Delivery is not leased")
        if delivery.lease_until <= now:
            raise InvalidOperation("Delivery lease has expired")
        if delivery.lease_owner != draft.worker_id:
            raise AccessDenied("Delivery lease belongs to another worker")
        supplied = hashlib.sha256(draft.lease_token.encode()).hexdigest()
        if not hmac.compare_digest(supplied, delivery.lease_digest):
            raise AccessDenied("Delivery lease token is not valid")

    @mutation("admin")
    def complete(self, delivery_id: str, draft: DeliveryResult) -> dict[str, JsonValue]:
        delivery = self.repo.get("op_delivery", delivery_id, Delivery)
        now = moment()
        self.check_lease(delivery, draft, now)
        configuration = self.configuration()
        started = delivery.lease_started_at
        if started is None:
            raise InvalidOperation("Delivery lease start timestamp is missing")
        if draft.outcome == "delivered":
            delivery.status = "delivered"
            delivery.delivered_at = now
            delivery.provider_reference = draft.provider_reference
            delivery.last_error = ""
        elif (
            draft.outcome == "permanent"
            or delivery.attempts >= delivery.maximum_attempts
            or delivery.expires_at <= now
        ):
            delivery.status = "dead"
            delivery.last_error = draft.error_code
        else:
            delivery.status = "retry"
            delivery.last_error = draft.error_code
            delay = draft.retry_after_seconds or self.retry_delay(
                delivery,
                configuration.retry_base_seconds,
            )
            preference = self.preference(delivery.recipient_id, authorize=False)
            delivery.next_attempt_at = permitted_delivery_time(
                preference,
                now + timedelta(seconds=delay),
            )
            if delivery.next_attempt_at >= delivery.expires_at:
                delivery.status = "dead"
        self.record_attempt(
            delivery,
            draft.worker_id,
            started,
            now,
            draft.outcome,
            draft.error_code,
            draft.provider_reference,
        )
        self.clear_lease(delivery)
        self.repo.save("op_delivery", delivery, draft.revision)
        self.audit(
            "notifications.delivery.completed",
            "op_delivery",
            delivery.id,
            outcome=draft.outcome,
            status=delivery.status,
        )
        return self.public_delivery(delivery)

    @mutation("admin")
    def retry(self, delivery_id: str, draft: RetryInput) -> dict[str, JsonValue]:
        delivery = self.repo.get("op_delivery", delivery_id, Delivery)
        self.revision(delivery, draft.revision)
        if delivery.status != "dead":
            raise InvalidOperation("Only exhausted deliveries may be retried manually")
        if delivery.expires_at <= moment():
            raise InvalidOperation("Expired delivery cannot be retried")
        if delivery.attempts >= 8:
            raise InvalidOperation("Absolute attempt limit has been reached")
        delivery.maximum_attempts = min(delivery.attempts + 1, 8)
        delivery.status = "retry"
        delivery.next_attempt_at = moment()
        delivery.last_error = ""
        self.repo.save("op_delivery", delivery, draft.revision)
        self.audit(
            "notifications.delivery.retried",
            "op_delivery",
            delivery.id,
            reason=draft.reason,
        )
        return self.public_delivery(delivery)

    @mutation("admin", "agent")
    def cancel(self, delivery_id: str, expected: int) -> dict[str, JsonValue]:
        delivery = self.delivery(delivery_id)
        self.revision(delivery, expected)
        if delivery.status not in {"queued", "retry"}:
            raise InvalidOperation("Only waiting deliveries can be cancelled")
        delivery.status = "cancelled"
        delivery.cancelled_at = moment()
        self.repo.save("op_delivery", delivery, expected)
        self.audit("notifications.delivery.cancelled", "op_delivery", delivery.id)
        return self.public_delivery(delivery)

    def attempts(self, delivery_id: str) -> dict[str, JsonValue]:
        require_role(self.actor, "admin")
        delivery = self.repo.get("op_delivery", delivery_id, Delivery)
        attempts = self.repo.related(
            "op_attempt",
            DeliveryAttempt,
            "delivery_id",
            delivery.id,
        )
        attempts.sort(key=lambda value: (value.attempt_number, value.id))
        return {
            "delivery_id": delivery.id,
            "attempts": [json_data(value) for value in attempts],
        }

    def outbox_summary(self) -> dict[str, JsonValue]:
        require_role(self.actor, "admin")
        deliveries = self.repo.scan("op_delivery", Delivery)
        now = moment()
        statuses: dict[str, JsonValue] = {}
        for status in (
            "queued",
            "leased",
            "retry",
            "delivered",
            "dead",
            "cancelled",
            "suppressed",
        ):
            statuses[status] = sum(delivery.status == status for delivery in deliveries)
        ready = [
            delivery
            for delivery in deliveries
            if delivery.status in {"queued", "retry"}
            and delivery.next_attempt_at <= now
            and delivery.expires_at > now
        ]
        oldest = min(
            (delivery.created_at for delivery in ready),
            default=None,
        )
        return {
            "statuses": statuses,
            "ready": len(ready),
            "oldest_ready_at": oldest.isoformat() if oldest else None,
            "oldest_ready_seconds": (
                max(int((now - oldest).total_seconds()), 0)
                if oldest
                else 0
            ),
            "expired_leases": sum(
                delivery.status == "leased"
                and delivery.lease_until is not None
                and delivery.lease_until <= now
                for delivery in deliveries
            ),
        }
