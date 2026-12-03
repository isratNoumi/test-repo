from __future__ import annotations

from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from pydantic import Field, model_validator

from app.core.domain import InvalidOperation, JsonValue
from app.operations.foundation import (
    Currency,
    DateRange,
    Entity,
    Identifier,
    Model,
    Note,
    Pagination,
    RevisionInput,
    Service,
    Title,
    json_data,
    moment,
    money,
    mutation,
    positive_money,
)
from app.operations.governance import BillingConfiguration, active_configuration

Cycle = Literal["monthly", "annual"]
SubscriptionStatus = Literal["active", "paused", "ended"]
InvoiceStatus = Literal["draft", "issued", "paid", "void"]
LedgerAccount = Literal[
    "receivable",
    "revenue",
    "cash",
    "credit_liability",
    "adjustment",
]


class PlanDraft(Model):
    name: Title
    currency: Currency = "USD"
    cycle: Cycle = "monthly"
    seat_price: Decimal = Field(ge=0, le=1000000, max_digits=12, decimal_places=2)
    base_price: Decimal = Field(default=Decimal("0"), ge=0, le=1000000)
    minimum_seats: int = Field(default=1, ge=1, le=100000)
    maximum_seats: int = Field(default=1000, ge=1, le=100000)
    included_seats: int = Field(default=0, ge=0, le=100000)
    trial_days: int = Field(default=0, ge=0, le=60)
    payment_days: int = Field(default=14, ge=0, le=90)
    description: Note = ""

    @model_validator(mode="after")
    def valid_seats(self) -> PlanDraft:
        if self.maximum_seats < self.minimum_seats:
            raise ValueError("Seat maximum must cover the minimum")
        if self.included_seats > self.maximum_seats:
            raise ValueError("Included seats exceed the plan maximum")
        money(self.base_price, self.currency)
        money(self.seat_price, self.currency)
        return self


class Plan(Entity):
    name: Title
    currency: Currency
    cycle: Cycle
    seat_price: Decimal
    base_price: Decimal
    minimum_seats: int
    maximum_seats: int
    included_seats: int
    trial_days: int
    payment_days: int
    description: Note
    active: bool = True
    version: int = Field(default=1, ge=1)


class PlanRevision(PlanDraft):
    revision: int = Field(ge=1)


class SubscriptionDraft(Model):
    plan_id: Identifier
    account_name: Title
    seats: int = Field(ge=1, le=100000)
    starts_on: date
    reference: str = Field(default="", max_length=80)
    renewal_enabled: bool = True
    key: Identifier


class Subscription(Entity):
    plan_id: Identifier
    plan_version: int
    account_name: Title
    currency: Currency
    cycle: Cycle
    seat_price: Decimal
    base_price: Decimal
    included_seats: int
    minimum_seats: int
    maximum_seats: int
    seats: int
    payment_days: int
    starts_on: date
    period_start: date
    period_end: date
    last_priced_on: date
    anchor_day: int
    status: SubscriptionStatus = "active"
    renewal_enabled: bool = True
    cancel_on: date | None = None
    pending_seats: int | None = None
    reference: str = ""
    ended_on: date | None = None
    pause_started: date | None = None


class SeatChange(RevisionInput):
    seats: int = Field(ge=1, le=100000)
    effective_on: date
    timing: Literal["immediate", "renewal"] = "immediate"
    key: Identifier


class PlanChange(RevisionInput):
    plan_id: Identifier
    effective_on: date
    key: Identifier


class RenewalInput(RevisionInput):
    renew_on: date
    key: Identifier


class CancellationInput(RevisionInput):
    ends_on: date
    reason: Note = Field(min_length=1)
    immediate: bool = False
    key: Identifier


class InvoiceLine(Model):
    description: Title
    quantity: int = Field(ge=1, le=100000)
    unit_price: Decimal
    amount: Decimal
    period_start: date
    period_end: date
    source: Literal["subscription", "proration", "adjustment"]


class Invoice(Entity):
    subscription_id: Identifier
    currency: Currency
    status: InvoiceStatus = "draft"
    lines: list[InvoiceLine] = Field(min_length=1, max_length=100)
    subtotal: Decimal
    credits_applied: Decimal = Decimal("0")
    paid_amount: Decimal = Decimal("0")
    total: Decimal
    due_on: date
    issued_on: date | None = None
    paid_on: date | None = None
    void_reason: Note = ""
    key: Identifier


class CreditDraft(Model):
    subscription_id: Identifier
    amount: Decimal = Field(gt=0, le=1000000000)
    reason: Note = Field(min_length=1)
    expires_on: date | None = None
    key: Identifier


class Credit(Entity):
    subscription_id: Identifier
    currency: Currency
    amount: Decimal
    remaining: Decimal
    reason: Note
    expires_on: date | None = None
    status: Literal["available", "spent", "expired", "revoked"] = "available"
    source: Literal["manual", "proration", "cancellation", "refund"]
    key: Identifier


class CreditApplication(RevisionInput):
    credit_id: Identifier
    amount: Decimal = Field(gt=0, le=1000000000)
    on: date
    key: Identifier


class PaymentDraft(RevisionInput):
    amount: Decimal = Field(gt=0, le=1000000000)
    received_on: date
    reference: str = Field(min_length=1, max_length=120)
    method: Literal["bank", "card_reference", "cash", "other"] = "bank"
    key: Identifier


class Payment(Entity):
    subscription_id: Identifier
    invoice_id: Identifier
    currency: Currency
    amount: Decimal
    refunded: Decimal = Decimal("0")
    received_on: date
    reference: str
    method: str
    status: Literal["recorded", "partial_refund", "refunded"] = "recorded"


