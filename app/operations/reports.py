from __future__ import annotations

import csv
import hashlib
import io
import json
from calendar import monthrange
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from pydantic import Field, StringConstraints, field_validator, model_validator

from app.core.domain import InvalidOperation, JsonValue
from app.operations.billing import Invoice, Subscription
from app.operations.foundation import (
    Currency,
    DateRange,
    Entity,
    Identifier,
    Model,
    Note,
    Pagination,
    Service,
    Title,
    aware,
    json_data,
    moment,
    mutation,
    require_role,
)
from app.operations.inventory import PurchaseOrder, StockMovement
from app.operations.governance import ReportingConfiguration, active_configuration
from app.operations.support import WorkRequest, local_boundary

ReportSource = Literal[
    "subscriptions",
    "invoices",
    "requests",
    "orders",
    "movements",
]
Dimension = Literal[
    "status",
    "currency",
    "priority",
    "queue_id",
    "location_id",
    "item_id",
    "category",
    "plan_id",
    "supplier_id",
    "reason",
]
Metric = Literal["count", "total", "paid", "balance", "seats", "quantity", "duration_minutes"]
Aggregation = Literal["sum", "average", "minimum", "maximum"]
Cadence = Literal["daily", "weekly", "monthly"]

SOURCE_DIMENSIONS: dict[ReportSource, frozenset[str]] = {
    "subscriptions": frozenset({"status", "currency", "plan_id"}),
    "invoices": frozenset({"status", "currency"}),
    "requests": frozenset({"status", "priority", "queue_id", "category"}),
    "orders": frozenset({"status", "currency", "location_id", "supplier_id"}),
    "movements": frozenset({"location_id", "item_id", "reason"}),
}
SOURCE_METRICS: dict[ReportSource, frozenset[str]] = {
    "subscriptions": frozenset({"count", "seats"}),
    "invoices": frozenset({"count", "total", "paid", "balance"}),
    "requests": frozenset({"count", "duration_minutes"}),
    "orders": frozenset({"count", "total", "quantity"}),
    "movements": frozenset({"count", "quantity"}),
}


class ReportFilter(Model):
    dimension: Dimension
    values: list[str] = Field(min_length=1, max_length=30)
    exclude: bool = False

    @field_validator("values")
    @classmethod
    def bounded_values(cls, values: list[str]) -> list[str]:
        if any(not value or len(value) > 160 for value in values):
            raise ValueError("Filter values must contain one to one hundred sixty characters")
        if len(set(values)) != len(values):
            raise ValueError("Filter values must be distinct")
        return values


class MetricSpec(Model):
    metric: Metric
    aggregation: Aggregation = "sum"

    @model_validator(mode="after")
    def count_is_sum(self) -> MetricSpec:
        if self.metric == "count" and self.aggregation != "sum":
            raise ValueError("Count uses sum aggregation")
        return self


class DatasetDraft(Model):
    name: Title
    description: Note = ""
    source: ReportSource
    dimensions: list[Dimension] = Field(default_factory=list, max_length=3)
    metrics: list[MetricSpec] = Field(min_length=1, max_length=6)
    filters: list[ReportFilter] = Field(default_factory=list, max_length=10)
    bucket: Literal["none", "day", "week", "month"] = "day"
    currency: Currency | None = None
    visibility: Literal["team", "administrators"] = "team"

    @model_validator(mode="after")
    def compatible_fields(self) -> DatasetDraft:
        allowed_dimensions = SOURCE_DIMENSIONS[self.source]
        allowed_metrics = SOURCE_METRICS[self.source]
        if len(set(self.dimensions)) != len(self.dimensions):
            raise ValueError("Dimensions must be distinct")
        if any(dimension not in allowed_dimensions for dimension in self.dimensions):
            raise ValueError("Dimension is not supported by this source")
        if any(item.dimension not in allowed_dimensions for item in self.filters):
            raise ValueError("Filter is not supported by this source")
        if any(metric.metric not in allowed_metrics for metric in self.metrics):
            raise ValueError("Metric is not supported by this source")
        aliases = [(metric.metric, metric.aggregation) for metric in self.metrics]
        if len(set(aliases)) != len(aliases):
            raise ValueError("Metric aggregations must be distinct")
        monetary = {"total", "paid", "balance"}
        if any(metric.metric in monetary for metric in self.metrics):
            if self.currency is None and "currency" not in self.dimensions:
                raise ValueError("Monetary reports must select or group by currency")
        return self


