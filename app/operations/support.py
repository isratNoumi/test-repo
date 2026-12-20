from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator, model_validator

from app.core.domain import AccessDenied, InvalidOperation, JsonValue
from app.operations.foundation import (
    DateRange,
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
)
from app.operations.governance import SupportConfiguration, active_configuration

Priority = Literal["low", "normal", "high", "urgent"]
RequestStatus = Literal["waiting", "assigned", "active", "pending", "resolved", "closed"]


class OpeningWindow(Model):
    weekday: int = Field(ge=0, le=6)
    opens: time
    closes: time

    @model_validator(mode="after")
    def valid_window(self) -> OpeningWindow:
        if self.opens.tzinfo is not None or self.closes.tzinfo is not None:
            raise ValueError("Opening hours use local wall time")
        if self.opens.second or self.closes.second:
            raise ValueError("Opening hours must align to minutes")
        if self.opens.microsecond or self.closes.microsecond:
            raise ValueError("Opening hours must align to minutes")
        if self.closes <= self.opens:
            raise ValueError("Closing time must follow opening time")
        return self


class CalendarDraft(Model):
    name: Title
    timezone: str = Field(default="UTC", min_length=1, max_length=80)
    windows: list[OpeningWindow] = Field(min_length=1, max_length=28)
    holidays: list[date] = Field(default_factory=list, max_length=100)

    @field_validator("timezone")
    @classmethod
    def recognized_timezone(cls, value: str) -> str:
        if value.startswith(("/", "\\")) or ".." in value or "\\" in value:
            raise ValueError("Timezone must be an IANA name")
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("Timezone is not available") from None
        return value

    @model_validator(mode="after")
    def windows_do_not_overlap(self) -> CalendarDraft:
        for day in range(7):
            windows = sorted(
                (window for window in self.windows if window.weekday == day),
                key=lambda window: window.opens,
            )
            for first, second in zip(windows, windows[1:]):
                if second.opens < first.closes:
                    raise ValueError("Opening windows must not overlap")
        if len(set(self.holidays)) != len(self.holidays):
            raise ValueError("Holiday dates must be distinct")
        return self


class BusinessCalendar(Entity):
    name: Title
    timezone: str
    windows: list[OpeningWindow]
    holidays: list[date]
    active: bool = True


class CalendarRevision(CalendarDraft):
    revision: int = Field(ge=1)


class Target(Model):
    priority: Priority
    response_minutes: int = Field(ge=1, le=10080)
    resolution_minutes: int = Field(ge=1, le=43200)

    @model_validator(mode="after")
    def resolution_after_response(self) -> Target:
        if self.resolution_minutes < self.response_minutes:
            raise ValueError("Resolution target must cover response target")
        return self


class EscalationStep(Model):
    after_minutes: int = Field(ge=0, le=43200)
    notify_role: Literal["admin", "agent"]
    action: Literal["notify", "raise_priority", "requeue"] = "notify"


class PolicyDraft(Model):
    name: Title
    calendar_id: Identifier
    targets: list[Target] = Field(min_length=4, max_length=4)
    escalations: list[EscalationStep] = Field(default_factory=list, max_length=10)
    pause_while_pending: bool = True
    reopen_window_days: int = Field(default=14, ge=0, le=90)

    @model_validator(mode="after")
    def distinct_targets(self) -> PolicyDraft:
        if {target.priority for target in self.targets} != {
            "low",
            "normal",
            "high",
            "urgent",
        }:
            raise ValueError("Each priority requires exactly one target")
        thresholds = [step.after_minutes for step in self.escalations]
        if thresholds != sorted(set(thresholds)):
            raise ValueError("Escalation thresholds must be distinct and increasing")
        return self


class ServicePolicy(Entity):
    name: Title
    calendar_id: Identifier
    targets: list[Target]
    escalations: list[EscalationStep]
    pause_while_pending: bool
    reopen_window_days: int
    active: bool = True


class QueueDraft(Model):
    name: Title
    policy_id: Identifier
    members: list[Identifier] = Field(min_length=1, max_length=100)
    assignment: Literal["round_robin", "least_loaded", "manual"] = "least_loaded"
    capacity_per_member: int = Field(default=20, ge=1, le=200)
    accepted_priorities: list[Priority] = Field(
        default_factory=lambda: ["low", "normal", "high", "urgent"],
        min_length=1,
        max_length=4,
    )
    description: Note = ""

    @model_validator(mode="after")
    def distinct_members(self) -> QueueDraft:
        if len(set(self.members)) != len(self.members):
            raise ValueError("Queue members must be distinct")
        if len(set(self.accepted_priorities)) != len(self.accepted_priorities):
            raise ValueError("Queue priorities must be distinct")
        return self


class SupportQueue(Entity):
    name: Title
    policy_id: Identifier
    members: list[Identifier]
    assignment: Literal["round_robin", "least_loaded", "manual"]
    capacity_per_member: int
    accepted_priorities: list[Priority]
    description: Note
    cursor: int = 0
    active: bool = True


