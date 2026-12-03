from __future__ import annotations

from datetime import datetime, timedelta
from typing import Annotated, Literal

from pydantic import Field, TypeAdapter, field_validator, model_validator

from app.core.domain import InvalidOperation, JsonValue
from app.operations.foundation import (
    AuditEvent,
    Entity,
    Identifier,
    Kind,
    Model,
    Note,
    Pagination,
    RevisionInput,
    Service,
    Title,
    aware,
    digest_data,
    json_data,
    moment,
    mutation,
    require_role,
)

RetainedKind = Literal[
    "op_export",
    "op_report_run",
    "op_attempt",
    "op_delivery",
    "op_worklog",
    "op_audit",
]
ConfigSection = Literal[
    "billing",
    "support",
    "inventory",
    "reporting",
    "notifications",
]


class BillingConfiguration(Model):
    section: Literal["billing"] = "billing"
    credit_approval_limit: int = Field(default=10000, ge=0, le=1000000)
    grace_days: int = Field(default=7, ge=0, le=60)
    renewal_reminder_days: list[int] = Field(
        default_factory=lambda: [7, 1],
        max_length=5,
    )
    statement_footer: str = Field(default="", max_length=300)
    allow_manual_payments: bool = True

    @field_validator("renewal_reminder_days")
    @classmethod
    def bounded_reminders(cls, values: list[int]) -> list[int]:
        if any(not 0 <= value <= 60 for value in values):
            raise ValueError("Reminder lead times must be between zero and sixty days")
        if len(set(values)) != len(values):
            raise ValueError("Reminder lead times must be distinct")
        return sorted(values, reverse=True)


class SupportConfiguration(Model):
    section: Literal["support"] = "support"
    maximum_open_per_requester: int = Field(default=20, ge=1, le=200)
    permit_agent_transfers: bool = True
    auto_close_days: int = Field(default=7, ge=1, le=60)


class InventoryConfiguration(Model):
    section: Literal["inventory"] = "inventory"
    approval_threshold: int = Field(default=1000, ge=0, le=1000000)
    maximum_reservation_days: int = Field(default=30, ge=1, le=30)
    require_count_second_reviewer: bool = False
    reorder_review_days: int = Field(default=7, ge=1, le=90)


class ReportingConfiguration(Model):
    section: Literal["reporting"] = "reporting"
    export_retention_days: int = Field(default=7, ge=1, le=30)
    maximum_groups: int = Field(default=200, ge=1, le=500)
    scheduled_reports_enabled: bool = True
    maximum_schedules: int = Field(default=50, ge=1, le=200)
    include_empty_periods: bool = False


class NotificationConfiguration(Model):
    section: Literal["notifications"] = "notifications"
    delivery_enabled: bool = True
    maximum_attempts: int = Field(default=5, ge=1, le=8)
    lease_seconds: int = Field(default=120, ge=30, le=600)
    retry_base_seconds: int = Field(default=60, ge=10, le=3600)
    daily_recipient_limit: int = Field(default=100, ge=1, le=1000)
    digest_hour: int = Field(default=9, ge=0, le=23)


ConfigurationValue = Annotated[
    BillingConfiguration
    | SupportConfiguration
    | InventoryConfiguration
    | ReportingConfiguration
    | NotificationConfiguration,
    Field(discriminator="section"),
]
CONFIGURATION_VALUE = TypeAdapter(ConfigurationValue)


class ConfigurationDraft(Model):
    name: Title
    value: ConfigurationValue
    reason: Note = Field(min_length=1)


class Configuration(Entity):
    name: Title
    section: ConfigSection
    value: ConfigurationValue
    active_revision_id: Identifier | None = None
    version: int = Field(default=0, ge=0)


class ConfigurationProposal(Model):
    value: ConfigurationValue
    reason: Note = Field(min_length=1)
    configuration_revision: int = Field(ge=1)
    effective_at: datetime | None = None

    @field_validator("effective_at")
    @classmethod
    def aware_effective(cls, value: datetime | None) -> datetime | None:
        return aware(value) if value is not None else None


class ConfigurationRevision(Entity):
    configuration_id: Identifier
    section: ConfigSection
    value: ConfigurationValue
    reason: Note
    based_on_version: int
    proposed_by: Identifier
    proposed_at: datetime
    effective_at: datetime
    approved_by: Identifier | None = None
    approved_at: datetime | None = None
    activated_at: datetime | None = None
    status: Literal[
        "proposed",
        "approved",
        "active",
        "superseded",
        "rejected",
    ] = "proposed"
    digest: str
    rejection_reason: Note = ""


