from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation as DecimalError, ROUND_HALF_UP
from functools import wraps
from sqlite3 import Connection as SQLiteConnection
from typing import Annotated, Concatenate, Literal, ParamSpec, TypeVar
from uuid import uuid4

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    JsonValue as ValidatedJson,
    StringConstraints,
    TypeAdapter,
    field_validator,
)
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.datastore import Record, RecordStore
from app.core.domain import (
    AccessDenied,
    Actor,
    InvalidOperation,
    JsonValue,
    MissingRecord,
    utc_now,
)

Identifier = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=64,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$",
    ),
]
Title = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=160,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]
Currency = Literal["USD", "EUR", "GBP", "CAD", "AUD", "JPY"]
Role = Literal["admin", "agent", "viewer"]
Kind = Literal[
    "op_plan",
    "op_subscription",
    "op_invoice",
    "op_credit",
    "op_ledger",
    "op_payment",
    "op_calendar",
    "op_policy",
    "op_queue",
    "op_request",
    "op_worklog",
    "op_escalation",
    "op_supplier",
    "op_location",
    "op_item",
    "op_order",
    "op_receipt",
    "op_stock",
    "op_movement",
    "op_reservation",
    "op_count",
    "op_transfer",
    "op_dataset",
    "op_schedule",
    "op_report_run",
    "op_export",
    "op_audit",
    "op_retention",
    "op_hold",
    "op_config",
    "op_config_revision",
    "op_preference",
    "op_template",
    "op_delivery",
    "op_attempt",
    "op_command",
    "op_gate",
]

JSON_OBJECT = TypeAdapter(dict[str, ValidatedJson])
MONEY_LIMIT = Decimal("1000000000")
P = ParamSpec("P")
R = TypeVar("R")
T = TypeVar("T", bound="Entity")
S = TypeVar("S", bound="Service")


class Model(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        validate_assignment=True,
        str_strip_whitespace=True,
        allow_inf_nan=False,
    )


class Entity(Model):
    id: Identifier
    tenant_id: Identifier
    revision: int = Field(default=1, ge=1)
    created_at: datetime
    updated_at: datetime

    @field_validator("created_at", "updated_at")
    @classmethod
    def aware_timestamp(cls, value: datetime) -> datetime:
        return aware(value)


class Pagination(Model):
    offset: int = Field(default=0, ge=0, le=100000)
    limit: int = Field(default=50, ge=1, le=100)


class RevisionInput(Model):
    revision: int = Field(ge=1)


class ReasonInput(RevisionInput):
    reason: Note = Field(min_length=1)


class DateRange(Model):
    start: date
    end: date

    def checked(self, maximum: int = 366) -> DateRange:
        if self.end < self.start:
            raise InvalidOperation("End must not precede start")
        if (self.end - self.start).days > maximum:
            raise InvalidOperation("Date interval exceeds permitted duration")
        return self


class AuditEvent(Entity):
    action: str = Field(min_length=1, max_length=100)
    resource_kind: Kind
    resource_id: Identifier
    actor_id: Identifier
    actor_role: Role
    detail: dict[str, ValidatedJson] = Field(default_factory=dict)


class CommandResult(Entity):
    operation: str
    fingerprint: str
    resource_id: Identifier
    resource_kind: Kind


def aware(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise InvalidOperation("A timezone offset is required")
    return value.astimezone(timezone.utc)


def moment(value: datetime | None = None) -> datetime:
    return aware(value if value is not None else utc_now())


def money(value: Decimal | str | int, currency: Currency = "USD") -> Decimal:
    try:
        amount = Decimal(value)
    except (DecimalError, ValueError):
        raise InvalidOperation("Amount must be a decimal number") from None
    if not amount.is_finite() or abs(amount) > MONEY_LIMIT:
        raise InvalidOperation("Amount is outside permitted limits")
    unit = Decimal("1") if currency == "JPY" else Decimal("0.01")
    return amount.quantize(unit, rounding=ROUND_HALF_UP)


def positive_money(value: Decimal | str | int, currency: Currency) -> Decimal:
    amount = money(value, currency)
    if amount <= 0:
        raise InvalidOperation("Amount must be positive")
    return amount


def new_id() -> str:
    return uuid4().hex


def json_data(model: BaseModel, *, omit_identity: bool = False) -> dict[str, JsonValue]:
    excluded = {"id", "tenant_id"} if omit_identity else set()
    return JSON_OBJECT.validate_python(model.model_dump(mode="json", exclude=excluded))


def digest_data(value: dict[str, JsonValue]) -> str:
    encoded = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    )
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def require_role(actor: Actor, *roles: Role) -> None:
    if actor.role not in roles:
        raise AccessDenied("This operation is not permitted for your role")
    if not actor.id or not actor.tenant_id:
        raise AccessDenied("An authenticated tenant identity is required")
    TypeAdapter(Identifier).validate_python(actor.id)
    TypeAdapter(Identifier).validate_python(actor.tenant_id)