class Dataset(Entity):
    name: Title
    description: Note
    source: ReportSource
    dimensions: list[Dimension]
    metrics: list[MetricSpec]
    filters: list[ReportFilter]
    bucket: Literal["none", "day", "week", "month"]
    currency: Currency | None
    visibility: Literal["team", "administrators"]
    active: bool = True
    definition_version: int = 1


class DatasetRevision(DatasetDraft):
    revision: int = Field(ge=1)


class ReportRow(Model):
    source_id: Identifier
    occurred_on: date
    dimensions: dict[str, str]
    metrics: dict[str, Decimal]


class AggregateRow(Model):
    bucket: str
    dimensions: dict[str, str]
    values: dict[str, str]
    source_count: int


class PreviewInput(DateRange):
    max_groups: int = Field(default=200, ge=1, le=500)


class ScheduleDraft(Model):
    name: Title
    dataset_id: Identifier
    cadence: Cadence
    timezone: str = Field(default="UTC", min_length=1, max_length=80)
    local_time: time = time(9, 0)
    weekday: int = Field(default=0, ge=0, le=6)
    month_day: int = Field(default=1, ge=1, le=31)
    lookback_days: int = Field(default=7, ge=1, le=93)
    format: Literal["csv", "json"] = "csv"
    notify_recipient_ids: list[Identifier] = Field(default_factory=list, max_length=20)
    starts_at: datetime

    @field_validator("timezone")
    @classmethod
    def valid_timezone(cls, value: str) -> str:
        from app.operations.support import CalendarDraft

        return CalendarDraft.recognized_timezone(value)

    @field_validator("local_time")
    @classmethod
    def minute_precision(cls, value: time) -> time:
        if value.tzinfo is not None or value.second or value.microsecond:
            raise ValueError("Schedule time must be local and aligned to minutes")
        return value

    @field_validator("starts_at")
    @classmethod
    def aware_start(cls, value: datetime) -> datetime:
        return aware(value)

    @field_validator("notify_recipient_ids")
    @classmethod
    def distinct_recipients(cls, values: list[str]) -> list[str]:
        if len(set(values)) != len(values):
            raise ValueError("Notification recipients must be distinct")
        return values


class ReportSchedule(Entity):
    name: Title
    dataset_id: Identifier
    cadence: Cadence
    timezone: str
    local_time: time
    weekday: int
    month_day: int
    lookback_days: int
    format: Literal["csv", "json"]
    notify_recipient_ids: list[Identifier]
    starts_at: datetime
    next_run_at: datetime
    last_run_at: datetime | None = None
    status: Literal["active", "paused", "archived"] = "active"
    completed_runs: int = 0
    consecutive_failures: int = 0


class ReportRun(Entity):
    schedule_id: Identifier | None = None
    dataset_id: Identifier
    definition_version: int
    start: date
    end: date
    due_at: datetime
    started_at: datetime
    completed_at: datetime | None = None
    status: Literal["running", "completed", "failed"] = "running"
    source_count: int = 0
    group_count: int = 0
    rows: list[AggregateRow] = Field(default_factory=list, max_length=500)
    failure_code: Literal["", "processing_limit", "definition_unavailable"] = ""
    requested_by: Identifier


class ExportHistory(Entity):
    run_id: Identifier
    dataset_id: Identifier
    format: Literal["csv", "json"]
    media_type: str
    content: Annotated[
        str,
        StringConstraints(strip_whitespace=False, max_length=262144),
    ]
    sha256: str
    byte_count: int
    row_count: int
    exported_by: Identifier
    expires_at: datetime
    downloaded: int = 0