class RefundInput(RevisionInput):
    amount: Decimal = Field(gt=0, le=1000000000)
    reason: Note = Field(min_length=1)
    on: date
    key: Identifier


class LedgerLine(Model):
    account: LedgerAccount
    debit: Decimal = Field(default=Decimal("0"), ge=0)
    credit: Decimal = Field(default=Decimal("0"), ge=0)

    @model_validator(mode="after")
    def one_direction(self) -> LedgerLine:
        if (self.debit > 0) == (self.credit > 0):
            raise ValueError("Ledger line must have exactly one direction")
        return self


class LedgerEntry(Entity):
    subscription_id: Identifier
    invoice_id: Identifier | None = None
    currency: Currency
    posted_on: date
    description: Title
    source_type: str
    source_id: Identifier
    lines: list[LedgerLine] = Field(min_length=2, max_length=10)

    @model_validator(mode="after")
    def balanced(self) -> LedgerEntry:
        debit = sum((line.debit for line in self.lines), Decimal("0"))
        credit = sum((line.credit for line in self.lines), Decimal("0"))
        if debit != credit:
            raise ValueError("Ledger entry must balance")
        return self


class ReconciliationInput(DateRange):
    currency: Currency = "USD"


def next_period(start: date, cycle: Cycle, anchor_day: int) -> date:
    months = 12 if cycle == "annual" else 1
    month_index = start.year * 12 + start.month - 1 + months
    year, month_zero = divmod(month_index, 12)
    if not 2000 <= year <= 2200:
        raise InvalidOperation("Billing period exceeds supported dates")
    month = month_zero + 1
    day = min(anchor_day, monthrange(year, month)[1])
    return date(year, month, day)


def recurring_total(subscription: Subscription) -> Decimal:
    billable = max(subscription.seats - subscription.included_seats, 0)
    return money(
        subscription.base_price + subscription.seat_price * billable,
        subscription.currency,
    )


def fraction_amount(
    total: Decimal,
    start: date,
    end: date,
    effective: date,
    currency: Currency,
) -> Decimal:
    if not start <= effective <= end or end <= start:
        raise InvalidOperation("Proration date is outside the billing period")
    return money(
        total * Decimal((end - effective).days) / Decimal((end - start).days),
        currency,
    )