def mutation(
    *roles: Role,
) -> Callable[
    [Callable[Concatenate[S, P], R]],
    Callable[Concatenate[S, P], R],
]:
    def decorate(
        function: Callable[Concatenate[S, P], R],
    ) -> Callable[Concatenate[S, P], R]:
        @wraps(function)
        def guarded(self: S, *args: P.args, **kwargs: P.kwargs) -> R:
            require_role(self.actor, *roles)
            connection = self.session.connection()
            if connection.dialect.name == "sqlite":
                driver = connection.connection.driver_connection
                if isinstance(driver, SQLiteConnection) and not driver.in_transaction:
                    connection.exec_driver_sql("BEGIN")
            with self.session.begin_nested():
                self.lock_tenant()
                return function(self, *args, **kwargs)

        return guarded

    return decorate


class Repository:
    def __init__(self, session: Session, actor: Actor):
        require_role(actor, "admin", "agent", "viewer")
        self.session = session
        self.actor = actor
        self.store = RecordStore(session)

    def get(self, kind: Kind, resource_id: str, model: type[T]) -> T:
        TypeAdapter(Identifier).validate_python(resource_id)
        value = self.store.get(self.actor.tenant_id, kind, resource_id)
        return model.model_validate(value)

    def maybe(self, kind: Kind, resource_id: str, model: type[T]) -> T | None:
        try:
            return self.get(kind, resource_id, model)
        except MissingRecord:
            return None

    def create(self, kind: Kind, value: T) -> T:
        if value.tenant_id != self.actor.tenant_id:
            raise AccessDenied("Resource tenant does not match identity")
        self.store.create(
            self.actor.tenant_id,
            kind,
            json_data(value, omit_identity=True),
            value.id,
        )
        return value

    def save(self, kind: Kind, value: T, expected: int) -> T:
        if value.tenant_id != self.actor.tenant_id:
            raise AccessDenied("Resource tenant does not match identity")
        row = self.session.scalar(
            select(Record)
            .where(
                Record.tenant_id == self.actor.tenant_id,
                Record.kind == kind,
                Record.id == value.id,
            )
            .with_for_update()
        )
        if row is None:
            raise MissingRecord(value.id)
        old_payload = row.payload
        old_data = JSON_OBJECT.validate_json(old_payload)
        if old_data.get("revision") != expected:
            raise InvalidOperation("Resource revision changed; reload before retrying")
        value.revision = expected + 1
        value.updated_at = moment()
        payload = json.dumps(json_data(value, omit_identity=True), sort_keys=True)
        result = self.session.execute(
            update(Record)
            .where(
                Record.id == value.id,
                Record.tenant_id == self.actor.tenant_id,
                Record.kind == kind,
                Record.payload == old_payload,
            )
            .values(payload=payload)
            .execution_options(synchronize_session=False)
        )
        if result.rowcount != 1:
            raise InvalidOperation("Concurrent resource update; retry the operation")
        self.session.expire(row)
        self.session.flush()
        return value

    def remove(self, kind: Kind, value: Entity, expected: int) -> None:
        if value.revision != expected:
            raise InvalidOperation("Resource revision changed; reload before retrying")
        row = self.session.scalar(
            select(Record).where(
                Record.id == value.id,
                Record.tenant_id == self.actor.tenant_id,
                Record.kind == kind,
            )
        )
        if row is None:
            raise MissingRecord(value.id)
        payload = row.payload
        if JSON_OBJECT.validate_json(payload).get("revision") != expected:
            raise InvalidOperation("Resource revision changed; reload before retrying")
        result = self.session.execute(
            delete(Record)
            .where(
                Record.id == value.id,
                Record.tenant_id == self.actor.tenant_id,
                Record.kind == kind,
                Record.payload == payload,
            )
            .execution_options(synchronize_session=False)
        )
        if result.rowcount != 1:
            raise InvalidOperation("Concurrent resource update; retry the operation")
        self.session.expire_all()

    def page(
        self,
        kind: Kind,
        model: type[T],
        pagination: Pagination,
    ) -> dict[str, JsonValue]:
        page = self.store.list(
            self.actor.tenant_id,
            kind,
            pagination.offset,
            pagination.limit,
        )
        items: list[JsonValue] = [
            json_data(model.model_validate(item))
            for item in page.items
        ]
        return {
            "items": items,
            "total": page.total,
            "offset": page.offset,
            "limit": page.limit,
        }

    def scan(
        self,
        kind: Kind,
        model: type[T],
        *,
        maximum: int = 2000,
    ) -> list[T]:
        if not 1 <= maximum <= 5000:
            raise InvalidOperation("Read bound is outside permitted limits")
        rows: list[T] = []
        offset = 0
        while offset < maximum:
            page = self.store.list(
                self.actor.tenant_id,
                kind,
                offset,
                min(100, maximum - offset),
            )
            if page.total > maximum:
                raise InvalidOperation("Dataset exceeds processing bound; narrow its scope")
            rows.extend(model.model_validate(item) for item in page.items)
            offset += len(page.items)
            if offset >= page.total or not page.items:
                return rows
        return rows

    def related(
        self,
        kind: Kind,
        model: type[T],
        parent_field: Literal[
            "subscription_id",
            "invoice_id",
            "request_id",
            "order_id",
            "item_id",
            "schedule_id",
            "run_id",
            "delivery_id",
            "configuration_id",
            "reservation_id",
            "transfer_id",
        ],
        parent_id: str,
        *,
        maximum: int = 1000,
    ) -> list[T]:
        TypeAdapter(Identifier).validate_python(parent_id)
        statement = (
            select(Record)
            .where(
                Record.tenant_id == self.actor.tenant_id,
                Record.kind == kind,
                Record.payload.op("->>")(parent_field) == parent_id,
            )
            .order_by(Record.id)
            .limit(maximum + 1)
        )
        rows = list(self.session.scalars(statement))
        if len(rows) > maximum:
            raise InvalidOperation("Related records exceed processing bound")
        return [model.model_validate(row.public_data()) for row in rows]