class QueueRevision(QueueDraft):
    revision: int = Field(ge=1)


class RequestDraft(Model):
    queue_id: Identifier
    subject: Title
    summary: Note = Field(min_length=1)
    priority: Priority = "normal"
    requester_reference: Identifier
    category: Literal["access", "billing", "equipment", "service", "other"] = "service"
    key: Identifier


class WorkRequest(Entity):
    queue_id: Identifier
    policy_id: Identifier
    calendar_id: Identifier
    subject: Title
    summary: Note
    priority: Priority
    requester_reference: Identifier
    category: str
    status: RequestStatus = "waiting"
    assigned_to: Identifier | None = None
    opened_at: datetime
    response_due: datetime
    resolution_due: datetime
    responded_at: datetime | None = None
    resolved_at: datetime | None = None
    closed_at: datetime | None = None
    pending_since: datetime | None = None
    paused_minutes: int = 0
    response_minutes: int
    resolution_minutes: int
    pause_while_pending: bool
    reopen_window_days: int
    resolution: Note = ""
    reopen_count: int = 0
    escalation_level: int = 0
    last_activity_at: datetime

    @field_validator(
        "opened_at",
        "response_due",
        "resolution_due",
        "last_activity_at",
    )
    @classmethod
    def timestamps_are_aware(cls, value: datetime) -> datetime:
        return aware(value)


class WorkLog(Entity):
    request_id: Identifier
    actor_id: Identifier
    activity: Literal[
        "opened",
        "assigned",
        "started",
        "response",
        "pending",
        "resumed",
        "resolved",
        "closed",
        "reopened",
        "transferred",
        "priority_changed",
        "note",
    ]
    body: Note
    at: datetime
    minutes: int = Field(default=0, ge=0, le=1440)
    visible_to_requester: bool = False


class RequestAction(RevisionInput):
    note: Note = ""
    at: datetime | None = None


class AssignmentInput(RequestAction):
    member_id: Identifier | None = None


class ResponseInput(RequestAction):
    note: Note = Field(min_length=1)
    minutes: int = Field(default=0, ge=0, le=1440)
    visible_to_requester: bool = True


class TransferInput(RequestAction):
    queue_id: Identifier


class PriorityInput(RequestAction):
    priority: Priority


class EscalationEvent(Entity):
    request_id: Identifier
    policy_id: Identifier
    level: int
    notify_role: str
    action: str
    overdue_minutes: int
    observed_at: datetime
    acknowledged_by: Identifier | None = None
    acknowledged_at: datetime | None = None


class EscalationInput(Model):
    at: datetime | None = None
    limit: int = Field(default=100, ge=1, le=100)


def local_boundary(day: date, clock: time, zone: ZoneInfo, *, closing: bool) -> datetime:
    local = datetime.combine(day, clock, tzinfo=zone)
    alternate = local.replace(fold=1)
    first_utc = local.astimezone(timezone.utc)
    second_utc = alternate.astimezone(timezone.utc)
    if first_utc != second_utc:
        first_back = first_utc.astimezone(zone).replace(tzinfo=None)
        second_back = second_utc.astimezone(zone).replace(tzinfo=None)
        target = datetime.combine(day, clock)
        valid = []
        if first_back == target:
            valid.append(first_utc)
        if second_back == target:
            valid.append(second_utc)
        if valid:
            return max(valid) if closing else min(valid)
        return max(first_utc, second_utc)
    return first_utc


def day_intervals(
    calendar: BusinessCalendar,
    day: date,
) -> list[tuple[datetime, datetime]]:
    if day in calendar.holidays:
        return []
    zone = ZoneInfo(calendar.timezone)
    intervals: list[tuple[datetime, datetime]] = []
    for window in calendar.windows:
        if window.weekday != day.weekday():
            continue
        start = local_boundary(day, window.opens, zone, closing=False)
        end = local_boundary(day, window.closes, zone, closing=True)
        if end > start:
            intervals.append((start, end))
    return sorted(intervals)


def add_business_minutes(
    calendar: BusinessCalendar,
    start: datetime,
    minutes: int,
) -> datetime:
    if not 0 <= minutes <= 100000:
        raise InvalidOperation("Business duration is outside permitted limits")
    cursor = aware(start)
    if minutes == 0:
        return cursor
    remaining = timedelta(minutes=minutes)
    local_day = cursor.astimezone(ZoneInfo(calendar.timezone)).date()
    for day_offset in range(731):
        day = local_day + timedelta(days=day_offset)
        for opens, closes in day_intervals(calendar, day):
            actual_start = max(cursor, opens)
            if actual_start >= closes:
                continue
            available = closes - actual_start
            if available >= remaining:
                return actual_start + remaining
            remaining -= available
        cursor = datetime.combine(
            day + timedelta(days=1),
            time.min,
            tzinfo=ZoneInfo(calendar.timezone),
        ).astimezone(timezone.utc)
    raise InvalidOperation("Calendar cannot satisfy the duration within two years")


