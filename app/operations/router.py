from __future__ import annotations

from collections.abc import Callable, Coroutine
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.routing import APIRoute
from pydantic import Field, ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.datastore import session_dependency
from app.core.domain import AccessDenied, Actor, InvalidOperation, MissingRecord
from app.core.identity import require_actor
from app.operations.billing import (
    BillingService,
    CancellationInput,
    Credit,
    CreditApplication,
    CreditDraft,
    Invoice,
    Payment,
    PaymentDraft,
    Plan,
    PlanChange,
    PlanDraft,
    PlanRevision,
    ReconciliationInput,
    RefundInput,
    RenewalInput,
    SeatChange,
    Subscription,
    SubscriptionDraft,
)
from app.operations.foundation import (
    Currency,
    DateRange,
    Identifier,
    Kind,
    Model,
    Pagination,
    ReasonInput,
    RevisionInput,
    json_data,
)
from app.operations.governance import (
    Configuration,
    ConfigurationDraft,
    ConfigurationProposal,
    ConfigurationRevision,
    GovernanceService,
    HoldDraft,
    LegalHold,
    PurgeInput,
    RetentionDraft,
    RetentionPolicy,
    RetentionPreview,
    RetentionRevision,
)
from app.operations.inventory import (
    AdjustmentInput,
    AllocationInput,
    CountDraft,
    InventoryService,
    Item,
    ItemDraft,
    ItemRevision,
    Location,
    LocationDraft,
    OrderDraft,
    PurchaseOrder,
    Receipt,
    ReceiptDraft,
    Reservation,
    ReservationDraft,
    ReturnDraft,
    StockBalance,
    StockCount,
    StockMovement,
    Supplier,
    SupplierDraft,
    Transfer,
    TransferDraft,
)
from app.operations.notifications import (
    ClaimInput,
    DeliveryResult,
    LeaseClaim,
    NotificationDraft,
    NotificationService,
    NotificationTemplate,
    PreferenceDraft,
    RetryInput,
    TemplateDraft,
    TemplateRevision,
)
from app.operations.reports import (
    Dataset,
    DatasetDraft,
    DatasetRevision,
    DueRunInput,
    ExportHistory,
    ExportInput,
    ManualRunInput,
    PreviewInput,
    ReportRun,
    ReportSchedule,
    ReportService,
    ScheduleDraft,
)
from app.operations.support import (
    AssignmentInput,
    BusinessCalendar,
    CalendarDraft,
    CalendarRevision,
    EscalationEvent,
    EscalationInput,
    PolicyDraft,
    PriorityInput,
    QueueDraft,
    QueueRevision,
    RequestAction,
    RequestDraft,
    ResponseInput,
    ServicePolicy,
    SupportQueue,
    SupportService,
    TransferInput,
    WorkLog,
    WorkRequest,
)


class OperationsRoute(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Coroutine[object, object, Response]]:
        handler = super().get_route_handler()

        async def route(request: Request) -> Response:
            try:
                return await handler(request)
            except AccessDenied:
                raise HTTPException(403, "Operation is not permitted") from None
            except MissingRecord:
                raise HTTPException(404, "Resource not found") from None
            except InvalidOperation as error:
                raise HTTPException(409, str(error)) from None
            except ValidationError:
                raise HTTPException(422, "Operation data failed validation") from None
            except IntegrityError:
                raise HTTPException(409, "Resource conflicts with an existing operation") from None

        return route


router = APIRouter(
    prefix="/desk/operations",
    tags=["Operations"],
    route_class=OperationsRoute,
    dependencies=[Depends(require_actor)],
)
SessionDependency = Annotated[Session, Depends(session_dependency)]
ActorDependency = Annotated[Actor, Depends(require_actor)]


def billing_service(
    session: SessionDependency,
    actor: ActorDependency,
) -> BillingService:
    return BillingService(session, actor)


def support_service(
    session: SessionDependency,
    actor: ActorDependency,
) -> SupportService:
    return SupportService(session, actor)


def inventory_service(
    session: SessionDependency,
    actor: ActorDependency,
) -> InventoryService:
    return InventoryService(session, actor)


def report_service(
    session: SessionDependency,
    actor: ActorDependency,
) -> ReportService:
    return ReportService(session, actor)


def governance_service(
    session: SessionDependency,
    actor: ActorDependency,
) -> GovernanceService:
    return GovernanceService(session, actor)


def notification_service(
    session: SessionDependency,
    actor: ActorDependency,
) -> NotificationService:
    return NotificationService(session, actor)


BillingDependency = Annotated[BillingService, Depends(billing_service)]
SupportDependency = Annotated[SupportService, Depends(support_service)]
InventoryDependency = Annotated[InventoryService, Depends(inventory_service)]
ReportDependency = Annotated[ReportService, Depends(report_service)]
GovernanceDependency = Annotated[GovernanceService, Depends(governance_service)]
NotificationDependency = Annotated[NotificationService, Depends(notification_service)]