class RetentionDraft(Model):
    name: Title
    resource_kind: RetainedKind
    retain_days: int = Field(ge=1, le=3650)
    batch_size: int = Field(default=50, ge=1, le=100)
    enabled: bool = True

    @model_validator(mode="after")
    def minimum_lifetimes(self) -> RetentionDraft:
        minimum = {
            "op_export": 1,
            "op_report_run": 30,
            "op_attempt": 7,
            "op_delivery": 30,
            "op_worklog": 90,
            "op_audit": 365,
        }
        if self.retain_days < minimum[self.resource_kind]:
            raise ValueError("Retention interval is below this resource's minimum")
        return self


class RetentionPolicy(Entity):
    name: Title
    resource_kind: RetainedKind
    retain_days: int
    batch_size: int
    enabled: bool


class RetentionRevision(RetentionDraft):
    revision: int = Field(ge=1)


class HoldDraft(Model):
    name: Title
    reason: Note = Field(min_length=1)
    resource_kind: RetainedKind | None = None
    resource_id: Identifier | None = None
    ends_at: datetime | None = None

    @field_validator("ends_at")
    @classmethod
    def aware_end(cls, value: datetime | None) -> datetime | None:
        return aware(value) if value is not None else None

    @model_validator(mode="after")
    def resource_needs_kind(self) -> HoldDraft:
        if self.resource_id is not None and self.resource_kind is None:
            raise ValueError("A resource hold requires a resource kind")
        return self


class LegalHold(Entity):
    name: Title
    reason: Note
    resource_kind: RetainedKind | None
    resource_id: Identifier | None
    ends_at: datetime | None
    active: bool = True
    placed_by: Identifier
    released_by: Identifier | None = None
    released_at: datetime | None = None
    release_reason: Note = ""


class PurgeInput(RevisionInput):
    preview_digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    observed_at: datetime

    @field_validator("observed_at")
    @classmethod
    def aware_observation(cls, value: datetime) -> datetime:
        return aware(value)


class RetentionCandidate(Model):
    id: Identifier
    resource_kind: RetainedKind
    revision: int
    created_at: datetime
    payload_digest: str


class RetentionPreview(Model):
    policy_id: Identifier
    policy_revision: int
    observed_at: datetime
    cutoff: datetime
    candidates: list[RetentionCandidate]
    held: int
    protected: int
    remaining: int
    digest: str