class ExportInput(Model):
    format: Literal["csv", "json"] = "csv"
    retention_days: int = Field(default=7, ge=1, le=30)
    key: Identifier


class ManualRunInput(PreviewInput):
    key: Identifier


class DueRunInput(Model):
    at: datetime | None = None
    limit: int = Field(default=10, ge=1, le=25)


def bucket_label(day: date, bucket: str) -> str:
    if bucket == "none":
        return "all"
    if bucket == "day":
        return day.isoformat()
    if bucket == "week":
        return (day - timedelta(days=day.weekday())).isoformat()
    if bucket == "month":
        return day.replace(day=1).isoformat()
    raise InvalidOperation("Report bucket is not supported")


def next_scheduled(schedule: ReportSchedule, after: datetime) -> datetime:
    after = aware(after)
    zone = ZoneInfo(schedule.timezone)
    first = after.astimezone(zone).date()
    for offset in range(370):
        day = first + timedelta(days=offset)
        if schedule.cadence == "weekly" and day.weekday() != schedule.weekday:
            continue
        if schedule.cadence == "monthly":
            expected_day = min(schedule.month_day, monthrange(day.year, day.month)[1])
            if day.day != expected_day:
                continue
        candidate = local_boundary(
            day,
            schedule.local_time,
            zone,
            closing=False,
        )
        if candidate > after and candidate >= schedule.starts_at:
            return candidate
    raise InvalidOperation("Schedule has no next occurrence within one year")


def spreadsheet_cell(value: str) -> str:
    if value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return value