class BillingService(Service):
    def configuration(self) -> BillingConfiguration:
        value = active_configuration(self, "billing")
        if not isinstance(value, BillingConfiguration):
            raise InvalidOperation("Billing configuration has an unexpected section")
        return value

    def plans(self, pagination: Pagination) -> dict[str, JsonValue]:
        return self.repo.page("op_plan", Plan, pagination)

    def plan(self, plan_id: str) -> Plan:
        return self.repo.get("op_plan", plan_id, Plan)

    def subscription(self, subscription_id: str) -> Subscription:
        return self.repo.get("op_subscription", subscription_id, Subscription)

    def subscriptions(self, pagination: Pagination) -> dict[str, JsonValue]:
        return self.repo.page("op_subscription", Subscription, pagination)

    def invoice(self, invoice_id: str) -> Invoice:
        return self.repo.get("op_invoice", invoice_id, Invoice)

    def invoices(self, pagination: Pagination) -> dict[str, JsonValue]:
        return self.repo.page("op_invoice", Invoice, pagination)

    def credit(self, credit_id: str) -> Credit:
        return self.repo.get("op_credit", credit_id, Credit)

    @mutation("admin")
    def create_plan(self, draft: PlanDraft) -> Plan:
        plan = Plan.model_validate({**self.identity(), **json_data(draft)})
        plan.seat_price = money(plan.seat_price, plan.currency)
        plan.base_price = money(plan.base_price, plan.currency)
        self.repo.create("op_plan", plan)
        self.audit("billing.plan.created", "op_plan", plan.id)
        return plan

    @mutation("admin")
    def revise_plan(self, plan_id: str, draft: PlanRevision) -> Plan:
        plan = self.plan(plan_id)
        self.revision(plan, draft.revision)
        if not plan.active:
            raise InvalidOperation("Archived plans cannot be revised")
        fields = draft.model_dump(exclude={"revision"})
        updated = Plan.model_validate(
            {
                **plan.model_dump(),
                **fields,
                "version": plan.version + 1,
            }
        )
        updated.seat_price = money(updated.seat_price, updated.currency)
        updated.base_price = money(updated.base_price, updated.currency)
        self.repo.save("op_plan", updated, draft.revision)
        self.audit(
            "billing.plan.revised",
            "op_plan",
            plan.id,
            version=updated.version,
        )
        return updated

    @mutation("admin")
    def archive_plan(self, plan_id: str, expected: int) -> Plan:
        plan = self.plan(plan_id)
        self.revision(plan, expected)
        if not plan.active:
            raise InvalidOperation("Plan is already archived")
        plan.active = False
        self.repo.save("op_plan", plan, expected)
        self.audit("billing.plan.archived", "op_plan", plan.id)
        return plan

    def validate_start(self, value: date) -> None:
        if not 2000 <= value.year <= 2198:
            raise InvalidOperation("Date is outside supported billing years")
        if abs((value - moment().date()).days) > 366:
            raise InvalidOperation("Billing date must be within one year of today")

    def accounting_date(self, value: date) -> None:
        self.validate_start(value)
        if value > moment().date():
            raise InvalidOperation("Recorded financial activity cannot be future dated")

    def active_subscription(self, subscription_id: str) -> Subscription:
        subscription = self.subscription(subscription_id)
        if subscription.status != "active":
            raise InvalidOperation("Subscription must be active")
        return subscription

    def validate_seats(self, plan: Plan | Subscription, seats: int) -> None:
        if not plan.minimum_seats <= seats <= plan.maximum_seats:
            raise InvalidOperation("Seat count is outside plan bounds")

    @mutation("admin")
    def subscribe(self, draft: SubscriptionDraft) -> Subscription:
        payload = json_data(draft)
        previous = self.previous("subscribe", draft.key, payload)
        if previous is not None:
            return self.subscription(previous.resource_id)
        plan = self.plan(draft.plan_id)
        if not plan.active:
            raise InvalidOperation("Plan is archived")
        self.validate_start(draft.starts_on)
        self.validate_seats(plan, draft.seats)
        period_start = draft.starts_on + timedelta(days=plan.trial_days)
        subscription = self.make(
            Subscription,
            plan_id=plan.id,
            plan_version=plan.version,
            account_name=draft.account_name,
            currency=plan.currency,
            cycle=plan.cycle,
            seat_price=str(plan.seat_price),
            base_price=str(plan.base_price),
            included_seats=plan.included_seats,
            minimum_seats=plan.minimum_seats,
            maximum_seats=plan.maximum_seats,
            seats=draft.seats,
            payment_days=plan.payment_days,
            starts_on=draft.starts_on.isoformat(),
            period_start=period_start.isoformat(),
            period_end=next_period(
                period_start,
                plan.cycle,
                draft.starts_on.day,
            ).isoformat(),
            last_priced_on=period_start.isoformat(),
            anchor_day=draft.starts_on.day,
            renewal_enabled=draft.renewal_enabled,
            reference=draft.reference,
        )
        self.repo.create("op_subscription", subscription)
        self.build_invoice(
            subscription,
            [
                InvoiceLine(
                    description=f"{plan.name} subscription",
                    quantity=1,
                    unit_price=recurring_total(subscription),
                    amount=recurring_total(subscription),
                    period_start=subscription.period_start,
                    period_end=subscription.period_end,
                    source="subscription",
                )
            ],
            period_start,
            draft.key,
        )
        self.remember(
            "subscribe",
            draft.key,
            payload,
            "op_subscription",
            subscription.id,
        )
        self.audit(
            "billing.subscription.created",
            "op_subscription",
            subscription.id,
            seats=subscription.seats,
            plan_id=plan.id,
        )
        return subscription

    def build_invoice(
        self,
        subscription: Subscription,
        lines: list[InvoiceLine],
        issue_on: date,
        key: str,
    ) -> Invoice:
        total = money(
            sum((line.amount for line in lines), Decimal("0")),
            subscription.currency,
        )
        if total < 0:
            raise InvalidOperation("Invoice total cannot be negative")
        invoice = Invoice.model_validate(
            {
                **self.identity(),
                "subscription_id": subscription.id,
                "currency": subscription.currency,
                "lines": [line.model_dump() for line in lines],
                "subtotal": total,
                "total": total,
                "due_on": issue_on + timedelta(days=subscription.payment_days),
                "key": key,
            }
        )
        self.repo.create("op_invoice", invoice)
        return invoice

    def post(
        self,
        subscription: Subscription,
        amount: Decimal,
        debit: LedgerAccount,
        credit: LedgerAccount,
        posted_on: date,
        description: str,
        source_type: str,
        source_id: str,
        invoice_id: str | None = None,
    ) -> LedgerEntry | None:
        amount = money(amount, subscription.currency)
        if amount == 0:
            return None
        if amount < 0:
            raise InvalidOperation("Ledger amounts must be positive")
        entry = LedgerEntry.model_validate(
            {
                **self.identity(),
                "subscription_id": subscription.id,
                "invoice_id": invoice_id,
                "currency": subscription.currency,
                "posted_on": posted_on,
                "description": description,
                "source_type": source_type,
                "source_id": source_id,
                "lines": [
                    {"account": debit, "debit": amount},
                    {"account": credit, "credit": amount},
                ],
            }
        )
        return self.repo.create("op_ledger", entry)

    @mutation("admin")
    def issue_invoice(
        self,
        invoice_id: str,
        expected: int,
        issued_on: date,
    ) -> Invoice:
        invoice = self.invoice(invoice_id)
        self.revision(invoice, expected)
        self.accounting_date(issued_on)
        if invoice.status != "draft":
            raise InvalidOperation("Only draft invoices can be issued")
        if issued_on > invoice.due_on:
            raise InvalidOperation("Issue date cannot follow the due date")
        subscription = self.subscription(invoice.subscription_id)
        invoice.status = "paid" if invoice.total == 0 else "issued"
        invoice.issued_on = issued_on
        if invoice.total == 0:
            invoice.paid_on = issued_on
        self.post(
            subscription,
            invoice.total,
            "receivable",
            "revenue",
            issued_on,
            "Subscription invoice",
            "invoice",
            invoice.id,
            invoice.id,
        )
        self.repo.save("op_invoice", invoice, expected)
        self.audit("billing.invoice.issued", "op_invoice", invoice.id)
        return invoice

    @mutation("admin")
    def void_invoice(
        self,
        invoice_id: str,
        expected: int,
        reason: str,
        on: date,
    ) -> Invoice:
        invoice = self.invoice(invoice_id)
        self.revision(invoice, expected)
        if not reason.strip() or len(reason) > 2000:
            raise InvalidOperation("A bounded reason is required")
        self.accounting_date(on)
        if invoice.status not in {"draft", "issued"}:
            raise InvalidOperation("Invoice cannot be voided")
        if invoice.paid_amount or invoice.credits_applied:
            raise InvalidOperation("Allocated invoices cannot be voided")
        subscription = self.subscription(invoice.subscription_id)
        if invoice.status == "issued":
            if invoice.issued_on is not None and on < invoice.issued_on:
                raise InvalidOperation("Void date cannot precede issue date")
            self.post(
                subscription,
                invoice.total,
                "revenue",
                "receivable",
                on,
                "Invoice reversal",
                "invoice_void",
                invoice.id,
                invoice.id,
            )
        invoice.status = "void"
        invoice.void_reason = reason
        self.repo.save("op_invoice", invoice, expected)
        self.audit(
            "billing.invoice.voided",
            "op_invoice",
            invoice.id,
            reason=reason,
        )
        return invoice

    def proration(
        self,
        subscription: Subscription,
        new_total: Decimal,
        on: date,
        key: str,
        description: str,
    ) -> Invoice | Credit | None:
        old_total = recurring_total(subscription)
        delta = fraction_amount(
            new_total - old_total,
            subscription.period_start,
            subscription.period_end,
            on,
            subscription.currency,
        )
        if delta > 0:
            return self.build_invoice(
                subscription,
                [
                    InvoiceLine(
                        description=description,
                        quantity=1,
                        unit_price=delta,
                        amount=delta,
                        period_start=on,
                        period_end=subscription.period_end,
                        source="proration",
                    )
                ],
                on,
                key,
            )
        if delta < 0:
            return self.make_credit(
                subscription,
                -delta,
                description,
                None,
                "proration",
                key,
                on,
            )
        return None

    def pricing_date(self, subscription: Subscription, on: date) -> None:
        if not subscription.period_start <= on < subscription.period_end:
            raise InvalidOperation("Price change must fall inside the current period")
        if on < subscription.last_priced_on:
            raise InvalidOperation("Price change cannot precede the previous price change")
        if on > moment().date():
            raise InvalidOperation("Immediate price changes cannot be future dated")

    @mutation("admin")
    def change_seats(self, subscription_id: str, draft: SeatChange) -> Subscription:
        payload = {"subscription_id": subscription_id, **json_data(draft)}
        previous = self.previous("seats", draft.key, payload)
        if previous is not None:
            return self.subscription(previous.resource_id)
        subscription = self.active_subscription(subscription_id)
        self.revision(subscription, draft.revision)
        self.validate_seats(subscription, draft.seats)
        if draft.timing == "renewal":
            if draft.effective_on != subscription.period_end:
                raise InvalidOperation("Deferred seat changes must use the renewal date")
            subscription.pending_seats = draft.seats
        else:
            self.pricing_date(subscription, draft.effective_on)
            projected = subscription.model_copy(deep=True)
            projected.seats = draft.seats
            self.proration(
                subscription,
                recurring_total(projected),
                draft.effective_on,
                draft.key,
                "Seat quantity proration",
            )
            subscription.seats = draft.seats
            subscription.last_priced_on = draft.effective_on
            subscription.pending_seats = None
        self.repo.save("op_subscription", subscription, draft.revision)
        self.remember(
            "seats",
            draft.key,
            payload,
            "op_subscription",
            subscription.id,
        )
        self.audit(
            "billing.seats.changed",
            "op_subscription",
            subscription.id,
            seats=draft.seats,
            timing=draft.timing,
        )
        return subscription

    def apply_plan_snapshot(self, subscription: Subscription, plan: Plan) -> None:
        subscription.plan_id = plan.id
        subscription.plan_version = plan.version
        subscription.seat_price = plan.seat_price
        subscription.base_price = plan.base_price
        subscription.included_seats = plan.included_seats
        subscription.minimum_seats = plan.minimum_seats
        subscription.maximum_seats = plan.maximum_seats
        subscription.payment_days = plan.payment_days

    @mutation("admin")
    def change_plan(self, subscription_id: str, draft: PlanChange) -> Subscription:
        payload = {"subscription_id": subscription_id, **json_data(draft)}
        previous = self.previous("plan_change", draft.key, payload)
        if previous is not None:
            return self.subscription(previous.resource_id)
        subscription = self.active_subscription(subscription_id)
        self.revision(subscription, draft.revision)
        plan = self.plan(draft.plan_id)
        if not plan.active:
            raise InvalidOperation("Target plan is archived")
        if plan.currency != subscription.currency:
            raise InvalidOperation("Plan currency must remain unchanged")
        if plan.cycle != subscription.cycle:
            raise InvalidOperation("Plan cycle must remain unchanged")
        if plan.id == subscription.plan_id and plan.version == subscription.plan_version:
            raise InvalidOperation("Subscription already uses this plan version")
        self.validate_seats(plan, subscription.seats)
        self.pricing_date(subscription, draft.effective_on)
        if subscription.pending_seats is not None:
            self.validate_seats(plan, subscription.pending_seats)
        projected = subscription.model_copy(deep=True)
        self.apply_plan_snapshot(projected, plan)
        self.proration(
            subscription,
            recurring_total(projected),
            draft.effective_on,
            draft.key,
            "Plan price proration",
        )
        self.apply_plan_snapshot(subscription, plan)
        subscription.last_priced_on = draft.effective_on
        self.repo.save("op_subscription", subscription, draft.revision)
        self.remember(
            "plan_change",
            draft.key,
            payload,
            "op_subscription",
            subscription.id,
        )
        self.audit(
            "billing.subscription.plan_changed",
            "op_subscription",
            subscription.id,
            plan_id=plan.id,
            version=plan.version,
        )
        return subscription

    @mutation("admin")
    def renew(self, subscription_id: str, draft: RenewalInput) -> Invoice:
        payload = {"subscription_id": subscription_id, **json_data(draft)}
        previous = self.previous("renew", draft.key, payload)
        if previous is not None:
            return self.invoice(previous.resource_id)
        subscription = self.active_subscription(subscription_id)
        self.revision(subscription, draft.revision)
        if not subscription.renewal_enabled:
            raise InvalidOperation("Automatic renewal is disabled")
        if subscription.cancel_on is not None:
            raise InvalidOperation("Cancellation is scheduled")
        if draft.renew_on != subscription.period_end:
            raise InvalidOperation("Renewal must start at the current period boundary")
        self.validate_start(draft.renew_on)
        outstanding = self.repo.related(
            "op_invoice",
            Invoice,
            "subscription_id",
            subscription.id,
        )
        if any(
            invoice.status == "draft"
            for invoice in outstanding
        ):
            raise InvalidOperation("Issue or void existing drafts before renewal")
        grace = self.configuration().grace_days
        if any(
            invoice.status == "issued"
            and invoice.due_on + timedelta(days=grace) < draft.renew_on
            for invoice in outstanding
        ):
            raise InvalidOperation("Overdue invoices must be settled before renewal")
        if subscription.pending_seats is not None:
            self.validate_seats(subscription, subscription.pending_seats)
            subscription.seats = subscription.pending_seats
            subscription.pending_seats = None
        subscription.period_start = subscription.period_end
        subscription.last_priced_on = subscription.period_start
        subscription.period_end = next_period(
            subscription.period_start,
            subscription.cycle,
            subscription.anchor_day,
        )
        amount = recurring_total(subscription)
        invoice = self.build_invoice(
            subscription,
            [
                InvoiceLine(
                    description="Subscription renewal",
                    quantity=1,
                    unit_price=amount,
                    amount=amount,
                    period_start=subscription.period_start,
                    period_end=subscription.period_end,
                    source="subscription",
                )
            ],
            draft.renew_on,
            draft.key,
        )
        self.repo.save("op_subscription", subscription, draft.revision)
        self.remember("renew", draft.key, payload, "op_invoice", invoice.id)
        self.audit(
            "billing.subscription.renewed",
            "op_subscription",
            subscription.id,
            invoice_id=invoice.id,
        )
        return invoice

    def make_credit(
        self,
        subscription: Subscription,
        amount: Decimal,
        reason: str,
        expires_on: date | None,
        source: Literal["manual", "proration", "cancellation", "refund"],
        key: str,
        on: date,
    ) -> Credit:
        amount = positive_money(amount, subscription.currency)
        credit = self.make(
            Credit,
            subscription_id=subscription.id,
            currency=subscription.currency,
            amount=str(amount),
            remaining=str(amount),
            reason=reason,
            expires_on=expires_on.isoformat() if expires_on else None,
            source=source,
            key=key,
        )
        self.repo.create("op_credit", credit)
        self.post(
            subscription,
            amount,
            "adjustment",
            "credit_liability",
            on,
            "Subscription credit issued",
            "credit",
            credit.id,
        )
        return credit

    @mutation("admin")
    def issue_credit(self, draft: CreditDraft) -> Credit:
        payload = json_data(draft)
        previous = self.previous("credit", draft.key, payload)
        if previous is not None:
            return self.credit(previous.resource_id)
        subscription = self.subscription(draft.subscription_id)
        if draft.amount > self.configuration().credit_approval_limit:
            raise InvalidOperation("Credit exceeds the configured approval limit")
        today = moment().date()
        if draft.expires_on is not None:
            if not today <= draft.expires_on <= today + timedelta(days=730):
                raise InvalidOperation("Credit expiration must be within two years")
        credit = self.make_credit(
            subscription,
            draft.amount,
            draft.reason,
            draft.expires_on,
            "manual",
            draft.key,
            today,
        )
        self.remember("credit", draft.key, payload, "op_credit", credit.id)
        self.audit(
            "billing.credit.issued",
            "op_credit",
            credit.id,
            amount=str(credit.amount),
        )
        return credit

    @mutation("admin")
    def apply_credit(self, invoice_id: str, draft: CreditApplication) -> Invoice:
        payload = {"invoice_id": invoice_id, **json_data(draft)}
        previous = self.previous("credit_apply", draft.key, payload)
        if previous is not None:
            return self.invoice(previous.resource_id)
        invoice = self.invoice(invoice_id)
        self.revision(invoice, draft.revision)
        if invoice.status != "issued":
            raise InvalidOperation("Credit requires an issued invoice")
        credit = self.credit(draft.credit_id)
        if credit.subscription_id != invoice.subscription_id:
            raise InvalidOperation("Credit belongs to a different subscription")
        if credit.currency != invoice.currency:
            raise InvalidOperation("Credit currency differs from invoice")
        if credit.status != "available":
            raise InvalidOperation("Credit is not available")
        if credit.expires_on is not None and draft.on > credit.expires_on:
            raise InvalidOperation("Credit has expired")
        if invoice.issued_on is not None and draft.on < invoice.issued_on:
            raise InvalidOperation("Allocation cannot precede invoice issue")
        if draft.on < credit.created_at.date():
            raise InvalidOperation("Allocation cannot precede credit creation")
        self.accounting_date(draft.on)
        amount = positive_money(draft.amount, invoice.currency)
        balance = invoice.total - invoice.paid_amount - invoice.credits_applied
        if amount > balance or amount > credit.remaining:
            raise InvalidOperation("Allocation exceeds available balance")
        expected_credit = credit.revision
        credit.remaining = money(credit.remaining - amount, credit.currency)
        if credit.remaining == 0:
            credit.status = "spent"
        invoice.credits_applied = money(
            invoice.credits_applied + amount,
            invoice.currency,
        )
        if invoice.credits_applied + invoice.paid_amount == invoice.total:
            invoice.status = "paid"
            invoice.paid_on = draft.on
        self.repo.save("op_credit", credit, expected_credit)
        self.repo.save("op_invoice", invoice, draft.revision)
        self.post(
            self.subscription(invoice.subscription_id),
            amount,
            "credit_liability",
            "receivable",
            draft.on,
            "Credit applied to invoice",
            "credit_application",
            credit.id,
            invoice.id,
        )
        self.remember(
            "credit_apply",
            draft.key,
            payload,
            "op_invoice",
            invoice.id,
        )
        self.audit(
            "billing.credit.applied",
            "op_invoice",
            invoice.id,
            credit_id=credit.id,
            amount=str(amount),
        )
        return invoice

    @mutation("admin")
    def record_payment(self, invoice_id: str, draft: PaymentDraft) -> Payment:
        payload = {"invoice_id": invoice_id, **json_data(draft)}
        previous = self.previous("payment", draft.key, payload)
        if previous is not None:
            return self.repo.get("op_payment", previous.resource_id, Payment)
        invoice = self.invoice(invoice_id)
        self.revision(invoice, draft.revision)
        if not self.configuration().allow_manual_payments:
            raise InvalidOperation("Manual payment recording is disabled")
        if invoice.status != "issued":
            raise InvalidOperation("Payment requires an issued invoice")
        self.accounting_date(draft.received_on)
        if invoice.issued_on is not None and draft.received_on < invoice.issued_on:
            raise InvalidOperation("Payment cannot precede issue date")
        amount = positive_money(draft.amount, invoice.currency)
        balance = invoice.total - invoice.credits_applied - invoice.paid_amount
        if amount > balance:
            raise InvalidOperation("Payment exceeds invoice balance")
        payment = self.make(
            Payment,
            subscription_id=invoice.subscription_id,
            invoice_id=invoice.id,
            currency=invoice.currency,
            amount=str(amount),
            received_on=draft.received_on.isoformat(),
            reference=draft.reference,
            method=draft.method,
        )
        self.repo.create("op_payment", payment)
        invoice.paid_amount = money(invoice.paid_amount + amount, invoice.currency)
        if invoice.paid_amount + invoice.credits_applied == invoice.total:
            invoice.status = "paid"
            invoice.paid_on = draft.received_on
        self.repo.save("op_invoice", invoice, draft.revision)
        self.post(
            self.subscription(invoice.subscription_id),
            amount,
            "cash",
            "receivable",
            draft.received_on,
            "Invoice payment received",
            "payment",
            payment.id,
            invoice.id,
        )
        self.remember("payment", draft.key, payload, "op_payment", payment.id)
        self.audit(
            "billing.payment.recorded",
            "op_payment",
            payment.id,
            amount=str(amount),
        )
        return payment

    @mutation("admin")
    def refund_payment(self, payment_id: str, draft: RefundInput) -> Payment:
        payload = {"payment_id": payment_id, **json_data(draft)}
        previous = self.previous("refund", draft.key, payload)
        if previous is not None:
            return self.repo.get("op_payment", previous.resource_id, Payment)
        payment = self.repo.get("op_payment", payment_id, Payment)
        self.revision(payment, draft.revision)
        self.accounting_date(draft.on)
        if draft.on < payment.received_on:
            raise InvalidOperation("Refund cannot precede payment")
        amount = positive_money(draft.amount, payment.currency)
        if amount > payment.amount - payment.refunded:
            raise InvalidOperation("Refund exceeds unrefunded payment amount")
        invoice = self.invoice(payment.invoice_id)
        expected_invoice = invoice.revision
        payment.refunded = money(payment.refunded + amount, payment.currency)
        payment.status = (
            "refunded"
            if payment.refunded == payment.amount
            else "partial_refund"
        )
        invoice.paid_amount = money(invoice.paid_amount - amount, invoice.currency)
        invoice.status = "issued"
        invoice.paid_on = None
        self.repo.save("op_payment", payment, draft.revision)
        self.repo.save("op_invoice", invoice, expected_invoice)
        self.post(
            self.subscription(payment.subscription_id),
            amount,
            "receivable",
            "cash",
            draft.on,
            "Payment refund recorded",
            "refund",
            payment.id,
            invoice.id,
        )
        self.remember("refund", draft.key, payload, "op_payment", payment.id)
        self.audit(
            "billing.payment.refunded",
            "op_payment",
            payment.id,
            amount=str(amount),
            reason=draft.reason,
        )
        return payment

    @mutation("admin")
    def expire_credit(self, credit_id: str, expected: int, on: date) -> Credit:
        credit = self.credit(credit_id)
        self.revision(credit, expected)
        self.accounting_date(on)
        if credit.status != "available":
            raise InvalidOperation("Only available credit can expire")
        if credit.expires_on is None or on <= credit.expires_on:
            raise InvalidOperation("Credit expiration has not elapsed")
        self.post(
            self.subscription(credit.subscription_id),
            credit.remaining,
            "credit_liability",
            "adjustment",
            on,
            "Unused credit expired",
            "credit_expiration",
            credit.id,
        )
        credit.remaining = Decimal("0")
        credit.status = "expired"
        self.repo.save("op_credit", credit, expected)
        self.audit("billing.credit.expired", "op_credit", credit.id)
        return credit

    @mutation("admin")
    def cancel(self, subscription_id: str, draft: CancellationInput) -> Subscription:
        payload = {"subscription_id": subscription_id, **json_data(draft)}
        previous = self.previous("cancel", draft.key, payload)
        if previous is not None:
            return self.subscription(previous.resource_id)
        subscription = self.active_subscription(subscription_id)
        self.revision(subscription, draft.revision)
        if not subscription.period_start <= draft.ends_on <= subscription.period_end:
            raise InvalidOperation("Cancellation must be inside the billing period")
        if draft.immediate:
            self.pricing_date(subscription, draft.ends_on)
            remaining = fraction_amount(
                recurring_total(subscription),
                subscription.period_start,
                subscription.period_end,
                draft.ends_on,
                subscription.currency,
            )
            if remaining > 0:
                self.make_credit(
                    subscription,
                    remaining,
                    draft.reason,
                    None,
                    "cancellation",
                    draft.key,
                    draft.ends_on,
                )
            subscription.status = "ended"
            subscription.ended_on = draft.ends_on
        elif draft.ends_on != subscription.period_end:
            raise InvalidOperation("Scheduled cancellation must match period end")
        subscription.cancel_on = draft.ends_on
        subscription.renewal_enabled = False
        subscription.pending_seats = None
        self.repo.save("op_subscription", subscription, draft.revision)
        self.remember(
            "cancel",
            draft.key,
            payload,
            "op_subscription",
            subscription.id,
        )
        self.audit(
            "billing.subscription.cancelled",
            "op_subscription",
            subscription.id,
            immediate=draft.immediate,
            reason=draft.reason,
        )
        return subscription

    @mutation("admin")
    def finalize_cancellation(
        self,
        subscription_id: str,
        expected: int,
        on: date,
    ) -> Subscription:
        subscription = self.active_subscription(subscription_id)
        self.revision(subscription, expected)
        if subscription.cancel_on is None or on < subscription.cancel_on:
            raise InvalidOperation("Scheduled cancellation is not due")
        self.validate_start(on)
        subscription.status = "ended"
        subscription.ended_on = subscription.cancel_on
        self.repo.save("op_subscription", subscription, expected)
        self.audit(
            "billing.subscription.ended",
            "op_subscription",
            subscription.id,
        )
        return subscription

    @mutation("admin")
    def restore_renewal(self, subscription_id: str, expected: int) -> Subscription:
        subscription = self.active_subscription(subscription_id)
        self.revision(subscription, expected)
        if subscription.cancel_on is not None and subscription.cancel_on <= moment().date():
            raise InvalidOperation("Cancellation date has already elapsed")
        subscription.cancel_on = None
        subscription.renewal_enabled = True
        self.repo.save("op_subscription", subscription, expected)
        self.audit(
            "billing.subscription.renewal_restored",
            "op_subscription",
            subscription.id,
        )
        return subscription

    @mutation("admin")
    def pause(self, subscription_id: str, expected: int, on: date) -> Subscription:
        subscription = self.active_subscription(subscription_id)
        self.revision(subscription, expected)
        if subscription.cancel_on is not None:
            raise InvalidOperation("Scheduled cancellation must be removed before pausing")
        if not subscription.period_start <= on < subscription.period_end:
            raise InvalidOperation("Pause date must fall inside the billing period")
        if on < subscription.last_priced_on or on > moment().date():
            raise InvalidOperation("Pause date must follow pricing activity and not be future dated")
        subscription.status = "paused"
        subscription.pause_started = on
        self.repo.save("op_subscription", subscription, expected)
        self.audit("billing.subscription.paused", "op_subscription", subscription.id)
        return subscription

    @mutation("admin")
    def resume(self, subscription_id: str, expected: int, on: date) -> Subscription:
        subscription = self.subscription(subscription_id)
        self.revision(subscription, expected)
        if subscription.status != "paused" or subscription.pause_started is None:
            raise InvalidOperation("Subscription is not paused")
        paused_days = (on - subscription.pause_started).days
        self.accounting_date(on)
        if not 0 <= paused_days <= 90:
            raise InvalidOperation("Pause duration must be between zero and ninety days")
        subscription.period_end += timedelta(days=paused_days)
        subscription.status = "active"
        subscription.pause_started = None
        self.repo.save("op_subscription", subscription, expected)
        self.audit(
            "billing.subscription.resumed",
            "op_subscription",
            subscription.id,
            paused_days=paused_days,
        )
        return subscription

    def statement(self, subscription_id: str) -> dict[str, JsonValue]:
        subscription = self.subscription(subscription_id)
        invoices = self.repo.related(
            "op_invoice",
            Invoice,
            "subscription_id",
            subscription.id,
        )
        credits = self.repo.related(
            "op_credit",
            Credit,
            "subscription_id",
            subscription.id,
        )
        entries = self.repo.related(
            "op_ledger",
            LedgerEntry,
            "subscription_id",
            subscription.id,
        )
        balance = sum(
            (
                invoice.total - invoice.paid_amount - invoice.credits_applied
                for invoice in invoices
                if invoice.status in {"issued", "paid"}
            ),
            Decimal("0"),
        )
        available = sum(
            (
                credit.remaining
                for credit in credits
                if credit.status == "available"
                and (
                    credit.expires_on is None
                    or credit.expires_on >= moment().date()
                )
            ),
            Decimal("0"),
        )
        return {
            "subscription": json_data(subscription),
            "currency": subscription.currency,
            "amount_due": str(money(balance, subscription.currency)),
            "available_credit": str(money(available, subscription.currency)),
            "invoices": [json_data(invoice) for invoice in invoices],
            "credits": [json_data(credit) for credit in credits],
            "ledger": [json_data(entry) for entry in entries],
            "footer": self.configuration().statement_footer,
        }

    def reconcile(self, period: ReconciliationInput) -> dict[str, JsonValue]:
        period.checked()
        entries = [
            entry
            for entry in self.repo.scan("op_ledger", LedgerEntry)
            if entry.currency == period.currency
            and period.start <= entry.posted_on <= period.end
        ]
        balances: dict[str, Decimal] = {}
        debit = Decimal("0")
        credit = Decimal("0")
        for entry in entries:
            for line in entry.lines:
                debit += line.debit
                credit += line.credit
                balances[line.account] = (
                    balances.get(line.account, Decimal("0"))
                    + line.debit
                    - line.credit
                )
        mismatches: list[JsonValue] = []
        invoices = self.repo.scan("op_invoice", Invoice)
        payments = self.repo.scan("op_payment", Payment)
        for invoice in invoices:
            if invoice.currency != period.currency:
                continue
            if invoice.issued_on is None:
                continue
            if not period.start <= invoice.issued_on <= period.end:
                continue
            payment_total = sum(
                (
                    payment.amount - payment.refunded
                    for payment in payments
                    if payment.invoice_id == invoice.id
                ),
                Decimal("0"),
            )
            if payment_total != invoice.paid_amount:
                mismatches.append(
                    {
                        "invoice_id": invoice.id,
                        "recorded": str(invoice.paid_amount),
                        "payments": str(payment_total),
                    }
                )
        return {
            "start": period.start.isoformat(),
            "end": period.end.isoformat(),
            "currency": period.currency,
            "entry_count": len(entries),
            "total_debit": str(money(debit, period.currency)),
            "total_credit": str(money(credit, period.currency)),
            "balanced": debit == credit,
            "accounts": {
                name: str(money(amount, period.currency))
                for name, amount in sorted(balances.items())
            },
            "payment_mismatches": mismatches,
        }

    def aging(self, on: date, currency: Currency) -> dict[str, JsonValue]:
        self.validate_start(on)
        receivables: dict[str, Decimal] = {}
        for entry in self.repo.scan("op_ledger", LedgerEntry):
            if entry.currency != currency or entry.posted_on > on:
                continue
            if entry.invoice_id is None:
                continue
            delta = sum(
                (
                    line.debit - line.credit
                    for line in entry.lines
                    if line.account == "receivable"
                ),
                Decimal("0"),
            )
            receivables[entry.invoice_id] = (
                receivables.get(entry.invoice_id, Decimal("0")) + delta
            )
        buckets: dict[str, Decimal] = {
            "current": Decimal("0"),
            "days_1_30": Decimal("0"),
            "days_31_60": Decimal("0"),
            "days_61_90": Decimal("0"),
            "over_90": Decimal("0"),
        }
        count = 0
        for invoice in self.repo.scan("op_invoice", Invoice):
            if invoice.currency != currency:
                continue
            if invoice.issued_on is None or invoice.issued_on > on:
                continue
            balance = receivables.get(invoice.id, Decimal("0"))
            if balance <= 0:
                continue
            age = (on - invoice.due_on).days
            if age <= 0:
                bucket = "current"
            elif age <= 30:
                bucket = "days_1_30"
            elif age <= 60:
                bucket = "days_31_60"
            elif age <= 90:
                bucket = "days_61_90"
            else:
                bucket = "over_90"
            buckets[bucket] += balance
            count += 1
        return {
            "on": on.isoformat(),
            "currency": currency,
            "invoice_count": count,
            "buckets": {
                name: str(money(amount, currency))
                for name, amount in buckets.items()
            },
            "total": str(money(sum(buckets.values()), currency)),
        }

    @mutation("admin")
    def queue_renewal_reminders(self, on: date) -> dict[str, JsonValue]:
        from app.operations.notifications import (
            EventContext,
            NotificationDraft,
            NotificationService,
        )

        self.accounting_date(on)
        if on != moment().date():
            raise InvalidOperation("Renewal reminders must be processed for today")
        lead_times = self.configuration().renewal_reminder_days
        subscriptions = [
            subscription
            for subscription in self.repo.scan("op_subscription", Subscription)
            if subscription.status == "active"
            and subscription.renewal_enabled
            and subscription.cancel_on is None
            and (subscription.period_end - on).days in lead_times
        ]
        if len(subscriptions) > 100:
            raise InvalidOperation("Reminder batch exceeds one hundred subscriptions")
        notifications = NotificationService(self.session, self.actor)
        deliveries: list[JsonValue] = []
        for subscription in subscriptions:
            key = self.command_id(
                "renewal_reminder",
                f"{subscription.id}.{on.isoformat()}",
            )
            queued = notifications.enqueue(
                NotificationDraft(
                    recipient_id=self.actor.id,
                    event="billing_due",
                    context=EventContext(
                        subject="Subscription renewal approaching",
                        resource_id=subscription.id,
                        amount=str(recurring_total(subscription)),
                        currency=subscription.currency,
                        status="active",
                    ),
                    key=key,
                )
            )
            deliveries.extend(delivery.id for delivery in queued)
        return {
            "on": on.isoformat(),
            "subscription_count": len(subscriptions),
            "delivery_ids": deliveries,
        }