class Service:
    def __init__(self, session: Session, actor: Actor):
        self.session = session
        self.actor = actor
        self.repo = Repository(session, actor)
        self.store = self.repo.store

    def lock_tenant(self) -> None:
        gate_id = hashlib.sha256(
            f"{self.actor.tenant_id}:operations-gate".encode()
        ).hexdigest()
        statement = select(Record).where(
            Record.id == gate_id,
            Record.tenant_id == self.actor.tenant_id,
            Record.kind == "op_gate",
        )
        gate = self.session.scalar(statement.with_for_update())
        if gate is None:
            value = self.make(Entity)
            value.id = gate_id
            try:
                with self.session.begin_nested():
                    self.repo.create("op_gate", value)
            except IntegrityError:
                gate = self.session.scalar(statement.with_for_update())
                if gate is None:
                    raise InvalidOperation("Tenant operation lock could not be acquired") from None
        self.session.execute(
            update(Record)
            .where(
                Record.id == gate_id,
                Record.tenant_id == self.actor.tenant_id,
                Record.kind == "op_gate",
            )
            .values(payload=Record.payload)
            .execution_options(synchronize_session=False)
        )

    def identity(self, at: datetime | None = None) -> dict[str, JsonValue]:
        timestamp = moment(at)
        return {
            "id": new_id(),
            "tenant_id": self.actor.tenant_id,
            "created_at": timestamp.isoformat(),
            "updated_at": timestamp.isoformat(),
        }

    def make(self, model: type[T], **fields: JsonValue) -> T:
        return model.model_validate({**self.identity(), **fields})

    def revision(self, value: Entity, expected: int) -> None:
        if value.revision != expected:
            raise InvalidOperation("Resource revision changed; reload before retrying")

    def audit(
        self,
        action: str,
        kind: Kind,
        resource_id: str,
        **detail: JsonValue,
    ) -> AuditEvent:
        event = AuditEvent.model_validate(
            {
                **self.identity(),
                "action": action,
                "resource_kind": kind,
                "resource_id": resource_id,
                "actor_id": self.actor.id,
                "actor_role": self.actor.role,
                "detail": detail,
            }
        )
        return self.repo.create("op_audit", event)

    def command_id(self, operation: str, key: str) -> str:
        TypeAdapter(Identifier).validate_python(key)
        raw = f"{self.actor.tenant_id}:{operation}:{key}"
        return hashlib.sha256(raw.encode()).hexdigest()

    def previous(
        self,
        operation: str,
        key: str,
        payload: dict[str, JsonValue],
    ) -> CommandResult | None:
        record = self.repo.maybe(
            "op_command",
            self.command_id(operation, key),
            CommandResult,
        )
        if record is not None and record.fingerprint != digest_data(payload):
            raise InvalidOperation("Idempotency key already used with different content")
        return record

    def remember(
        self,
        operation: str,
        key: str,
        payload: dict[str, JsonValue],
        kind: Kind,
        resource_id: str,
    ) -> None:
        entry = self.make(
            CommandResult,
            operation=operation,
            fingerprint=digest_data(payload),
            resource_kind=kind,
            resource_id=resource_id,
        )
        entry.id = self.command_id(operation, key)
        self.repo.create("op_command", entry)