def business_minutes_between(
    calendar: BusinessCalendar,
    start: datetime,
    end: datetime,
) -> int:
    start = aware(start)
    end = aware(end)
    if end < start:
        raise InvalidOperation("End precedes start")
    if end - start > timedelta(days=731):
        raise InvalidOperation("Business interval exceeds two years")
    zone = ZoneInfo(calendar.timezone)
    first_day = start.astimezone(zone).date()
    last_day = end.astimezone(zone).date()
    seconds = 0.0
    for day_offset in range((last_day - first_day).days + 1):
        day = first_day + timedelta(days=day_offset)
        for opens, closes in day_intervals(calendar, day):
            left = max(start, opens)
            right = min(end, closes)
            if right > left:
                seconds += (right - left).total_seconds()
    return int(seconds // 60)


class SupportService(Service):
    def configuration(self) -> SupportConfiguration:
        value = active_configuration(self, "support")
        if not isinstance(value, SupportConfiguration):
            raise InvalidOperation("Support configuration has an unexpected section")
        return value

    def calendar(self, calendar_id: str) -> BusinessCalendar:
        return self.repo.get("op_calendar", calendar_id, BusinessCalendar)

    def policy(self, policy_id: str) -> ServicePolicy:
        return self.repo.get("op_policy", policy_id, ServicePolicy)

    def queue(self, queue_id: str) -> SupportQueue:
        return self.repo.get("op_queue", queue_id, SupportQueue)

    def request(self, request_id: str) -> WorkRequest:
        return self.repo.get("op_request", request_id, WorkRequest)

    def queues(self, pagination: Pagination) -> dict[str, JsonValue]:
        return self.repo.page("op_queue", SupportQueue, pagination)

    def requests(self, pagination: Pagination) -> dict[str, JsonValue]:
        return self.repo.page("op_request", WorkRequest, pagination)

    @mutation("admin")
    def create_calendar(self, draft: CalendarDraft) -> BusinessCalendar:
        calendar = BusinessCalendar.model_validate(
            {**self.identity(), **json_data(draft)}
        )
        self.repo.create("op_calendar", calendar)
        self.audit("support.calendar.created", "op_calendar", calendar.id)
        return calendar

    @mutation("admin")
    def revise_calendar(
        self,
        calendar_id: str,
        draft: CalendarRevision,
    ) -> BusinessCalendar:
        calendar = self.calendar(calendar_id)
        self.revision(calendar, draft.revision)
        active = [
            request
            for request in self.repo.scan("op_request", WorkRequest)
            if request.calendar_id == calendar.id
            and request.status not in {"resolved", "closed"}
        ]
        if active:
            raise InvalidOperation("Calendar has active commitments; create a new calendar")
        updated = BusinessCalendar.model_validate(
            {
                **calendar.model_dump(),
                **draft.model_dump(exclude={"revision"}),
            }
        )
        self.repo.save("op_calendar", updated, draft.revision)
        self.audit("support.calendar.revised", "op_calendar", updated.id)
        return updated

    @mutation("admin")
    def create_policy(self, draft: PolicyDraft) -> ServicePolicy:
        calendar = self.calendar(draft.calendar_id)
        if not calendar.active:
            raise InvalidOperation("Calendar is inactive")
        policy = ServicePolicy.model_validate(
            {**self.identity(), **json_data(draft)}
        )
        self.repo.create("op_policy", policy)
        self.audit("support.policy.created", "op_policy", policy.id)
        return policy

    @mutation("admin")
    def archive_policy(self, policy_id: str, expected: int) -> ServicePolicy:
        policy = self.policy(policy_id)
        self.revision(policy, expected)
        queues = self.repo.scan("op_queue", SupportQueue)
        if any(queue.active and queue.policy_id == policy.id for queue in queues):
            raise InvalidOperation("Policy is still used by an active queue")
        policy.active = False
        self.repo.save("op_policy", policy, expected)
        self.audit("support.policy.archived", "op_policy", policy.id)
        return policy

    @mutation("admin")
    def create_queue(self, draft: QueueDraft) -> SupportQueue:
        policy = self.policy(draft.policy_id)
        if not policy.active:
            raise InvalidOperation("Policy is inactive")
        queue = SupportQueue.model_validate(
            {**self.identity(), **json_data(draft)}
        )
        self.repo.create("op_queue", queue)
        self.audit("support.queue.created", "op_queue", queue.id)
        return queue

    @mutation("admin")
    def revise_queue(self, queue_id: str, draft: QueueRevision) -> SupportQueue:
        queue = self.queue(queue_id)
        self.revision(queue, draft.revision)
        policy = self.policy(draft.policy_id)
        if not policy.active:
            raise InvalidOperation("Policy is inactive")
        requests = self.repo.scan("op_request", WorkRequest)
        removed = set(queue.members) - set(draft.members)
        if any(
            request.queue_id == queue.id
            and request.status not in {"resolved", "closed"}
            and request.assigned_to in removed
            for request in requests
        ):
            raise InvalidOperation("Reassign open work before removing queue members")
        updated = SupportQueue.model_validate(
            {
                **queue.model_dump(),
                **draft.model_dump(exclude={"revision"}),
                "cursor": queue.cursor % len(draft.members),
            }
        )
        self.repo.save("op_queue", updated, draft.revision)
        self.audit("support.queue.revised", "op_queue", updated.id)
        return updated

    @mutation("admin")
    def archive_queue(self, queue_id: str, expected: int) -> SupportQueue:
        queue = self.queue(queue_id)
        self.revision(queue, expected)
        if any(
            request.queue_id == queue.id
            and request.status not in {"resolved", "closed"}
            for request in self.repo.scan("op_request", WorkRequest)
        ):
            raise InvalidOperation("Queue still contains open work")
        queue.active = False
        self.repo.save("op_queue", queue, expected)
        self.audit("support.queue.archived", "op_queue", queue.id)
        return queue

    def log(
        self,
        request: WorkRequest,
        activity: Literal[
            "opened",
            "assigned",
            "started",
            "response",
            "pending",
            "resumed",
            "resolved",
            "closed",
            "reopened",
            "transferred",
            "priority_changed",
            "note",
        ],
        body: str,
        at: datetime,
        minutes: int = 0,
        visible: bool = False,
    ) -> WorkLog:
        entry = self.make(
            WorkLog,
            request_id=request.id,
            actor_id=self.actor.id,
            activity=activity,
            body=body,
            at=at.isoformat(),
            minutes=minutes,
            visible_to_requester=visible,
        )
        return self.repo.create("op_worklog", entry)

    def action_time(self, request: WorkRequest, supplied: datetime | None) -> datetime:
        at = moment(supplied)
        if at < request.last_activity_at:
            raise InvalidOperation("Activity cannot precede the previous activity")
        now = moment()
        if at > now + timedelta(minutes=5) or at < now - timedelta(days=366):
            raise InvalidOperation("Activity timestamp is outside permitted bounds")
        return at

    def authorize_member(self, queue: SupportQueue) -> None:
        if self.actor.role != "admin" and self.actor.id not in queue.members:
            raise AccessDenied("Queue membership is required")

    def actionable(self, request_id: str, expected: int) -> WorkRequest:
        request = self.request(request_id)
        self.revision(request, expected)
        self.authorize_member(self.queue(request.queue_id))
        if request.status in {"resolved", "closed"}:
            raise InvalidOperation("Request is no longer active")
        return request

    def target(self, policy: ServicePolicy, priority: Priority) -> Target:
        for target in policy.targets:
            if target.priority == priority:
                return target
        raise InvalidOperation("Policy does not define the requested priority")

    @mutation("admin", "agent")
    def open_request(self, draft: RequestDraft) -> WorkRequest:
        payload = json_data(draft)
        previous = self.previous("request_open", draft.key, payload)
        if previous is not None:
            return self.request(previous.resource_id)
        queue = self.queue(draft.queue_id)
        self.authorize_member(queue)
        if not queue.active:
            raise InvalidOperation("Queue is archived")
        if draft.priority not in queue.accepted_priorities:
            raise InvalidOperation("Queue does not accept this priority")
        open_count = sum(
            request.requester_reference == draft.requester_reference
            and request.status not in {"resolved", "closed"}
            for request in self.repo.scan("op_request", WorkRequest)
        )
        if open_count >= self.configuration().maximum_open_per_requester:
            raise InvalidOperation("Requester has reached the open-work limit")
        policy = self.policy(queue.policy_id)
        if not policy.active:
            raise InvalidOperation("Queue policy is inactive")
        calendar = self.calendar(policy.calendar_id)
        target = self.target(policy, draft.priority)
        at = moment()
        request = self.make(
            WorkRequest,
            queue_id=queue.id,
            policy_id=policy.id,
            calendar_id=calendar.id,
            subject=draft.subject,
            summary=draft.summary,
            priority=draft.priority,
            requester_reference=draft.requester_reference,
            category=draft.category,
            opened_at=at.isoformat(),
            response_due=add_business_minutes(
                calendar,
                at,
                target.response_minutes,
            ).isoformat(),
            resolution_due=add_business_minutes(
                calendar,
                at,
                target.resolution_minutes,
            ).isoformat(),
            response_minutes=target.response_minutes,
            resolution_minutes=target.resolution_minutes,
            pause_while_pending=policy.pause_while_pending,
            reopen_window_days=policy.reopen_window_days,
            last_activity_at=at.isoformat(),
        )
        self.repo.create("op_request", request)
        self.log(request, "opened", draft.summary, at)
        self.remember(
            "request_open",
            draft.key,
            payload,
            "op_request",
            request.id,
        )
        self.audit("support.request.opened", "op_request", request.id)
        return request

    def member_loads(self, queue: SupportQueue) -> dict[str, int]:
        loads = {member: 0 for member in queue.members}
        for request in self.repo.scan("op_request", WorkRequest):
            if request.queue_id != queue.id:
                continue
            if request.status in {"resolved", "closed"}:
                continue
            if request.assigned_to in loads:
                member = request.assigned_to
                if member is not None:
                    loads[member] += 1
        return loads

    @mutation("admin", "agent")
    def assign(self, request_id: str, draft: AssignmentInput) -> WorkRequest:
        request = self.actionable(request_id, draft.revision)
        queue = self.queue(request.queue_id)
        at = self.action_time(request, draft.at)
        loads = self.member_loads(queue)
        if request.assigned_to in loads and request.assigned_to is not None:
            loads[request.assigned_to] -= 1
        member = draft.member_id
        if member is None:
            available = [
                candidate
                for candidate in queue.members
                if loads[candidate] < queue.capacity_per_member
            ]
            if not available:
                raise InvalidOperation("Queue members have reached capacity")
            if queue.assignment == "manual":
                raise InvalidOperation("Manual assignment requires a member")
            if queue.assignment == "least_loaded":
                member = min(available, key=lambda candidate: (loads[candidate], candidate))
            else:
                member = next(
                    queue.members[(queue.cursor + offset) % len(queue.members)]
                    for offset in range(len(queue.members))
                    if queue.members[(queue.cursor + offset) % len(queue.members)]
                    in available
                )
                expected_queue = queue.revision
                queue.cursor = (queue.members.index(member) + 1) % len(queue.members)
                self.repo.save("op_queue", queue, expected_queue)
        if member not in queue.members:
            raise InvalidOperation("Assignee is not a queue member")
        if loads[member] >= queue.capacity_per_member:
            raise InvalidOperation("Assignee has reached capacity")
        request.assigned_to = member
        if request.status == "waiting":
            request.status = "assigned"
        request.last_activity_at = at
        self.repo.save("op_request", request, draft.revision)
        self.log(request, "assigned", draft.note, at)
        self.audit(
            "support.request.assigned",
            "op_request",
            request.id,
            member_id=member,
        )
        return request

    @mutation("admin", "agent")
    def start(self, request_id: str, draft: RequestAction) -> WorkRequest:
        request = self.actionable(request_id, draft.revision)
        if request.status != "assigned" or request.assigned_to is None:
            raise InvalidOperation("Assign the request before starting work")
        if self.actor.role != "admin" and self.actor.id != request.assigned_to:
            raise AccessDenied("Only the assignee may start this request")
        at = self.action_time(request, draft.at)
        request.status = "active"
        request.last_activity_at = at
        self.repo.save("op_request", request, draft.revision)
        self.log(request, "started", draft.note, at)
        self.audit("support.request.started", "op_request", request.id)
        return request

    @mutation("admin", "agent")
    def respond(self, request_id: str, draft: ResponseInput) -> WorkRequest:
        request = self.actionable(request_id, draft.revision)
        if request.assigned_to is None:
            raise InvalidOperation("Assign the request before responding")
        at = self.action_time(request, draft.at)
        if draft.visible_to_requester and request.responded_at is None:
            request.responded_at = at
        request.last_activity_at = at
        self.repo.save("op_request", request, draft.revision)
        self.log(
            request,
            "response",
            draft.note,
            at,
            draft.minutes,
            draft.visible_to_requester,
        )
        self.audit("support.request.responded", "op_request", request.id)
        return request

    @mutation("admin", "agent")
    def pend(self, request_id: str, draft: RequestAction) -> WorkRequest:
        request = self.actionable(request_id, draft.revision)
        if request.status not in {"assigned", "active"}:
            raise InvalidOperation("Only assigned or active work can be put on hold")
        if not draft.note:
            raise InvalidOperation("Pending work requires a reason")
        at = self.action_time(request, draft.at)
        request.pending_since = at
        request.status = "pending"
        request.last_activity_at = at
        self.repo.save("op_request", request, draft.revision)
        self.log(request, "pending", draft.note, at)
        self.audit("support.request.pending", "op_request", request.id)
        return request

    def resume_clock(self, request: WorkRequest, at: datetime) -> None:
        if request.pending_since is None:
            return
        if request.pause_while_pending:
            calendar = self.calendar(request.calendar_id)
            minutes = business_minutes_between(calendar, request.pending_since, at)
            request.paused_minutes += minutes
            request.resolution_due = add_business_minutes(
                calendar,
                request.resolution_due,
                minutes,
            )
            if request.responded_at is None:
                request.response_due = add_business_minutes(
                    calendar,
                    request.response_due,
                    minutes,
                )
        request.pending_since = None

    @mutation("admin", "agent")
    def resume(self, request_id: str, draft: RequestAction) -> WorkRequest:
        request = self.actionable(request_id, draft.revision)
        if request.status != "pending":
            raise InvalidOperation("Request is not pending")
        at = self.action_time(request, draft.at)
        self.resume_clock(request, at)
        request.status = "active"
        request.last_activity_at = at
        self.repo.save("op_request", request, draft.revision)
        self.log(request, "resumed", draft.note, at)
        self.audit("support.request.resumed", "op_request", request.id)
        return request

    @mutation("admin", "agent")
    def resolve(self, request_id: str, draft: RequestAction) -> WorkRequest:
        request = self.actionable(request_id, draft.revision)
        if request.assigned_to is None:
            raise InvalidOperation("Unassigned work cannot be resolved")
        if not draft.note:
            raise InvalidOperation("Resolution requires a summary")
        at = self.action_time(request, draft.at)
        self.resume_clock(request, at)
        request.status = "resolved"
        request.resolution = draft.note
        request.resolved_at = at
        if request.responded_at is None:
            request.responded_at = at
        request.last_activity_at = at
        self.repo.save("op_request", request, draft.revision)
        self.log(request, "resolved", draft.note, at, visible=True)
        self.audit("support.request.resolved", "op_request", request.id)
        return request

    @mutation("admin", "agent")
    def close(self, request_id: str, draft: RequestAction) -> WorkRequest:
        request = self.request(request_id)
        self.revision(request, draft.revision)
        self.authorize_member(self.queue(request.queue_id))
        if request.status != "resolved":
            raise InvalidOperation("Resolve the request before closing")
        at = self.action_time(request, draft.at)
        request.status = "closed"
        request.closed_at = at
        request.last_activity_at = at
        self.repo.save("op_request", request, draft.revision)
        self.log(request, "closed", draft.note, at)
        self.audit("support.request.closed", "op_request", request.id)
        return request

    @mutation("admin", "agent")
    def reopen(self, request_id: str, draft: RequestAction) -> WorkRequest:
        request = self.request(request_id)
        self.revision(request, draft.revision)
        queue = self.queue(request.queue_id)
        self.authorize_member(queue)
        if not queue.active:
            raise InvalidOperation("Queue is archived")
        if request.status not in {"resolved", "closed"} or request.resolved_at is None:
            raise InvalidOperation("Only resolved or closed work can reopen")
        if not draft.note:
            raise InvalidOperation("Reopening requires a reason")
        at = self.action_time(request, draft.at)
        if at > request.resolved_at + timedelta(days=request.reopen_window_days):
            raise InvalidOperation("Reopening window has elapsed")
        if request.reopen_count >= 10:
            raise InvalidOperation("Reopening limit reached; open a new request")
        calendar = self.calendar(request.calendar_id)
        request.status = "waiting"
        request.assigned_to = None
        request.resolved_at = None
        request.closed_at = None
        request.resolution = ""
        request.reopen_count += 1
        request.escalation_level = 0
        request.resolution_due = add_business_minutes(
            calendar,
            at,
            request.resolution_minutes,
        )
        request.last_activity_at = at
        self.repo.save("op_request", request, draft.revision)
        self.log(request, "reopened", draft.note, at)
        self.audit("support.request.reopened", "op_request", request.id)
        return request

    @mutation("admin", "agent")
    def transfer(self, request_id: str, draft: TransferInput) -> WorkRequest:
        if self.actor.role != "admin" and not self.configuration().permit_agent_transfers:
            raise AccessDenied("Agent transfers are disabled")
        request = self.actionable(request_id, draft.revision)
        target_queue = self.queue(draft.queue_id)
        self.authorize_member(target_queue)
        if not target_queue.active or target_queue.id == request.queue_id:
            raise InvalidOperation("Target queue must be active and different")
        if request.priority not in target_queue.accepted_priorities:
            raise InvalidOperation("Target queue does not accept this priority")
        at = self.action_time(request, draft.at)
        self.resume_clock(request, at)
        request.queue_id = target_queue.id
        request.assigned_to = None
        request.status = "waiting"
        request.last_activity_at = at
        self.repo.save("op_request", request, draft.revision)
        self.log(request, "transferred", draft.note, at)
        self.audit(
            "support.request.transferred",
            "op_request",
            request.id,
            queue_id=target_queue.id,
        )
        return request

    @mutation("admin", "agent")
    def change_priority(self, request_id: str, draft: PriorityInput) -> WorkRequest:
        request = self.actionable(request_id, draft.revision)
        queue = self.queue(request.queue_id)
        if draft.priority not in queue.accepted_priorities:
            raise InvalidOperation("Queue does not accept this priority")
        if draft.priority == request.priority:
            raise InvalidOperation("Priority is unchanged")
        if request.status == "pending":
            raise InvalidOperation("Resume the request before changing priority")
        at = self.action_time(request, draft.at)
        target = self.target(self.policy(request.policy_id), draft.priority)
        calendar = self.calendar(request.calendar_id)
        request.priority = draft.priority
        request.response_minutes = target.response_minutes
        request.resolution_minutes = target.resolution_minutes
        request.response_due = add_business_minutes(
            calendar,
            request.opened_at,
            target.response_minutes + request.paused_minutes,
        )
        request.resolution_due = add_business_minutes(
            calendar,
            request.opened_at,
            target.resolution_minutes + request.paused_minutes,
        )
        request.last_activity_at = at
        self.repo.save("op_request", request, draft.revision)
        self.log(request, "priority_changed", draft.note, at)
        self.audit(
            "support.request.priority_changed",
            "op_request",
            request.id,
            priority=draft.priority,
        )
        return request

    @mutation("admin", "agent")
    def add_note(self, request_id: str, draft: ResponseInput) -> WorkLog:
        request = self.actionable(request_id, draft.revision)
        at = self.action_time(request, draft.at)
        request.last_activity_at = at
        self.repo.save("op_request", request, draft.revision)
        entry = self.log(
            request,
            "note",
            draft.note,
            at,
            draft.minutes,
            draft.visible_to_requester,
        )
        self.audit("support.request.note_added", "op_request", request.id)
        return entry

    def timeline(self, request_id: str) -> dict[str, JsonValue]:
        request = self.request(request_id)
        entries = self.repo.related(
            "op_worklog",
            WorkLog,
            "request_id",
            request.id,
        )
        entries.sort(key=lambda entry: (entry.at, entry.id))
        if self.actor.role == "viewer":
            entries = [entry for entry in entries if entry.visible_to_requester]
        return {
            "request_id": request.id,
            "entries": [json_data(entry) for entry in entries],
            "total_minutes": sum(entry.minutes for entry in entries),
        }

    def service_clock(self, request_id: str, at: datetime | None = None) -> dict[str, JsonValue]:
        request = self.request(request_id)
        observed = moment(at)
        if observed < request.opened_at:
            raise InvalidOperation("Observation cannot precede request creation")
        if observed - request.opened_at > timedelta(days=731):
            raise InvalidOperation("Observation interval exceeds two years")
        calendar = self.calendar(request.calendar_id)
        response_due = request.response_due
        resolution_due = request.resolution_due
        if request.pending_since is not None and request.pause_while_pending:
            paused = business_minutes_between(calendar, request.pending_since, observed)
            resolution_due = add_business_minutes(calendar, resolution_due, paused)
            if request.responded_at is None:
                response_due = add_business_minutes(calendar, response_due, paused)
        response_at = request.responded_at or observed
        resolution_at = request.resolved_at or observed
        return {
            "request_id": request.id,
            "observed_at": observed.isoformat(),
            "response_due": response_due.isoformat(),
            "resolution_due": resolution_due.isoformat(),
            "response_met": (
                request.responded_at is not None
                and request.responded_at <= response_due
            ),
            "resolution_met": (
                request.resolved_at is not None
                and request.resolved_at <= resolution_due
            ),
            "response_overdue_minutes": (
                business_minutes_between(calendar, response_due, response_at)
                if response_at > response_due
                else 0
            ),
            "resolution_overdue_minutes": (
                business_minutes_between(calendar, resolution_due, resolution_at)
                if resolution_at > resolution_due
                else 0
            ),
            "paused_minutes": request.paused_minutes,
            "clock_paused": request.status == "pending" and request.pause_while_pending,
        }

    @mutation("admin")
    def process_escalations(self, draft: EscalationInput) -> dict[str, JsonValue]:
        observed = moment(draft.at)
        if abs((observed - moment()).total_seconds()) > 86400:
            raise InvalidOperation("Escalation observation must be within one day")
        requests = [
            request
            for request in self.repo.scan("op_request", WorkRequest)
            if request.status not in {"resolved", "closed"}
            and not (request.status == "pending" and request.pause_while_pending)
        ]
        requests.sort(key=lambda request: (request.resolution_due, request.id))
        events: list[JsonValue] = []
        for request in requests[:draft.limit]:
            policy = self.policy(request.policy_id)
            calendar = self.calendar(request.calendar_id)
            due = min(
                request.resolution_due,
                request.response_due
                if request.responded_at is None
                else request.resolution_due,
            )
            if due > observed:
                continue
            overdue = business_minutes_between(calendar, due, observed)
            expected = request.revision
            old_level = request.escalation_level
            for index, step in enumerate(policy.escalations, start=1):
                if index <= old_level or overdue < step.after_minutes:
                    continue
                event = self.make(
                    EscalationEvent,
                    request_id=request.id,
                    policy_id=policy.id,
                    level=index,
                    notify_role=step.notify_role,
                    action=step.action,
                    overdue_minutes=overdue,
                    observed_at=observed.isoformat(),
                )
                self.repo.create("op_escalation", event)
                from app.operations.notifications import (
                    EventContext,
                    NotificationDraft,
                    NotificationService,
                )

                queue = self.queue(request.queue_id)
                recipient = (
                    self.actor.id
                    if step.notify_role == "admin"
                    else request.assigned_to or queue.members[0]
                )
                NotificationService(self.session, self.actor).enqueue(
                    NotificationDraft(
                        recipient_id=recipient,
                        event="support_escalated",
                        context=EventContext(
                            subject="Service commitment needs attention",
                            resource_id=request.id,
                            queue_name=queue.name,
                            status=request.status,
                        ),
                        key=event.id,
                    )
                )
                if step.action == "raise_priority":
                    priorities: list[Priority] = ["low", "normal", "high", "urgent"]
                    rank = priorities.index(request.priority)
                    candidate = priorities[min(rank + 1, len(priorities) - 1)]
                    if candidate in self.queue(request.queue_id).accepted_priorities:
                        request.priority = candidate
                elif step.action == "requeue":
                    request.assigned_to = None
                    request.status = "waiting"
                request.escalation_level = index
                events.append(json_data(event))
            if request.escalation_level != old_level:
                self.repo.save("op_request", request, expected)
                self.audit(
                    "support.request.escalated",
                    "op_request",
                    request.id,
                    level=request.escalation_level,
                )
        return {
            "observed_at": observed.isoformat(),
            "examined": min(len(requests), draft.limit),
            "remaining": max(len(requests) - draft.limit, 0),
            "events": events,
        }

    @mutation("admin", "agent")
    def acknowledge_escalation(
        self,
        event_id: str,
        expected: int,
    ) -> EscalationEvent:
        event = self.repo.get("op_escalation", event_id, EscalationEvent)
        self.revision(event, expected)
        request = self.request(event.request_id)
        self.authorize_member(self.queue(request.queue_id))
        if event.acknowledged_at is not None:
            raise InvalidOperation("Escalation is already acknowledged")
        event.acknowledged_at = moment()
        event.acknowledged_by = self.actor.id
        self.repo.save("op_escalation", event, expected)
        self.audit("support.escalation.acknowledged", "op_escalation", event.id)
        return event

    def queue_summary(self, queue_id: str) -> dict[str, JsonValue]:
        queue = self.queue(queue_id)
        requests = [
            request
            for request in self.repo.scan("op_request", WorkRequest)
            if request.queue_id == queue.id
        ]
        statuses: dict[str, JsonValue] = {}
        priorities: dict[str, JsonValue] = {}
        for status in ("waiting", "assigned", "active", "pending", "resolved", "closed"):
            statuses[status] = sum(request.status == status for request in requests)
        for priority in ("low", "normal", "high", "urgent"):
            priorities[priority] = sum(
                request.priority == priority
                and request.status not in {"resolved", "closed"}
                for request in requests
            )
        loads: dict[str, JsonValue] = {
            member: load
            for member, load in self.member_loads(queue).items()
        }
        now = moment()
        waiting = [
            request
            for request in requests
            if request.status == "waiting"
        ]
        oldest = min(
            (request.opened_at for request in waiting),
            default=None,
        )
        return {
            "queue_id": queue.id,
            "active": queue.active,
            "statuses": statuses,
            "open_priorities": priorities,
            "member_loads": loads,
            "total_capacity": len(queue.members) * queue.capacity_per_member,
            "oldest_waiting_at": oldest.isoformat() if oldest else None,
            "oldest_waiting_minutes": (
                max(int((now - oldest).total_seconds() // 60), 0)
                if oldest
                else 0
            ),
        }

    def performance(self, interval: DateRange) -> dict[str, JsonValue]:
        interval.checked(93)
        requests = [
            request
            for request in self.repo.scan("op_request", WorkRequest)
            if interval.start <= request.opened_at.date() <= interval.end
        ]
        responded = [request for request in requests if request.responded_at is not None]
        resolved = [request for request in requests if request.resolved_at is not None]
        response_met = sum(
            request.responded_at is not None
            and request.responded_at <= request.response_due
            for request in responded
        )
        resolution_met = sum(
            request.resolved_at is not None
            and request.resolved_at <= request.resolution_due
            for request in resolved
        )
        return {
            "start": interval.start.isoformat(),
            "end": interval.end.isoformat(),
            "opened": len(requests),
            "responded": len(responded),
            "resolved": len(resolved),
            "response_met": response_met,
            "resolution_met": resolution_met,
            "response_rate": (
                round(response_met / len(responded), 4)
                if responded
                else None
            ),
            "resolution_rate": (
                round(resolution_met / len(resolved), 4)
                if resolved
                else None
            ),
            "reopened": sum(request.reopen_count for request in requests),
        }

    @mutation("admin")
    def close_due_resolutions(self, limit: int = 100) -> dict[str, JsonValue]:
        if not 1 <= limit <= 100:
            raise InvalidOperation("Processing limit must be between one and one hundred")
        now = moment()
        cutoff = now - timedelta(days=self.configuration().auto_close_days)
        due = [
            request
            for request in self.repo.scan("op_request", WorkRequest)
            if request.status == "resolved"
            and request.resolved_at is not None
            and request.resolved_at <= cutoff
        ]
        due.sort(key=lambda request: (request.resolved_at or now, request.id))
        closed: list[JsonValue] = []
        for request in due[:limit]:
            result = self.close(
                request.id,
                RequestAction(
                    revision=request.revision,
                    note="Resolution confirmation interval elapsed",
                    at=now,
                ),
            )
            closed.append(result.id)
        return {
            "closed_ids": closed,
            "remaining": max(len(due) - limit, 0),
        }