class ReportService(Service):
    def configuration(self) -> ReportingConfiguration:
        value = active_configuration(self, "reporting")
        if not isinstance(value, ReportingConfiguration):
            raise InvalidOperation("Reporting configuration has an unexpected section")
        return value

    def dataset(self, dataset_id: str) -> Dataset:
        dataset = self.repo.get("op_dataset", dataset_id, Dataset)
        self.allow_dataset(dataset)
        return dataset

    def allow_dataset(self, dataset: Dataset) -> None:
        if dataset.visibility == "administrators":
            require_role(self.actor, "admin")

    def schedule(self, schedule_id: str) -> ReportSchedule:
        schedule = self.repo.get("op_schedule", schedule_id, ReportSchedule)
        self.dataset(schedule.dataset_id)
        return schedule

    def run(self, run_id: str) -> ReportRun:
        run = self.repo.get("op_report_run", run_id, ReportRun)
        self.dataset(run.dataset_id)
        return run

    def datasets(self, pagination: Pagination) -> dict[str, JsonValue]:
        if self.actor.role == "admin":
            return self.repo.page("op_dataset", Dataset, pagination)
        allowed = [
            dataset
            for dataset in self.repo.scan("op_dataset", Dataset)
            if dataset.visibility == "team"
        ]
        return {
            "items": [
                json_data(dataset)
                for dataset in allowed[
                    pagination.offset:pagination.offset + pagination.limit
                ]
            ],
            "total": len(allowed),
            "offset": pagination.offset,
            "limit": pagination.limit,
        }

    @mutation("admin")
    def create_dataset(self, draft: DatasetDraft) -> Dataset:
        dataset = Dataset.model_validate(
            {**self.identity(), **json_data(draft)}
        )
        self.repo.create("op_dataset", dataset)
        self.audit("reports.dataset.created", "op_dataset", dataset.id)
        return dataset

    @mutation("admin")
    def revise_dataset(self, dataset_id: str, draft: DatasetRevision) -> Dataset:
        dataset = self.dataset(dataset_id)
        self.revision(dataset, draft.revision)
        if not dataset.active:
            raise InvalidOperation("Dataset is archived")
        revised = Dataset.model_validate(
            {
                **dataset.model_dump(),
                **draft.model_dump(exclude={"revision"}),
                "definition_version": dataset.definition_version + 1,
            }
        )
        self.repo.save("op_dataset", revised, draft.revision)
        self.audit(
            "reports.dataset.revised",
            "op_dataset",
            revised.id,
            definition_version=revised.definition_version,
        )
        return revised

    @mutation("admin")
    def archive_dataset(self, dataset_id: str, expected: int) -> Dataset:
        dataset = self.dataset(dataset_id)
        self.revision(dataset, expected)
        schedules = self.repo.scan("op_schedule", ReportSchedule)
        if any(
            schedule.dataset_id == dataset.id and schedule.status == "active"
            for schedule in schedules
        ):
            raise InvalidOperation("Pause active schedules before archiving the dataset")
        dataset.active = False
        self.repo.save("op_dataset", dataset, expected)
        self.audit("reports.dataset.archived", "op_dataset", dataset.id)
        return dataset

    def source_rows(self, dataset: Dataset, interval: DateRange) -> list[ReportRow]:
        rows: list[ReportRow] = []
        if dataset.source == "subscriptions":
            for subscription in self.repo.scan("op_subscription", Subscription):
                rows.append(
                    ReportRow(
                        source_id=subscription.id,
                        occurred_on=subscription.starts_on,
                        dimensions={
                            "status": subscription.status,
                            "currency": subscription.currency,
                            "plan_id": subscription.plan_id,
                        },
                        metrics={
                            "count": Decimal("1"),
                            "seats": Decimal(subscription.seats),
                        },
                    )
                )
        elif dataset.source == "invoices":
            for invoice in self.repo.scan("op_invoice", Invoice):
                rows.append(
                    ReportRow(
                        source_id=invoice.id,
                        occurred_on=invoice.issued_on or invoice.created_at.date(),
                        dimensions={
                            "status": invoice.status,
                            "currency": invoice.currency,
                        },
                        metrics={
                            "count": Decimal("1"),
                            "total": invoice.total,
                            "paid": invoice.paid_amount,
                            "balance": (
                                invoice.total - invoice.paid_amount - invoice.credits_applied
                                if invoice.status != "void"
                                else Decimal("0")
                            ),
                        },
                    )
                )
        elif dataset.source == "requests":
            for request in self.repo.scan("op_request", WorkRequest):
                duration = Decimal("0")
                if request.resolved_at is not None:
                    duration = Decimal(
                        int((request.resolved_at - request.opened_at).total_seconds() // 60)
                    )
                rows.append(
                    ReportRow(
                        source_id=request.id,
                        occurred_on=request.opened_at.date(),
                        dimensions={
                            "status": request.status,
                            "priority": request.priority,
                            "queue_id": request.queue_id,
                            "category": request.category,
                        },
                        metrics={
                            "count": Decimal("1"),
                            "duration_minutes": duration,
                        },
                    )
                )
        elif dataset.source == "orders":
            for order in self.repo.scan("op_order", PurchaseOrder):
                rows.append(
                    ReportRow(
                        source_id=order.id,
                        occurred_on=order.created_at.date(),
                        dimensions={
                            "status": order.status,
                            "currency": order.currency,
                            "location_id": order.location_id,
                            "supplier_id": order.supplier_id,
                        },
                        metrics={
                            "count": Decimal("1"),
                            "total": order.total,
                            "quantity": Decimal(sum(line.quantity for line in order.lines)),
                        },
                    )
                )
        elif dataset.source == "movements":
            for movement in self.repo.scan("op_movement", StockMovement):
                rows.append(
                    ReportRow(
                        source_id=movement.id,
                        occurred_on=movement.occurred_on,
                        dimensions={
                            "location_id": movement.location_id,
                            "item_id": movement.item_id,
                            "reason": movement.reason,
                        },
                        metrics={
                            "count": Decimal("1"),
                            "quantity": Decimal(movement.quantity),
                        },
                    )
                )
        else:
            raise InvalidOperation("Report source is not supported")
        selected: list[ReportRow] = []
        for row in rows:
            if not interval.start <= row.occurred_on <= interval.end:
                continue
            if dataset.currency is not None:
                if row.dimensions.get("currency") != dataset.currency:
                    continue
            include = True
            for constraint in dataset.filters:
                present = row.dimensions.get(constraint.dimension) in constraint.values
                if present == constraint.exclude:
                    include = False
                    break
            if include:
                selected.append(row)
        return selected

    def aggregate(
        self,
        dataset: Dataset,
        interval: PreviewInput,
    ) -> tuple[list[AggregateRow], int]:
        interval.checked(366)
        if not dataset.active:
            raise InvalidOperation("Dataset is archived")
        DatasetDraft.model_validate(
            dataset.model_dump(
                exclude={
                    "id",
                    "tenant_id",
                    "revision",
                    "created_at",
                    "updated_at",
                    "active",
                    "definition_version",
                }
            )
        )
        source = self.source_rows(dataset, interval)
        configuration = self.configuration()
        maximum_groups = min(interval.max_groups, configuration.maximum_groups)
        groups: dict[tuple[str, ...], list[ReportRow]] = {}
        if (
            configuration.include_empty_periods
            and not dataset.dimensions
            and dataset.bucket != "none"
        ):
            for offset in range((interval.end - interval.start).days + 1):
                day = interval.start + timedelta(days=offset)
                key = (bucket_label(day, dataset.bucket),)
                if key not in groups and len(groups) >= maximum_groups:
                    raise InvalidOperation("Empty report periods exceed the group limit")
                groups.setdefault(key, [])
        for row in source:
            key = (
                bucket_label(row.occurred_on, dataset.bucket),
                *(row.dimensions[dimension] for dimension in dataset.dimensions),
            )
            if key not in groups and len(groups) >= maximum_groups:
                raise InvalidOperation("Report exceeds group limit; narrow filters or date range")
            groups.setdefault(key, []).append(row)
        results: list[AggregateRow] = []
        for key in sorted(groups):
            members = groups[key]
            values: dict[str, str] = {}
            for spec in dataset.metrics:
                samples = [row.metrics[spec.metric] for row in members]
                if not samples:
                    result = Decimal("0")
                elif spec.aggregation == "sum":
                    result = sum(samples, Decimal("0"))
                elif spec.aggregation == "minimum":
                    result = min(samples)
                elif spec.aggregation == "maximum":
                    result = max(samples)
                else:
                    result = (
                        sum(samples, Decimal("0")) / Decimal(len(samples))
                    ).quantize(Decimal("0.0001"))
                values[f"{spec.metric}_{spec.aggregation}"] = format(result, "f")
            results.append(
                AggregateRow(
                    bucket=key[0],
                    dimensions={
                        dimension: key[index + 1]
                        for index, dimension in enumerate(dataset.dimensions)
                    },
                    values=values,
                    source_count=len(members),
                )
            )
        return results, len(source)

    def preview(self, dataset_id: str, interval: PreviewInput) -> dict[str, JsonValue]:
        dataset = self.dataset(dataset_id)
        rows, count = self.aggregate(dataset, interval)
        return {
            "dataset_id": dataset.id,
            "definition_version": dataset.definition_version,
            "start": interval.start.isoformat(),
            "end": interval.end.isoformat(),
            "source_count": count,
            "group_count": len(rows),
            "rows": [json_data(row) for row in rows],
        }

    @mutation("admin", "agent")
    def run_manual(self, dataset_id: str, draft: ManualRunInput) -> ReportRun:
        payload = {"dataset_id": dataset_id, **json_data(draft)}
        previous = self.previous("report_run", draft.key, payload)
        if previous is not None:
            return self.run(previous.resource_id)
        dataset = self.dataset(dataset_id)
        rows, count = self.aggregate(dataset, draft)
        at = moment()
        run = ReportRun.model_validate(
            {
                **self.identity(),
                "dataset_id": dataset.id,
                "definition_version": dataset.definition_version,
                "start": draft.start,
                "end": draft.end,
                "due_at": at,
                "started_at": at,
                "completed_at": moment(),
                "status": "completed",
                "source_count": count,
                "group_count": len(rows),
                "rows": [row.model_dump() for row in rows],
                "requested_by": self.actor.id,
            }
        )
        self.repo.create("op_report_run", run)
        self.remember(
            "report_run",
            draft.key,
            payload,
            "op_report_run",
            run.id,
        )
        self.audit("reports.run.completed", "op_report_run", run.id)
        return run

    @mutation("admin")
    def create_schedule(self, draft: ScheduleDraft) -> ReportSchedule:
        dataset = self.dataset(draft.dataset_id)
        if not dataset.active:
            raise InvalidOperation("Dataset is archived")
        configuration = self.configuration()
        schedules = self.repo.scan("op_schedule", ReportSchedule)
        if sum(schedule.status != "archived" for schedule in schedules) >= configuration.maximum_schedules:
            raise InvalidOperation("Schedule limit has been reached")
        now = moment()
        if not now - timedelta(days=1) <= draft.starts_at <= now + timedelta(days=366):
            raise InvalidOperation("Schedule start is outside permitted limits")
        schedule = ReportSchedule.model_validate(
            {
                **self.identity(),
                **draft.model_dump(),
                "next_run_at": draft.starts_at,
            }
        )
        schedule.next_run_at = next_scheduled(
            schedule,
            max(draft.starts_at, now) - timedelta(microseconds=1),
        )
        self.repo.create("op_schedule", schedule)
        self.audit("reports.schedule.created", "op_schedule", schedule.id)
        return schedule

    @mutation("admin")
    def pause_schedule(self, schedule_id: str, expected: int) -> ReportSchedule:
        schedule = self.schedule(schedule_id)
        self.revision(schedule, expected)
        if schedule.status != "active":
            raise InvalidOperation("Only active schedules can pause")
        schedule.status = "paused"
        self.repo.save("op_schedule", schedule, expected)
        self.audit("reports.schedule.paused", "op_schedule", schedule.id)
        return schedule

    @mutation("admin")
    def resume_schedule(self, schedule_id: str, expected: int) -> ReportSchedule:
        schedule = self.schedule(schedule_id)
        self.revision(schedule, expected)
        if schedule.status != "paused":
            raise InvalidOperation("Schedule is not paused")
        dataset = self.dataset(schedule.dataset_id)
        if not dataset.active:
            raise InvalidOperation("Dataset is archived")
        schedule.status = "active"
        schedule.consecutive_failures = 0
        schedule.next_run_at = next_scheduled(schedule, moment())
        self.repo.save("op_schedule", schedule, expected)
        self.audit("reports.schedule.resumed", "op_schedule", schedule.id)
        return schedule

    @mutation("admin")
    def archive_schedule(self, schedule_id: str, expected: int) -> ReportSchedule:
        schedule = self.schedule(schedule_id)
        self.revision(schedule, expected)
        if schedule.status == "archived":
            raise InvalidOperation("Schedule is already archived")
        schedule.status = "archived"
        self.repo.save("op_schedule", schedule, expected)
        self.audit("reports.schedule.archived", "op_schedule", schedule.id)
        return schedule

    def execute_scheduled(
        self,
        schedule: ReportSchedule,
        observed: datetime,
    ) -> ReportRun:
        due_at = schedule.next_run_at
        token = hashlib.sha256(
            f"{schedule.id}:{due_at.isoformat()}".encode()
        ).hexdigest()
        payload: dict[str, JsonValue] = {
            "schedule_id": schedule.id,
            "due_at": due_at.isoformat(),
        }
        previous = self.previous("scheduled_report", token, payload)
        if previous is not None:
            return self.run(previous.resource_id)
        dataset = self.dataset(schedule.dataset_id)
        local_due = due_at.astimezone(ZoneInfo(schedule.timezone))
        end = local_due.date() - timedelta(days=1)
        start = end - timedelta(days=schedule.lookback_days - 1)
        run = self.make(
            ReportRun,
            schedule_id=schedule.id,
            dataset_id=dataset.id,
            definition_version=dataset.definition_version,
            start=start.isoformat(),
            end=end.isoformat(),
            due_at=due_at.isoformat(),
            started_at=observed.isoformat(),
            requested_by=self.actor.id,
        )
        try:
            rows, count = self.aggregate(
                dataset,
                PreviewInput(start=start, end=end),
            )
            run.rows = rows
            run.source_count = count
            run.group_count = len(rows)
            run.status = "completed"
        except InvalidOperation:
            run.status = "failed"
            run.failure_code = (
                "processing_limit"
                if dataset.active
                else "definition_unavailable"
            )
        run.completed_at = moment()
        self.repo.create("op_report_run", run)
        if run.status == "completed":
            try:
                self.export_run(
                    run.id,
                    ExportInput(
                        format=schedule.format,
                        key=token,
                        retention_days=self.configuration().export_retention_days,
                    ),
                )
            except InvalidOperation:
                run.status = "failed"
                run.failure_code = "processing_limit"
                self.repo.save("op_report_run", run, run.revision)
        expected = schedule.revision
        schedule.last_run_at = due_at
        schedule.next_run_at = next_scheduled(schedule, max(due_at, observed))
        if run.status == "completed":
            schedule.completed_runs += 1
            schedule.consecutive_failures = 0
            if schedule.notify_recipient_ids:
                from app.operations.notifications import NotificationService

                notification_service = NotificationService(self.session, self.actor)
                for recipient_id in schedule.notify_recipient_ids:
                    notification_service.report_ready(
                        recipient_id,
                        schedule.name,
                        run.id,
                        token,
                    )
        else:
            schedule.consecutive_failures += 1
            if schedule.consecutive_failures >= 3:
                schedule.status = "paused"
        self.repo.save("op_schedule", schedule, expected)
        self.remember(
            "scheduled_report",
            token,
            payload,
            "op_report_run",
            run.id,
        )
        self.audit(
            "reports.schedule.executed",
            "op_schedule",
            schedule.id,
            run_id=run.id,
            status=run.status,
        )
        return run

    @mutation("admin")
    def run_due(self, draft: DueRunInput) -> dict[str, JsonValue]:
        if not self.configuration().scheduled_reports_enabled:
            raise InvalidOperation("Scheduled report processing is disabled")
        observed = moment(draft.at)
        if abs((observed - moment()).total_seconds()) > 86400:
            raise InvalidOperation("Scheduler observation must be within one day")
        schedules = [
            schedule
            for schedule in self.repo.scan("op_schedule", ReportSchedule)
            if schedule.status == "active" and schedule.next_run_at <= observed
        ]
        schedules.sort(key=lambda schedule: (schedule.next_run_at, schedule.id))
        runs: list[JsonValue] = []
        for schedule in schedules[:draft.limit]:
            runs.append(json_data(self.execute_scheduled(schedule, observed)))
        return {
            "runs": runs,
            "remaining": max(len(schedules) - draft.limit, 0),
        }

    def render_csv(self, run: ReportRun) -> str:
        dataset = self.dataset(run.dataset_id)
        dimensions = list(dataset.dimensions)
        metrics = [
            f"{metric.metric}_{metric.aggregation}"
            for metric in dataset.metrics
        ]
        if run.rows:
            dimensions = sorted(run.rows[0].dimensions)
            metrics = sorted(run.rows[0].values)
        output = io.StringIO(newline="")
        writer = csv.writer(output, lineterminator="\r\n")
        writer.writerow(["period", *dimensions, *metrics, "source_count"])
        for row in run.rows:
            cells = [
                row.bucket,
                *(row.dimensions.get(name, "") for name in dimensions),
                *(row.values.get(name, "") for name in metrics),
                str(row.source_count),
            ]
            writer.writerow([spreadsheet_cell(cell) for cell in cells])
        return output.getvalue()

    @mutation("admin", "agent")
    def export_run(self, run_id: str, draft: ExportInput) -> ExportHistory:
        payload = {"run_id": run_id, **json_data(draft)}
        previous = self.previous("report_export", draft.key, payload)
        if previous is not None:
            return self.export(previous.resource_id)
        run = self.run(run_id)
        if draft.retention_days > self.configuration().export_retention_days:
            raise InvalidOperation("Export retention exceeds the configured maximum")
        if run.status != "completed":
            raise InvalidOperation("Only completed reports can be exported")
        if draft.format == "csv":
            content = self.render_csv(run)
            media_type = "text/csv; charset=utf-8"
        else:
            content = json.dumps(
                {
                    "run_id": run.id,
                    "start": run.start.isoformat(),
                    "end": run.end.isoformat(),
                    "rows": [json_data(row) for row in run.rows],
                },
                ensure_ascii=True,
                sort_keys=True,
                allow_nan=False,
            )
            media_type = "application/json"
        encoded = content.encode("utf-8")
        if len(encoded) > 262144:
            raise InvalidOperation("Export exceeds two hundred fifty-six KiB")
        export = self.make(
            ExportHistory,
            run_id=run.id,
            dataset_id=run.dataset_id,
            format=draft.format,
            media_type=media_type,
            content=content,
            sha256=hashlib.sha256(encoded).hexdigest(),
            byte_count=len(encoded),
            row_count=len(run.rows),
            exported_by=self.actor.id,
            expires_at=(
                moment() + timedelta(days=draft.retention_days)
            ).isoformat(),
        )
        self.repo.create("op_export", export)
        self.remember(
            "report_export",
            draft.key,
            payload,
            "op_export",
            export.id,
        )
        self.audit(
            "reports.export.created",
            "op_export",
            export.id,
            format=draft.format,
            bytes=len(encoded),
        )
        return export

    def export(self, export_id: str) -> ExportHistory:
        export = self.repo.get("op_export", export_id, ExportHistory)
        self.dataset(export.dataset_id)
        if export.expires_at <= moment():
            raise InvalidOperation("Export has expired")
        if hashlib.sha256(export.content.encode("utf-8")).hexdigest() != export.sha256:
            raise InvalidOperation("Export integrity check failed")
        return export

    @mutation("admin", "agent")
    def download_export(self, export_id: str, expected: int) -> ExportHistory:
        export = self.export(export_id)
        self.revision(export, expected)
        export.downloaded += 1
        self.repo.save("op_export", export, expected)
        self.audit("reports.export.downloaded", "op_export", export.id)
        return export

    def run_history(self, schedule_id: str) -> dict[str, JsonValue]:
        schedule = self.schedule(schedule_id)
        runs = self.repo.related(
            "op_report_run",
            ReportRun,
            "schedule_id",
            schedule.id,
        )
        runs.sort(key=lambda run: (run.due_at, run.id), reverse=True)
        return {
            "schedule_id": schedule.id,
            "runs": [json_data(run) for run in runs],
            "total": len(runs),
            "successful": sum(run.status == "completed" for run in runs),
            "failed": sum(run.status == "failed" for run in runs),
        }

    def export_history(self, run_id: str) -> dict[str, JsonValue]:
        run = self.run(run_id)
        exports = self.repo.related(
            "op_export",
            ExportHistory,
            "run_id",
            run.id,
        )
        rows: list[JsonValue] = []
        now = moment()
        for export in sorted(exports, key=lambda value: value.created_at):
            public = json_data(export)
            public.pop("content", None)
            public["available"] = export.expires_at > now
            rows.append(public)
        return {
            "run_id": run.id,
            "exports": rows,
        }