def pagination(
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> Pagination:
    return Pagination(offset=offset, limit=limit)


PageDependency = Annotated[Pagination, Depends(pagination)]


class DatedRevision(RevisionInput):
    on: date


class DatedReason(ReasonInput):
    on: date


class ExpiryBatch(Model):
    at: datetime | None = None
    limit: int = Field(default=100, ge=1, le=100)


class PreferenceInput(PreferenceDraft):
    revision: int | None = Field(default=None, ge=1)


class RollbackInput(ReasonInput):
    historical_revision_id: Identifier


@router.get("/plans")
def list_plans(
    service: BillingDependency,
    page: PageDependency,
) -> dict[str, object]:
    return dict(service.plans(page))


@router.post("/plans", status_code=201)
def create_plan(
    draft: PlanDraft,
    service: BillingDependency,
) -> Plan:
    return service.create_plan(draft)


@router.get("/plans/{plan_id}")
def get_plan(
    plan_id: Identifier,
    service: BillingDependency,
) -> Plan:
    return service.plan(plan_id)


@router.put("/plans/{plan_id}")
def revise_plan(
    plan_id: Identifier,
    draft: PlanRevision,
    service: BillingDependency,
) -> Plan:
    return service.revise_plan(plan_id, draft)


@router.post("/plans/{plan_id}/archive")
def archive_plan(
    plan_id: Identifier,
    draft: RevisionInput,
    service: BillingDependency,
) -> Plan:
    return service.archive_plan(plan_id, draft.revision)


@router.get("/subscriptions")
def list_subscriptions(
    service: BillingDependency,
    page: PageDependency,
) -> dict[str, object]:
    return dict(service.subscriptions(page))


@router.post("/subscriptions", status_code=201)
def create_subscription(
    draft: SubscriptionDraft,
    service: BillingDependency,
) -> Subscription:
    return service.subscribe(draft)


@router.get("/subscriptions/{subscription_id}")
def get_subscription(
    subscription_id: Identifier,
    service: BillingDependency,
) -> Subscription:
    return service.subscription(subscription_id)


@router.put("/subscriptions/{subscription_id}/seats")
def change_subscription_seats(
    subscription_id: Identifier,
    draft: SeatChange,
    service: BillingDependency,
) -> Subscription:
    return service.change_seats(subscription_id, draft)


@router.put("/subscriptions/{subscription_id}/plan")
def change_subscription_plan(
    subscription_id: Identifier,
    draft: PlanChange,
    service: BillingDependency,
) -> Subscription:
    return service.change_plan(subscription_id, draft)


@router.post("/subscriptions/{subscription_id}/renewals")
def renew_subscription(
    subscription_id: Identifier,
    draft: RenewalInput,
    service: BillingDependency,
) -> Invoice:
    return service.renew(subscription_id, draft)


@router.post("/subscriptions/{subscription_id}/cancellation")
def cancel_subscription(
    subscription_id: Identifier,
    draft: CancellationInput,
    service: BillingDependency,
) -> Subscription:
    return service.cancel(subscription_id, draft)


@router.post("/subscriptions/{subscription_id}/finalize")
def finalize_subscription(
    subscription_id: Identifier,
    draft: DatedRevision,
    service: BillingDependency,
) -> Subscription:
    return service.finalize_cancellation(subscription_id, draft.revision, draft.on)


@router.post("/subscriptions/{subscription_id}/restore-renewal")
def restore_subscription_renewal(
    subscription_id: Identifier,
    draft: RevisionInput,
    service: BillingDependency,
) -> Subscription:
    return service.restore_renewal(subscription_id, draft.revision)


@router.post("/subscriptions/{subscription_id}/pause")
def pause_subscription(
    subscription_id: Identifier,
    draft: DatedRevision,
    service: BillingDependency,
) -> Subscription:
    return service.pause(subscription_id, draft.revision, draft.on)


@router.post("/subscriptions/{subscription_id}/resume")
def resume_subscription(
    subscription_id: Identifier,
    draft: DatedRevision,
    service: BillingDependency,
) -> Subscription:
    return service.resume(subscription_id, draft.revision, draft.on)


@router.get("/subscriptions/{subscription_id}/statement")
def subscription_statement(
    subscription_id: Identifier,
    service: BillingDependency,
) -> dict[str, object]:
    return dict(service.statement(subscription_id))


@router.get("/invoices")
def list_invoices(
    service: BillingDependency,
    page: PageDependency,
) -> dict[str, object]:
    return dict(service.invoices(page))


@router.get("/invoices/{invoice_id}")
def get_invoice(
    invoice_id: Identifier,
    service: BillingDependency,
) -> Invoice:
    return service.invoice(invoice_id)


@router.post("/invoices/{invoice_id}/issue")
def issue_invoice(
    invoice_id: Identifier,
    draft: DatedRevision,
    service: BillingDependency,
) -> Invoice:
    return service.issue_invoice(invoice_id, draft.revision, draft.on)


@router.post("/invoices/{invoice_id}/void")
def void_invoice(
    invoice_id: Identifier,
    draft: DatedReason,
    service: BillingDependency,
) -> Invoice:
    return service.void_invoice(invoice_id, draft.revision, draft.reason, draft.on)


@router.post("/invoices/{invoice_id}/payments", status_code=201)
def record_payment(
    invoice_id: Identifier,
    draft: PaymentDraft,
    service: BillingDependency,
) -> Payment:
    return service.record_payment(invoice_id, draft)


@router.post("/payments/{payment_id}/refund")
def refund_payment(
    payment_id: Identifier,
    draft: RefundInput,
    service: BillingDependency,
) -> Payment:
    return service.refund_payment(payment_id, draft)


@router.post("/credits", status_code=201)
def create_credit(
    draft: CreditDraft,
    service: BillingDependency,
) -> Credit:
    return service.issue_credit(draft)


@router.get("/credits/{credit_id}")
def get_credit(
    credit_id: Identifier,
    service: BillingDependency,
) -> Credit:
    return service.credit(credit_id)


@router.post("/invoices/{invoice_id}/credits")
def apply_credit(
    invoice_id: Identifier,
    draft: CreditApplication,
    service: BillingDependency,
) -> Invoice:
    return service.apply_credit(invoice_id, draft)


@router.post("/credits/{credit_id}/expire")
def expire_credit(
    credit_id: Identifier,
    draft: DatedRevision,
    service: BillingDependency,
) -> Credit:
    return service.expire_credit(credit_id, draft.revision, draft.on)


@router.post("/ledger/reconciliation")
def reconcile_ledger(
    interval: ReconciliationInput,
    service: BillingDependency,
) -> dict[str, object]:
    return dict(service.reconcile(interval))


@router.get("/ledger/aging")
def invoice_aging(
    on: date,
    currency: Currency,
    service: BillingDependency,
) -> dict[str, object]:
    return dict(service.aging(on, currency))


@router.post("/renewal-reminders")
def queue_renewal_reminders(
    on: date,
    service: BillingDependency,
) -> dict[str, object]:
    return dict(service.queue_renewal_reminders(on))


@router.post("/calendars", status_code=201)
def create_calendar(
    draft: CalendarDraft,
    service: SupportDependency,
) -> BusinessCalendar:
    return service.create_calendar(draft)


@router.get("/calendars/{calendar_id}")
def get_calendar(
    calendar_id: Identifier,
    service: SupportDependency,
) -> BusinessCalendar:
    return service.calendar(calendar_id)


@router.put("/calendars/{calendar_id}")
def revise_calendar(
    calendar_id: Identifier,
    draft: CalendarRevision,
    service: SupportDependency,
) -> BusinessCalendar:
    return service.revise_calendar(calendar_id, draft)


@router.post("/policies", status_code=201)
def create_policy(
    draft: PolicyDraft,
    service: SupportDependency,
) -> ServicePolicy:
    return service.create_policy(draft)


@router.get("/policies/{policy_id}")
def get_policy(
    policy_id: Identifier,
    service: SupportDependency,
) -> ServicePolicy:
    return service.policy(policy_id)


@router.post("/policies/{policy_id}/archive")
def archive_policy(
    policy_id: Identifier,
    draft: RevisionInput,
    service: SupportDependency,
) -> ServicePolicy:
    return service.archive_policy(policy_id, draft.revision)


@router.get("/queues")
def list_queues(
    service: SupportDependency,
    page: PageDependency,
) -> dict[str, object]:
    return dict(service.queues(page))


@router.post("/queues", status_code=201)
def create_queue(
    draft: QueueDraft,
    service: SupportDependency,
) -> SupportQueue:
    return service.create_queue(draft)


@router.get("/queues/{queue_id}")
def get_queue(
    queue_id: Identifier,
    service: SupportDependency,
) -> SupportQueue:
    return service.queue(queue_id)


@router.put("/queues/{queue_id}")
def revise_queue(
    queue_id: Identifier,
    draft: QueueRevision,
    service: SupportDependency,
) -> SupportQueue:
    return service.revise_queue(queue_id, draft)


@router.post("/queues/{queue_id}/archive")
def archive_queue(
    queue_id: Identifier,
    draft: RevisionInput,
    service: SupportDependency,
) -> SupportQueue:
    return service.archive_queue(queue_id, draft.revision)


@router.get("/queues/{queue_id}/summary")
def queue_summary(
    queue_id: Identifier,
    service: SupportDependency,
) -> dict[str, object]:
    return dict(service.queue_summary(queue_id))


@router.get("/requests")
def list_requests(
    service: SupportDependency,
    page: PageDependency,
) -> dict[str, object]:
    return dict(service.requests(page))


@router.post("/requests", status_code=201)
def open_request(
    draft: RequestDraft,
    service: SupportDependency,
) -> WorkRequest:
    return service.open_request(draft)


@router.get("/requests/{request_id}")
def get_request(
    request_id: Identifier,
    service: SupportDependency,
) -> WorkRequest:
    return service.request(request_id)


@router.post("/requests/{request_id}/assignment")
def assign_request(
    request_id: Identifier,
    draft: AssignmentInput,
    service: SupportDependency,
) -> WorkRequest:
    return service.assign(request_id, draft)


@router.post("/requests/{request_id}/start")
def start_request(
    request_id: Identifier,
    draft: RequestAction,
    service: SupportDependency,
) -> WorkRequest:
    return service.start(request_id, draft)


@router.post("/requests/{request_id}/responses")
def respond_to_request(
    request_id: Identifier,
    draft: ResponseInput,
    service: SupportDependency,
) -> WorkRequest:
    return service.respond(request_id, draft)


@router.post("/requests/{request_id}/pending")
def pend_request(
    request_id: Identifier,
    draft: RequestAction,
    service: SupportDependency,
) -> WorkRequest:
    return service.pend(request_id, draft)


@router.post("/requests/{request_id}/resume")
def resume_request(
    request_id: Identifier,
    draft: RequestAction,
    service: SupportDependency,
) -> WorkRequest:
    return service.resume(request_id, draft)


@router.post("/requests/{request_id}/resolve")
def resolve_request(
    request_id: Identifier,
    draft: RequestAction,
    service: SupportDependency,
) -> WorkRequest:
    return service.resolve(request_id, draft)


@router.post("/requests/{request_id}/close")
def close_request(
    request_id: Identifier,
    draft: RequestAction,
    service: SupportDependency,
) -> WorkRequest:
    return service.close(request_id, draft)


@router.post("/requests/{request_id}/reopen")
def reopen_request(
    request_id: Identifier,
    draft: RequestAction,
    service: SupportDependency,
) -> WorkRequest:
    return service.reopen(request_id, draft)


@router.post("/requests/{request_id}/transfer")
def transfer_request(
    request_id: Identifier,
    draft: TransferInput,
    service: SupportDependency,
) -> WorkRequest:
    return service.transfer(request_id, draft)


@router.put("/requests/{request_id}/priority")
def change_request_priority(
    request_id: Identifier,
    draft: PriorityInput,
    service: SupportDependency,
) -> WorkRequest:
    return service.change_priority(request_id, draft)


@router.post("/requests/{request_id}/notes", status_code=201)
def add_request_note(
    request_id: Identifier,
    draft: ResponseInput,
    service: SupportDependency,
) -> WorkLog:
    return service.add_note(request_id, draft)


@router.get("/requests/{request_id}/timeline")
def request_timeline(
    request_id: Identifier,
    service: SupportDependency,
) -> dict[str, object]:
    return dict(service.timeline(request_id))


@router.get("/requests/{request_id}/clock")
def request_clock(
    request_id: Identifier,
    service: SupportDependency,
    at: datetime | None = None,
) -> dict[str, object]:
    return dict(service.service_clock(request_id, at))


@router.post("/escalations/process")
def process_escalations(
    draft: EscalationInput,
    service: SupportDependency,
) -> dict[str, object]:
    return dict(service.process_escalations(draft))


@router.post("/escalations/{event_id}/acknowledge")
def acknowledge_escalation(
    event_id: Identifier,
    draft: RevisionInput,
    service: SupportDependency,
) -> EscalationEvent:
    return service.acknowledge_escalation(event_id, draft.revision)


@router.post("/support/performance")
def support_performance(
    interval: DateRange,
    service: SupportDependency,
) -> dict[str, object]:
    return dict(service.performance(interval))


@router.post("/support/resolution-followup")
def close_due_resolutions(
    service: SupportDependency,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
) -> dict[str, object]:
    return dict(service.close_due_resolutions(limit))


@router.post("/suppliers", status_code=201)
def create_supplier(
    draft: SupplierDraft,
    service: InventoryDependency,
) -> Supplier:
    return service.create_supplier(draft)


@router.get("/suppliers/{supplier_id}")
def get_supplier(
    supplier_id: Identifier,
    service: InventoryDependency,
) -> Supplier:
    return service.supplier(supplier_id)


@router.post("/locations", status_code=201)
def create_location(
    draft: LocationDraft,
    service: InventoryDependency,
) -> Location:
    return service.create_location(draft)


@router.get("/locations/{location_id}")
def get_location(
    location_id: Identifier,
    service: InventoryDependency,
) -> Location:
    return service.location(location_id)


@router.get("/items")
def list_items(
    service: InventoryDependency,
    page: PageDependency,
) -> dict[str, object]:
    return dict(service.items(page))


@router.post("/items", status_code=201)
def create_item(
    draft: ItemDraft,
    service: InventoryDependency,
) -> Item:
    return service.create_item(draft)


@router.get("/items/{item_id}")
def get_item(
    item_id: Identifier,
    service: InventoryDependency,
) -> Item:
    return service.item(item_id)


@router.put("/items/{item_id}")
def revise_item(
    item_id: Identifier,
    draft: ItemRevision,
    service: InventoryDependency,
) -> Item:
    return service.revise_item(item_id, draft)


@router.post("/items/{item_id}/archive")
def archive_item(
    item_id: Identifier,
    draft: RevisionInput,
    service: InventoryDependency,
) -> Item:
    return service.archive_item(item_id, draft.revision)


@router.get("/purchase-orders")
def list_orders(
    service: InventoryDependency,
    page: PageDependency,
) -> dict[str, object]:
    return dict(service.orders(page))


@router.post("/purchase-orders", status_code=201)
def create_order(
    draft: OrderDraft,
    service: InventoryDependency,
) -> PurchaseOrder:
    return service.create_order(draft)


@router.get("/purchase-orders/{order_id}")
def get_order(
    order_id: Identifier,
    service: InventoryDependency,
) -> PurchaseOrder:
    return service.order(order_id)


@router.post("/purchase-orders/{order_id}/approve")
def approve_order(
    order_id: Identifier,
    draft: RevisionInput,
    service: InventoryDependency,
) -> PurchaseOrder:
    return service.approve_order(order_id, draft.revision)


@router.post("/purchase-orders/{order_id}/cancel")
def cancel_order(
    order_id: Identifier,
    draft: ReasonInput,
    service: InventoryDependency,
) -> PurchaseOrder:
    return service.cancel_order(order_id, draft.revision, draft.reason)


@router.post("/purchase-orders/{order_id}/receipts", status_code=201)
def receive_order(
    order_id: Identifier,
    draft: ReceiptDraft,
    service: InventoryDependency,
) -> Receipt:
    return service.receive(order_id, draft)


@router.post("/purchase-orders/{order_id}/close")
def close_order(
    order_id: Identifier,
    draft: ReasonInput,
    service: InventoryDependency,
) -> PurchaseOrder:
    return service.close_order(order_id, draft.revision, draft.reason)


@router.post("/purchase-orders/{order_id}/returns")
def return_order_stock(
    order_id: Identifier,
    draft: ReturnDraft,
    service: InventoryDependency,
) -> PurchaseOrder:
    return service.return_to_supplier(order_id, draft)


@router.get("/purchase-orders/{order_id}/summary")
def order_summary(
    order_id: Identifier,
    service: InventoryDependency,
) -> dict[str, object]:
    return dict(service.order_summary(order_id))


@router.get("/stock/{item_id}/{location_id}")
def get_stock(
    item_id: Identifier,
    location_id: Identifier,
    service: InventoryDependency,
) -> StockBalance:
    return service.stock(item_id, location_id)


@router.get("/stock/{item_id}/{location_id}/card")
def get_stock_card(
    item_id: Identifier,
    location_id: Identifier,
    service: InventoryDependency,
) -> dict[str, object]:
    return dict(service.stock_card(item_id, location_id))


@router.post("/stock-adjustments", status_code=201)
def adjust_stock(
    draft: AdjustmentInput,
    service: InventoryDependency,
) -> StockMovement:
    return service.adjust(draft)


@router.get("/inventory/valuation")
def inventory_valuation(
    currency: Currency,
    service: InventoryDependency,
) -> dict[str, object]:
    return dict(service.valuation(currency))


@router.get("/locations/{location_id}/reorder")
def inventory_reorder(
    location_id: Identifier,
    service: InventoryDependency,
) -> dict[str, object]:
    return dict(service.reorder_suggestions(location_id))


@router.post("/reservations", status_code=201)
def reserve_stock(
    draft: ReservationDraft,
    service: InventoryDependency,
) -> Reservation:
    return service.reserve(draft)


@router.get("/reservations/{reservation_id}")
def get_reservation(
    reservation_id: Identifier,
    service: InventoryDependency,
) -> Reservation:
    return service.reservation(reservation_id)


@router.post("/reservations/{reservation_id}/consume")
def consume_reservation(
    reservation_id: Identifier,
    draft: AllocationInput,
    service: InventoryDependency,
) -> Reservation:
    return service.consume(reservation_id, draft)


@router.post("/reservations/{reservation_id}/release")
def release_reservation(
    reservation_id: Identifier,
    draft: AllocationInput,
    service: InventoryDependency,
) -> Reservation:
    return service.release(reservation_id, draft)


@router.post("/reservation-expiration")
def expire_reservations(
    draft: ExpiryBatch,
    service: InventoryDependency,
) -> dict[str, object]:
    return dict(service.expire_reservations(draft.at, draft.limit))


@router.post("/transfers", status_code=201)
def prepare_transfer(
    draft: TransferDraft,
    service: InventoryDependency,
) -> Transfer:
    return service.prepare_transfer(draft)


@router.get("/transfers/{transfer_id}")
def get_transfer(
    transfer_id: Identifier,
    service: InventoryDependency,
) -> Transfer:
    return service.transfer(transfer_id)


@router.post("/transfers/{transfer_id}/ship")
def ship_transfer(
    transfer_id: Identifier,
    draft: RevisionInput,
    service: InventoryDependency,
) -> Transfer:
    return service.ship_transfer(transfer_id, draft.revision)


@router.post("/transfers/{transfer_id}/receive")
def receive_transfer(
    transfer_id: Identifier,
    draft: RevisionInput,
    service: InventoryDependency,
) -> Transfer:
    return service.receive_transfer(transfer_id, draft.revision)


@router.post("/transfers/{transfer_id}/cancel")
def cancel_transfer(
    transfer_id: Identifier,
    draft: RevisionInput,
    service: InventoryDependency,
) -> Transfer:
    return service.cancel_transfer(transfer_id, draft.revision)


@router.post("/stock-counts", status_code=201)
def record_count(
    draft: CountDraft,
    service: InventoryDependency,
) -> StockCount:
    return service.record_count(draft)


@router.post("/stock-counts/{count_id}/approve")
def approve_count(
    count_id: Identifier,
    draft: RevisionInput,
    service: InventoryDependency,
) -> StockCount:
    return service.approve_count(count_id, draft.revision)


@router.post("/stock-counts/{count_id}/reject")
def reject_count(
    count_id: Identifier,
    draft: ReasonInput,
    service: InventoryDependency,
) -> StockCount:
    return service.reject_count(count_id, draft.revision, draft.reason)


@router.get("/datasets")
def list_datasets(
    service: ReportDependency,
    page: PageDependency,
) -> dict[str, object]:
    return dict(service.datasets(page))


@router.post("/datasets", status_code=201)
def create_dataset(
    draft: DatasetDraft,
    service: ReportDependency,
) -> Dataset:
    return service.create_dataset(draft)


@router.get("/datasets/{dataset_id}")
def get_dataset(
    dataset_id: Identifier,
    service: ReportDependency,
) -> Dataset:
    return service.dataset(dataset_id)


@router.put("/datasets/{dataset_id}")
def revise_dataset(
    dataset_id: Identifier,
    draft: DatasetRevision,
    service: ReportDependency,
) -> Dataset:
    return service.revise_dataset(dataset_id, draft)


@router.post("/datasets/{dataset_id}/archive")
def archive_dataset(
    dataset_id: Identifier,
    draft: RevisionInput,
    service: ReportDependency,
) -> Dataset:
    return service.archive_dataset(dataset_id, draft.revision)


@router.post("/datasets/{dataset_id}/preview")
def preview_dataset(
    dataset_id: Identifier,
    interval: PreviewInput,
    service: ReportDependency,
) -> dict[str, object]:
    return dict(service.preview(dataset_id, interval))


@router.post("/datasets/{dataset_id}/runs", status_code=201)
def run_dataset(
    dataset_id: Identifier,
    draft: ManualRunInput,
    service: ReportDependency,
) -> ReportRun:
    return service.run_manual(dataset_id, draft)


@router.post("/report-schedules", status_code=201)
def create_schedule(
    draft: ScheduleDraft,
    service: ReportDependency,
) -> ReportSchedule:
    return service.create_schedule(draft)


@router.get("/report-schedules/{schedule_id}")
def get_schedule(
    schedule_id: Identifier,
    service: ReportDependency,
) -> ReportSchedule:
    return service.schedule(schedule_id)


@router.post("/report-schedules/{schedule_id}/pause")
def pause_schedule(
    schedule_id: Identifier,
    draft: RevisionInput,
    service: ReportDependency,
) -> ReportSchedule:
    return service.pause_schedule(schedule_id, draft.revision)


@router.post("/report-schedules/{schedule_id}/resume")
def resume_schedule(
    schedule_id: Identifier,
    draft: RevisionInput,
    service: ReportDependency,
) -> ReportSchedule:
    return service.resume_schedule(schedule_id, draft.revision)


@router.post("/report-schedules/{schedule_id}/archive")
def archive_schedule(
    schedule_id: Identifier,
    draft: RevisionInput,
    service: ReportDependency,
) -> ReportSchedule:
    return service.archive_schedule(schedule_id, draft.revision)


@router.post("/report-scheduler/run")
def run_due_reports(
    draft: DueRunInput,
    service: ReportDependency,
) -> dict[str, object]:
    return dict(service.run_due(draft))


@router.get("/report-schedules/{schedule_id}/history")
def report_schedule_history(
    schedule_id: Identifier,
    service: ReportDependency,
) -> dict[str, object]:
    return dict(service.run_history(schedule_id))


@router.get("/report-runs/{run_id}")
def get_report_run(
    run_id: Identifier,
    service: ReportDependency,
) -> ReportRun:
    return service.run(run_id)


@router.post("/report-runs/{run_id}/exports", status_code=201)
def export_report(
    run_id: Identifier,
    draft: ExportInput,
    service: ReportDependency,
) -> ExportHistory:
    return service.export_run(run_id, draft)


@router.get("/report-runs/{run_id}/exports")
def report_export_history(
    run_id: Identifier,
    service: ReportDependency,
) -> dict[str, object]:
    return dict(service.export_history(run_id))


@router.get("/exports/{export_id}")
def get_report_export(
    export_id: Identifier,
    service: ReportDependency,
) -> ExportHistory:
    return service.export(export_id)


@router.post("/exports/{export_id}/download")
def download_export(
    export_id: Identifier,
    draft: RevisionInput,
    service: ReportDependency,
) -> Response:
    export = service.download_export(export_id, draft.revision)
    return Response(
        content=export.content,
        media_type=export.media_type,
        headers={
            "Content-Disposition": f'attachment; filename="report-{export.id}.{export.format}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
            "ETag": f'"{export.sha256}"',
        },
    )


@router.get("/audit")
def list_audit_events(
    service: GovernanceDependency,
    page: PageDependency,
) -> dict[str, object]:
    return dict(service.audit_events(page))


@router.get("/audit/resources/{kind}/{resource_id}")
def get_resource_audit(
    kind: Kind,
    resource_id: Identifier,
    service: GovernanceDependency,
    page: PageDependency,
) -> dict[str, object]:
    return dict(service.resource_audit(kind, resource_id, page))


@router.get("/audit/summary")
def get_audit_summary(
    start: datetime,
    end: datetime,
    service: GovernanceDependency,
) -> dict[str, object]:
    return dict(service.audit_summary(start, end))


@router.post("/configurations", status_code=201)
def create_configuration(
    draft: ConfigurationDraft,
    service: GovernanceDependency,
) -> Configuration:
    return service.create_configuration(draft)


@router.get("/configurations/{configuration_id}")
def get_configuration(
    configuration_id: Identifier,
    service: GovernanceDependency,
) -> Configuration:
    return service.configuration(configuration_id)


@router.post("/configurations/{configuration_id}/proposals", status_code=201)
def propose_configuration(
    configuration_id: Identifier,
    draft: ConfigurationProposal,
    service: GovernanceDependency,
) -> ConfigurationRevision:
    return service.propose_configuration(configuration_id, draft)


@router.get("/configurations/{configuration_id}/history")
def configuration_history(
    configuration_id: Identifier,
    service: GovernanceDependency,
) -> dict[str, object]:
    return dict(service.configuration_history(configuration_id))


@router.post("/configuration-revisions/{revision_id}/approve")
def approve_configuration(
    revision_id: Identifier,
    draft: RevisionInput,
    service: GovernanceDependency,
) -> ConfigurationRevision:
    return service.approve_configuration(revision_id, draft.revision)


@router.post("/configuration-revisions/{revision_id}/activate")
def activate_configuration(
    revision_id: Identifier,
    draft: RevisionInput,
    service: GovernanceDependency,
) -> Configuration:
    return service.activate_configuration(revision_id, draft.revision)


@router.post("/configuration-revisions/{revision_id}/reject")
def reject_configuration(
    revision_id: Identifier,
    draft: ReasonInput,
    service: GovernanceDependency,
) -> ConfigurationRevision:
    return service.reject_configuration(revision_id, draft.revision, draft.reason)


@router.get("/configuration-comparison")
def compare_configuration_revisions(
    first_id: Identifier,
    second_id: Identifier,
    service: GovernanceDependency,
) -> dict[str, object]:
    return dict(service.compare_revisions(first_id, second_id))


@router.post("/configurations/{configuration_id}/rollback-proposals", status_code=201)
def propose_configuration_rollback(
    configuration_id: Identifier,
    draft: RollbackInput,
    service: GovernanceDependency,
) -> ConfigurationRevision:
    return service.propose_rollback(
        configuration_id,
        draft.historical_revision_id,
        draft.revision,
        draft.reason,
    )


@router.post("/retention-policies", status_code=201)
def create_retention_policy(
    draft: RetentionDraft,
    service: GovernanceDependency,
) -> RetentionPolicy:
    return service.create_retention(draft)


@router.get("/retention-policies/{policy_id}")
def get_retention_policy(
    policy_id: Identifier,
    service: GovernanceDependency,
) -> RetentionPolicy:
    return service.retention_policy(policy_id)


@router.put("/retention-policies/{policy_id}")
def revise_retention_policy(
    policy_id: Identifier,
    draft: RetentionRevision,
    service: GovernanceDependency,
) -> RetentionPolicy:
    return service.revise_retention(policy_id, draft)


@router.get("/retention-policies/{policy_id}/preview")
def preview_retention(
    policy_id: Identifier,
    service: GovernanceDependency,
    observed_at: datetime | None = None,
) -> RetentionPreview:
    return service.retention_preview(policy_id, observed_at)


@router.post("/retention-policies/{policy_id}/purge")
def execute_retention(
    policy_id: Identifier,
    draft: PurgeInput,
    service: GovernanceDependency,
) -> dict[str, object]:
    return dict(service.purge(policy_id, draft))


@router.post("/holds", status_code=201)
def place_legal_hold(
    draft: HoldDraft,
    service: GovernanceDependency,
) -> LegalHold:
    return service.place_hold(draft)


@router.get("/holds/{hold_id}")
def get_legal_hold(
    hold_id: Identifier,
    service: GovernanceDependency,
) -> LegalHold:
    return service.legal_hold(hold_id)


@router.post("/holds/{hold_id}/release")
def release_legal_hold(
    hold_id: Identifier,
    draft: ReasonInput,
    service: GovernanceDependency,
) -> LegalHold:
    return service.release_hold(hold_id, draft.revision, draft.reason)


@router.get("/notification-preferences/{recipient_id}")
def get_notification_preference(
    recipient_id: Identifier,
    service: NotificationDependency,
) -> dict[str, object]:
    return dict(json_data(service.preference(recipient_id)))


@router.put("/notification-preferences/{recipient_id}")
def save_notification_preference(
    recipient_id: Identifier,
    draft: PreferenceInput,
    service: NotificationDependency,
) -> dict[str, object]:
    preference = PreferenceDraft.model_validate(
        draft.model_dump(exclude={"revision"})
    )
    saved = service.save_preference(recipient_id, preference, draft.revision)
    return dict(json_data(saved))


@router.post("/notification-templates", status_code=201)
def create_notification_template(
    draft: TemplateDraft,
    service: NotificationDependency,
) -> NotificationTemplate:
    return service.create_template(draft)


@router.put("/notification-templates/{template_id}")
def revise_notification_template(
    template_id: Identifier,
    draft: TemplateRevision,
    service: NotificationDependency,
) -> NotificationTemplate:
    return service.revise_template(template_id, draft)


@router.post("/notification-templates/{template_id}/archive")
def archive_notification_template(
    template_id: Identifier,
    draft: RevisionInput,
    service: NotificationDependency,
) -> NotificationTemplate:
    return service.archive_template(template_id, draft.revision)


@router.post("/notifications", status_code=201)
def enqueue_notification(
    draft: NotificationDraft,
    service: NotificationDependency,
) -> list[dict[str, object]]:
    return [
        dict(service.public_delivery(delivery))
        for delivery in service.enqueue(draft)
    ]


@router.get("/notifications/inbox")
def notification_inbox(
    service: NotificationDependency,
    page: PageDependency,
) -> dict[str, object]:
    return dict(service.inbox(page))


@router.get("/notifications/outbox")
def notification_outbox(
    service: NotificationDependency,
) -> dict[str, object]:
    return dict(service.outbox_summary())


@router.get("/notifications/{delivery_id}")
def get_notification(
    delivery_id: Identifier,
    service: NotificationDependency,
) -> dict[str, object]:
    return dict(service.public_delivery(service.delivery(delivery_id)))


@router.post("/notifications/{delivery_id}/read")
def read_notification(
    delivery_id: Identifier,
    draft: RevisionInput,
    service: NotificationDependency,
) -> dict[str, object]:
    return dict(service.mark_read(delivery_id, draft.revision))


@router.post("/notification-delivery/claims")
def claim_notification_deliveries(
    draft: ClaimInput,
    service: NotificationDependency,
) -> list[LeaseClaim]:
    return service.claim(draft)


@router.post("/notification-delivery/{delivery_id}/result")
def finish_notification_delivery(
    delivery_id: Identifier,
    draft: DeliveryResult,
    service: NotificationDependency,
) -> dict[str, object]:
    return dict(service.complete(delivery_id, draft))


@router.post("/notifications/{delivery_id}/retry")
def retry_notification(
    delivery_id: Identifier,
    draft: RetryInput,
    service: NotificationDependency,
) -> dict[str, object]:
    return dict(service.retry(delivery_id, draft))


@router.post("/notifications/{delivery_id}/cancel")
def cancel_notification(
    delivery_id: Identifier,
    draft: RevisionInput,
    service: NotificationDependency,
) -> dict[str, object]:
    return dict(service.cancel(delivery_id, draft.revision))


@router.get("/notifications/{delivery_id}/attempts")
def notification_attempts(
    delivery_id: Identifier,
    service: NotificationDependency,
) -> dict[str, object]:
    return dict(service.attempts(delivery_id))