class GovernanceService(Service):
    def configuration(self, configuration_id: str) -> Configuration:
        return self.repo.get("op_config", configuration_id, Configuration)

    def configuration_revision(self, revision_id: str) -> ConfigurationRevision:
        return self.repo.get(
            "op_config_revision",
            revision_id,
            ConfigurationRevision,
        )

    def retention_policy(self, policy_id: str) -> RetentionPolicy:
        return self.repo.get("op_retention", policy_id, RetentionPolicy)

    def legal_hold(self, hold_id: str) -> LegalHold:
        require_role(self.actor, "admin")
        return self.repo.get("op_hold", hold_id, LegalHold)

    def audit_events(self, pagination: Pagination) -> dict[str, JsonValue]:
        require_role(self.actor, "admin")
        return self.repo.page("op_audit", AuditEvent, pagination)

    def resource_audit(
        self,
        kind: Kind,
        resource_id: str,
        pagination: Pagination,
    ) -> dict[str, JsonValue]:
        require_role(self.actor, "admin")
        events = [
            event
            for event in self.repo.scan("op_audit", AuditEvent)
            if event.resource_kind == kind and event.resource_id == resource_id
        ]
        events.sort(key=lambda event: (event.created_at, event.id), reverse=True)
        return {
            "items": [
                json_data(event)
                for event in events[
                    pagination.offset:pagination.offset + pagination.limit
                ]
            ],
            "total": len(events),
            "offset": pagination.offset,
            "limit": pagination.limit,
        }

    @mutation("admin")
    def create_configuration(self, draft: ConfigurationDraft) -> Configuration:
        configurations = self.repo.scan("op_config", Configuration)
        if any(config.section == draft.value.section for config in configurations):
            raise InvalidOperation("Configuration section already exists")
        config = Configuration.model_validate(
            {
                **self.identity(),
                "name": draft.name,
                "section": draft.value.section,
                "value": draft.value.model_dump(),
            }
        )
        self.repo.create("op_config", config)
        revision = self.propose_configuration(
            config.id,
            ConfigurationProposal(
                value=draft.value,
                reason=draft.reason,
                configuration_revision=config.revision,
            ),
        )
        self.audit(
            "governance.configuration.created",
            "op_config",
            config.id,
            proposal_id=revision.id,
        )
        return config

    @mutation("admin")
    def propose_configuration(
        self,
        configuration_id: str,
        draft: ConfigurationProposal,
    ) -> ConfigurationRevision:
        config = self.configuration(configuration_id)
        self.revision(config, draft.configuration_revision)
        if draft.value.section != config.section:
            raise InvalidOperation("Configuration section cannot change")
        at = moment()
        effective = draft.effective_at or at
        if not at - timedelta(minutes=5) <= effective <= at + timedelta(days=90):
            raise InvalidOperation("Effective date must be within the next ninety days")
        pending = self.repo.related(
            "op_config_revision",
            ConfigurationRevision,
            "configuration_id",
            config.id,
        )
        if sum(item.status in {"proposed", "approved"} for item in pending) >= 10:
            raise InvalidOperation("Resolve pending proposals before adding another")
        value = json_data(draft.value)
        revision = ConfigurationRevision.model_validate(
            {
                **self.identity(),
                "configuration_id": config.id,
                "section": config.section,
                "value": value,
                "reason": draft.reason,
                "based_on_version": config.version,
                "proposed_by": self.actor.id,
                "proposed_at": at,
                "effective_at": effective,
                "digest": digest_data(value),
            }
        )
        self.repo.create("op_config_revision", revision)
        self.audit(
            "governance.configuration.proposed",
            "op_config_revision",
            revision.id,
            digest=revision.digest,
        )
        return revision

    @mutation("admin")
    def approve_configuration(
        self,
        revision_id: str,
        expected: int,
    ) -> ConfigurationRevision:
        revision = self.configuration_revision(revision_id)
        self.revision(revision, expected)
        if revision.status != "proposed":
            raise InvalidOperation("Only proposed revisions can be approved")
        config = self.configuration(revision.configuration_id)
        if config.version != revision.based_on_version:
            raise InvalidOperation("Active configuration changed; submit a fresh proposal")
        if digest_data(json_data(revision.value)) != revision.digest:
            raise InvalidOperation("Configuration content does not match its digest")
        revision.status = "approved"
        revision.approved_by = self.actor.id
        revision.approved_at = moment()
        self.repo.save("op_config_revision", revision, expected)
        self.audit(
            "governance.configuration.approved",
            "op_config_revision",
            revision.id,
        )
        return revision

    @mutation("admin")
    def activate_configuration(
        self,
        revision_id: str,
        expected: int,
    ) -> Configuration:
        revision = self.configuration_revision(revision_id)
        self.revision(revision, expected)
        if revision.status != "approved":
            raise InvalidOperation("Revision must be approved before activation")
        if revision.effective_at > moment():
            raise InvalidOperation("Revision effective date has not arrived")
        config = self.configuration(revision.configuration_id)
        if config.version != revision.based_on_version:
            raise InvalidOperation("Active configuration changed; submit a fresh proposal")
        if digest_data(json_data(revision.value)) != revision.digest:
            raise InvalidOperation("Configuration content does not match its digest")
        config_expected = config.revision
        if config.active_revision_id is not None:
            previous = self.configuration_revision(config.active_revision_id)
            previous_expected = previous.revision
            previous.status = "superseded"
            self.repo.save("op_config_revision", previous, previous_expected)
        config.value = revision.value
        config.version += 1
        config.active_revision_id = revision.id
        revision.status = "active"
        revision.activated_at = moment()
        self.repo.save("op_config", config, config_expected)
        self.repo.save("op_config_revision", revision, expected)
        self.audit(
            "governance.configuration.activated",
            "op_config",
            config.id,
            version=config.version,
            digest=revision.digest,
        )
        return config

    @mutation("admin")
    def reject_configuration(
        self,
        revision_id: str,
        expected: int,
        reason: str,
    ) -> ConfigurationRevision:
        revision = self.configuration_revision(revision_id)
        self.revision(revision, expected)
        if revision.status not in {"proposed", "approved"}:
            raise InvalidOperation("Only pending revisions can be rejected")
        if not reason.strip() or len(reason) > 2000:
            raise InvalidOperation("A bounded rejection reason is required")
        revision.status = "rejected"
        revision.rejection_reason = reason
        self.repo.save("op_config_revision", revision, expected)
        self.audit(
            "governance.configuration.rejected",
            "op_config_revision",
            revision.id,
            reason=reason,
        )
        return revision

    @mutation("admin")
    def propose_rollback(
        self,
        configuration_id: str,
        historical_revision_id: str,
        expected: int,
        reason: str,
    ) -> ConfigurationRevision:
        config = self.configuration(configuration_id)
        self.revision(config, expected)
        historical = self.configuration_revision(historical_revision_id)
        if historical.configuration_id != config.id:
            raise InvalidOperation("Historical revision belongs to another configuration")
        if historical.status != "superseded":
            raise InvalidOperation("Rollback requires a previously active revision")
        return self.propose_configuration(
            config.id,
            ConfigurationProposal(
                value=historical.value,
                reason=reason,
                configuration_revision=expected,
            ),
        )

    def configuration_history(self, configuration_id: str) -> dict[str, JsonValue]:
        require_role(self.actor, "admin")
        config = self.configuration(configuration_id)
        revisions = self.repo.related(
            "op_config_revision",
            ConfigurationRevision,
            "configuration_id",
            config.id,
        )
        revisions.sort(key=lambda value: (value.proposed_at, value.id), reverse=True)
        return {
            "configuration": json_data(config),
            "revisions": [json_data(value) for value in revisions],
        }

    def compare_revisions(self, first_id: str, second_id: str) -> dict[str, JsonValue]:
        require_role(self.actor, "admin")
        first = self.configuration_revision(first_id)
        second = self.configuration_revision(second_id)
        if first.configuration_id != second.configuration_id:
            raise InvalidOperation("Revisions belong to different configurations")
        left = json_data(first.value)
        right = json_data(second.value)
        changes: list[JsonValue] = []
        for key in sorted(left.keys() | right.keys()):
            if left.get(key) != right.get(key):
                changes.append(
                    {
                        "field": key,
                        "before": left.get(key),
                        "after": right.get(key),
                    }
                )
        return {
            "first_id": first.id,
            "second_id": second.id,
            "changes": changes,
        }

    @mutation("admin")
    def create_retention(self, draft: RetentionDraft) -> RetentionPolicy:
        policies = self.repo.scan("op_retention", RetentionPolicy)
        if any(policy.resource_kind == draft.resource_kind for policy in policies):
            raise InvalidOperation("A policy already exists for this resource kind")
        policy = RetentionPolicy.model_validate(
            {**self.identity(), **json_data(draft)}
        )
        self.repo.create("op_retention", policy)
        self.audit("governance.retention.created", "op_retention", policy.id)
        return policy

    @mutation("admin")
    def revise_retention(
        self,
        policy_id: str,
        draft: RetentionRevision,
    ) -> RetentionPolicy:
        policy = self.retention_policy(policy_id)
        self.revision(policy, draft.revision)
        if draft.resource_kind != policy.resource_kind:
            raise InvalidOperation("Policy resource kind cannot change")
        revised = RetentionPolicy.model_validate(
            {
                **policy.model_dump(),
                **draft.model_dump(exclude={"revision"}),
            }
        )
        self.repo.save("op_retention", revised, draft.revision)
        self.audit(
            "governance.retention.revised",
            "op_retention",
            revised.id,
            retain_days=revised.retain_days,
        )
        return revised

    @mutation("admin")
    def place_hold(self, draft: HoldDraft) -> LegalHold:
        now = moment()
        if draft.ends_at is not None:
            if not now < draft.ends_at <= now + timedelta(days=1827):
                raise InvalidOperation("Hold expiration must be within five years")
        if draft.resource_kind is not None and draft.resource_id is not None:
            self.store.get(
                self.actor.tenant_id,
                draft.resource_kind,
                draft.resource_id,
            )
        hold = LegalHold.model_validate(
            {
                **self.identity(),
                **draft.model_dump(),
                "placed_by": self.actor.id,
            }
        )
        self.repo.create("op_hold", hold)
        self.audit(
            "governance.hold.placed",
            "op_hold",
            hold.id,
            resource_kind=hold.resource_kind,
            held_resource_id=hold.resource_id,
        )
        return hold

    @mutation("admin")
    def release_hold(self, hold_id: str, expected: int, reason: str) -> LegalHold:
        hold = self.legal_hold(hold_id)
        self.revision(hold, expected)
        if not hold.active:
            raise InvalidOperation("Hold has already been released")
        if not reason.strip() or len(reason) > 2000:
            raise InvalidOperation("A bounded release reason is required")
        hold.active = False
        hold.released_by = self.actor.id
        hold.released_at = moment()
        hold.release_reason = reason
        self.repo.save("op_hold", hold, expected)
        self.audit(
            "governance.hold.released",
            "op_hold",
            hold.id,
            reason=reason,
        )
        return hold

    def retained_entities(self, kind: RetainedKind) -> list[Entity]:
        from app.operations.notifications import Delivery, DeliveryAttempt
        from app.operations.reports import ExportHistory, ReportRun
        from app.operations.support import WorkLog

        if kind == "op_export":
            return list(self.repo.scan(kind, ExportHistory))
        if kind == "op_report_run":
            return list(self.repo.scan(kind, ReportRun))
        if kind == "op_attempt":
            return list(self.repo.scan(kind, DeliveryAttempt))
        if kind == "op_delivery":
            return list(self.repo.scan(kind, Delivery))
        if kind == "op_worklog":
            return list(self.repo.scan(kind, WorkLog))
        if kind == "op_audit":
            return list(self.repo.scan(kind, AuditEvent))
        raise InvalidOperation("Retention resource kind is not supported")

    def protected_resource(
        self,
        kind: RetainedKind,
        resource: Entity,
        observed: datetime,
    ) -> bool:
        from app.operations.notifications import Delivery, DeliveryAttempt
        from app.operations.reports import ExportHistory, ReportRun
        from app.operations.support import WorkLog, WorkRequest

        if isinstance(resource, ExportHistory):
            return resource.expires_at > observed
        if isinstance(resource, ReportRun):
            if resource.status == "running":
                return True
            exports = self.repo.related(
                "op_export",
                ExportHistory,
                "run_id",
                resource.id,
            )
            return bool(exports)
        if isinstance(resource, DeliveryAttempt):
            delivery = self.repo.maybe("op_delivery", resource.delivery_id, Delivery)
            return delivery is not None and delivery.status not in {
                "delivered",
                "cancelled",
                "dead",
                "suppressed",
            }
        if isinstance(resource, Delivery):
            if resource.status not in {"delivered", "cancelled", "dead", "suppressed"}:
                return True
            attempts = self.repo.related(
                "op_attempt",
                DeliveryAttempt,
                "delivery_id",
                resource.id,
            )
            return bool(attempts)
        if isinstance(resource, WorkLog):
            request = self.repo.maybe("op_request", resource.request_id, WorkRequest)
            return request is not None and request.status != "closed"
        return kind != "op_audit"

    def retention_preview(
        self,
        policy_id: str,
        observed_at: datetime | None = None,
    ) -> RetentionPreview:
        require_role(self.actor, "admin")
        policy = self.retention_policy(policy_id)
        if not policy.enabled:
            raise InvalidOperation("Retention policy is disabled")
        observed = moment(observed_at)
        if observed > moment() or observed < moment() - timedelta(minutes=15):
            raise InvalidOperation("Retention observation must be within the last fifteen minutes")
        cutoff = observed - timedelta(days=policy.retain_days)
        holds = [
            hold
            for hold in self.repo.scan("op_hold", LegalHold)
            if hold.active and (hold.ends_at is None or hold.ends_at > observed)
        ]
        entities = self.retained_entities(policy.resource_kind)
        eligible = [
            entity
            for entity in entities
            if entity.created_at < cutoff and entity.updated_at < cutoff
        ]
        eligible.sort(key=lambda value: (value.created_at, value.id))
        candidates: list[RetentionCandidate] = []
        held = 0
        protected = 0
        excess = 0
        for entity in eligible:
            targets: set[tuple[str, str]] = {(policy.resource_kind, entity.id)}
            if isinstance(entity, AuditEvent):
                targets.add((entity.resource_kind, entity.resource_id))
            if policy.resource_kind in {"op_export", "op_attempt"}:
                data = json_data(entity)
                parent = data.get(
                    "run_id"
                    if policy.resource_kind == "op_export"
                    else "delivery_id"
                )
                if isinstance(parent, str):
                    targets.add(
                        (
                            "op_report_run"
                            if policy.resource_kind == "op_export"
                            else "op_delivery",
                            parent,
                        )
                    )
            if any(
                hold.resource_kind is None
                or any(
                    hold.resource_kind == target_kind
                    and (hold.resource_id is None or hold.resource_id == target_id)
                    for target_kind, target_id in targets
                )
                for hold in holds
            ):
                held += 1
                continue
            if self.protected_resource(policy.resource_kind, entity, observed):
                protected += 1
                continue
            if len(candidates) >= policy.batch_size:
                excess += 1
                continue
            candidates.append(
                RetentionCandidate(
                    id=entity.id,
                    resource_kind=policy.resource_kind,
                    revision=entity.revision,
                    created_at=entity.created_at,
                    payload_digest=digest_data(json_data(entity)),
                )
            )
        preview = RetentionPreview(
            policy_id=policy.id,
            policy_revision=policy.revision,
            observed_at=observed,
            cutoff=cutoff,
            candidates=candidates,
            held=held,
            protected=protected,
            remaining=excess,
            digest="",
        )
        unsigned = json_data(preview)
        unsigned.pop("digest")
        preview.digest = digest_data(unsigned)
        return preview

    @mutation("admin")
    def purge(self, policy_id: str, draft: PurgeInput) -> dict[str, JsonValue]:
        policy = self.retention_policy(policy_id)
        self.revision(policy, draft.revision)
        preview = self.retention_preview(policy_id, draft.observed_at)
        if preview.digest != draft.preview_digest:
            raise InvalidOperation("Retention preview changed; review a fresh preview")
        entities = {
            entity.id: entity
            for entity in self.retained_entities(policy.resource_kind)
        }
        removed: list[JsonValue] = []
        for candidate in preview.candidates:
            resource = entities.get(candidate.id)
            if resource is None:
                raise InvalidOperation("Retention resource changed")
            if digest_data(json_data(resource)) != candidate.payload_digest:
                raise InvalidOperation("Retention resource changed")
            self.repo.remove(
                policy.resource_kind,
                resource,
                candidate.revision,
            )
            removed.append(resource.id)
        self.audit(
            "governance.retention.executed",
            "op_retention",
            policy.id,
            removed=len(removed),
            preview_digest=preview.digest,
            resource_kind=policy.resource_kind,
        )
        return {
            "policy_id": policy.id,
            "removed_ids": removed,
            "removed_count": len(removed),
            "held": preview.held,
            "protected": preview.protected,
            "remaining": preview.remaining,
        }

    def audit_summary(
        self,
        start: datetime,
        end: datetime,
    ) -> dict[str, JsonValue]:
        require_role(self.actor, "admin")
        start = aware(start)
        end = aware(end)
        if end < start or end - start > timedelta(days=93):
            raise InvalidOperation("Audit interval must be ordered and no longer than ninety-three days")
        events = [
            event
            for event in self.repo.scan("op_audit", AuditEvent)
            if start <= event.created_at <= end
        ]
        actions: dict[str, int] = {}
        actors: dict[str, int] = {}
        resources: dict[str, int] = {}
        for event in events:
            actions[event.action] = actions.get(event.action, 0) + 1
            actors[event.actor_id] = actors.get(event.actor_id, 0) + 1
            resources[event.resource_kind] = resources.get(event.resource_kind, 0) + 1
        return {
            "start": start.isoformat(),
            "end": end.isoformat(),
            "total": len(events),
            "actions": {key: value for key, value in sorted(actions.items())},
            "actors": {key: value for key, value in sorted(actors.items())},
            "resources": {key: value for key, value in sorted(resources.items())},
        }


def active_configuration(
    service: Service,
    section: ConfigSection,
) -> ConfigurationValue:
    configurations = service.repo.scan("op_config", Configuration)
    for config in configurations:
        if config.section == section and config.active_revision_id is not None:
            return CONFIGURATION_VALUE.validate_python(json_data(config.value))
    defaults: dict[ConfigSection, ConfigurationValue] = {
        "billing": BillingConfiguration(),
        "support": SupportConfiguration(),
        "inventory": InventoryConfiguration(),
        "reporting": ReportingConfiguration(),
        "notifications": NotificationConfiguration(),
    }
    return defaults[section]
