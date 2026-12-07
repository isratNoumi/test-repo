from __future__ import annotations

import hashlib
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Literal

from pydantic import Field, field_validator, model_validator

from app.core.domain import InvalidOperation, JsonValue
from app.operations.foundation import (
    Currency,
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
    money,
    mutation,
    require_role,
)
from app.operations.governance import InventoryConfiguration, active_configuration


class SupplierDraft(Model):
    name: Title
    reference: Identifier
    currency: Currency = "USD"
    contact_name: str = Field(default="", max_length=120)
    lead_days: int = Field(default=7, ge=0, le=180)
    payment_days: int = Field(default=30, ge=0, le=120)
    notes: Note = ""


class Supplier(Entity):
    name: Title
    reference: Identifier
    currency: Currency
    contact_name: str
    lead_days: int
    payment_days: int
    notes: Note
    active: bool = True


class LocationDraft(Model):
    name: Title
    code: Identifier
    description: Note = ""
    accepts_receipts: bool = True


class Location(Entity):
    name: Title
    code: Identifier
    description: Note
    accepts_receipts: bool
    active: bool = True


class ItemDraft(Model):
    sku: Identifier
    name: Title
    unit: Literal["each", "box", "pack", "metre", "litre"] = "each"
    currency: Currency = "USD"
    standard_cost: Decimal = Field(ge=0, le=1000000)
    preferred_supplier_id: Identifier | None = None
    reorder_point: int = Field(default=0, ge=0, le=1000000)
    reorder_quantity: int = Field(default=1, ge=1, le=1000000)
    description: Note = ""


class Item(Entity):
    sku: Identifier
    name: Title
    unit: str
    currency: Currency
    standard_cost: Decimal
    preferred_supplier_id: Identifier | None
    reorder_point: int
    reorder_quantity: int
    description: Note
    active: bool = True


class ItemRevision(ItemDraft):
    revision: int = Field(ge=1)


class PurchaseLine(Model):
    item_id: Identifier
    quantity: int = Field(ge=1, le=1000000)
    unit_cost: Decimal = Field(ge=0, le=1000000)


class OrderDraft(Model):
    supplier_id: Identifier
    location_id: Identifier
    expected_on: date
    lines: list[PurchaseLine] = Field(min_length=1, max_length=100)
    notes: Note = ""
    key: Identifier

    @model_validator(mode="after")
    def distinct_items(self) -> OrderDraft:
        identifiers = [line.item_id for line in self.lines]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("An item may occur only once in an order")
        return self


class OrderLine(Model):
    item_id: Identifier
    sku: Identifier
    name: Title
    quantity: int
    received: int = 0
    returned: int = 0
    unit_cost: Decimal
    amount: Decimal


class PurchaseOrder(Entity):
    supplier_id: Identifier
    location_id: Identifier
    currency: Currency
    expected_on: date
    lines: list[OrderLine]
    total: Decimal
    notes: Note
    status: Literal[
        "draft",
        "approved",
        "partial",
        "received",
        "closed",
        "cancelled",
    ] = "draft"
    approved_by: Identifier | None = None
    approved_at: datetime | None = None
    closed_reason: Note = ""


class ReceiptLine(Model):
    item_id: Identifier
    quantity: int = Field(ge=1, le=1000000)


class ReceiptDraft(RevisionInput):
    received_on: date
    reference: str = Field(min_length=1, max_length=100)
    lines: list[ReceiptLine] = Field(min_length=1, max_length=100)
    key: Identifier

    @model_validator(mode="after")
    def distinct_items(self) -> ReceiptDraft:
        identifiers = [line.item_id for line in self.lines]
        if len(set(identifiers)) != len(identifiers):
            raise ValueError("Receipt items must be distinct")
        return self


class Receipt(Entity):
    order_id: Identifier
    location_id: Identifier
    supplier_id: Identifier
    received_on: date
    reference: str
    lines: list[ReceiptLine]
    received_by: Identifier


class StockBalance(Entity):
    item_id: Identifier
    location_id: Identifier
    on_hand: int = Field(default=0, ge=0, le=1000000000)
    reserved: int = Field(default=0, ge=0, le=1000000000)
    moving: int = Field(default=0, ge=0, le=1000000000)
    last_movement_at: datetime | None = None

    @model_validator(mode="after")
    def allocations_fit(self) -> StockBalance:
        if self.reserved + self.moving > self.on_hand:
            raise ValueError("Stock allocations exceed on-hand quantity")
        return self


class StockMovement(Entity):
    item_id: Identifier
    location_id: Identifier
    quantity: int
    reserved_delta: int
    moving_delta: int
    resulting_on_hand: int
    resulting_reserved: int
    resulting_moving: int
    reason: Literal[
        "receipt",
        "supplier_return",
        "adjustment",
        "reserve",
        "release",
        "consume",
        "transfer_hold",
        "transfer_release",
        "transfer_out",
        "transfer_in",
        "count",
    ]
    reference_id: Identifier
    actor_id: Identifier
    occurred_on: date
    note: Note


class AdjustmentInput(Model):
    item_id: Identifier
    location_id: Identifier
    quantity: int = Field(ge=-1000000, le=1000000)
    reason: Note = Field(min_length=1)
    occurred_on: date
    key: Identifier

    @field_validator("quantity")
    @classmethod
    def nonzero(cls, value: int) -> int:
        if value == 0:
            raise ValueError("Adjustment must change quantity")
        return value


class ReservationDraft(Model):
    item_id: Identifier
    location_id: Identifier
    quantity: int = Field(ge=1, le=1000000)
    reference: Identifier
    expires_at: datetime
    key: Identifier

    @field_validator("expires_at")
    @classmethod
    def aware_expiry(cls, value: datetime) -> datetime:
        return aware(value)


class Reservation(Entity):
    item_id: Identifier
    location_id: Identifier
    quantity: int
    consumed: int = 0
    released: int = 0
    reference: Identifier
    expires_at: datetime
    status: Literal["active", "consumed", "released", "expired"] = "active"
    owner_id: Identifier


class AllocationInput(RevisionInput):
    quantity: int = Field(ge=1, le=1000000)
    key: Identifier
    note: Note = ""


class ReturnDraft(RevisionInput):
    item_id: Identifier
    quantity: int = Field(ge=1, le=1000000)
    returned_on: date
    reason: Note = Field(min_length=1)
    key: Identifier


class TransferDraft(Model):
    item_id: Identifier
    from_location_id: Identifier
    to_location_id: Identifier
    quantity: int = Field(ge=1, le=1000000)
    reference: Identifier
    key: Identifier

    @model_validator(mode="after")
    def different_locations(self) -> TransferDraft:
        if self.from_location_id == self.to_location_id:
            raise ValueError("Transfer locations must differ")
        return self


class Transfer(Entity):
    item_id: Identifier
    from_location_id: Identifier
    to_location_id: Identifier
    quantity: int
    reference: Identifier
    status: Literal["prepared", "shipped", "received", "cancelled"] = "prepared"
    shipped_at: datetime | None = None
    received_at: datetime | None = None
    prepared_by: Identifier


class CountLine(Model):
    item_id: Identifier
    counted: int = Field(ge=0, le=1000000)


class CountDraft(Model):
    location_id: Identifier
    counted_on: date
    lines: list[CountLine] = Field(min_length=1, max_length=100)
    note: Note = ""

    @model_validator(mode="after")
    def distinct_items(self) -> CountDraft:
        identifiers = [line.item_id for line in self.lines]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("Count items must be distinct")
        return self


class CountObservation(Model):
    item_id: Identifier
    expected: int
    counted: int
    stock_revision: int


class StockCount(Entity):
    location_id: Identifier
    counted_on: date
    lines: list[CountObservation]
    note: Note
    counted_by: Identifier
    approved_by: Identifier | None = None
    approved_at: datetime | None = None
    status: Literal["pending", "approved", "rejected"] = "pending"


class InventoryService(Service):
    def configuration(self) -> InventoryConfiguration:
        value = active_configuration(self, "inventory")
        if not isinstance(value, InventoryConfiguration):
            raise InvalidOperation("Inventory configuration has an unexpected section")
        return value

    def supplier(self, supplier_id: str) -> Supplier:
        return self.repo.get("op_supplier", supplier_id, Supplier)

    def location(self, location_id: str) -> Location:
        return self.repo.get("op_location", location_id, Location)

    def item(self, item_id: str) -> Item:
        return self.repo.get("op_item", item_id, Item)

    def order(self, order_id: str) -> PurchaseOrder:
        return self.repo.get("op_order", order_id, PurchaseOrder)

    def reservation(self, reservation_id: str) -> Reservation:
        return self.repo.get("op_reservation", reservation_id, Reservation)

    def transfer(self, transfer_id: str) -> Transfer:
        return self.repo.get("op_transfer", transfer_id, Transfer)

    def items(self, pagination: Pagination) -> dict[str, JsonValue]:
        return self.repo.page("op_item", Item, pagination)

    def orders(self, pagination: Pagination) -> dict[str, JsonValue]:
        return self.repo.page("op_order", PurchaseOrder, pagination)

    def active_location(self, location_id: str) -> Location:
        location = self.location(location_id)
        if not location.active:
            raise InvalidOperation("Location is inactive")
        return location

    def active_item(self, item_id: str) -> Item:
        item = self.item(item_id)
        if not item.active:
            raise InvalidOperation("Item is inactive")
        return item

    def movement_date(self, value: date) -> None:
        today = moment().date()
        if not today - timedelta(days=93) <= value <= today:
            raise InvalidOperation("Stock date must be within the last ninety-three days")

    @mutation("admin")
    def create_supplier(self, draft: SupplierDraft) -> Supplier:
        suppliers = self.repo.scan("op_supplier", Supplier)
        if any(supplier.reference.lower() == draft.reference.lower() for supplier in suppliers):
            raise InvalidOperation("Supplier reference already exists")
        supplier = Supplier.model_validate(
            {**self.identity(), **json_data(draft)}
        )
        self.repo.create("op_supplier", supplier)
        self.audit("inventory.supplier.created", "op_supplier", supplier.id)
        return supplier

    @mutation("admin")
    def create_location(self, draft: LocationDraft) -> Location:
        locations = self.repo.scan("op_location", Location)
        if any(location.code.lower() == draft.code.lower() for location in locations):
            raise InvalidOperation("Location code already exists")
        location = Location.model_validate(
            {**self.identity(), **json_data(draft)}
        )
        self.repo.create("op_location", location)
        self.audit("inventory.location.created", "op_location", location.id)
        return location

    @mutation("admin")
    def create_item(self, draft: ItemDraft) -> Item:
        if draft.preferred_supplier_id is not None:
            supplier = self.supplier(draft.preferred_supplier_id)
            if not supplier.active or supplier.currency != draft.currency:
                raise InvalidOperation("Preferred supplier is not eligible")
        items = self.repo.scan("op_item", Item)
        if any(item.sku.lower() == draft.sku.lower() for item in items):
            raise InvalidOperation("SKU already exists")
        item = Item.model_validate({**self.identity(), **json_data(draft)})
        item.standard_cost = money(item.standard_cost, item.currency)
        self.repo.create("op_item", item)
        self.audit("inventory.item.created", "op_item", item.id)
        return item

    @mutation("admin")
    def revise_item(self, item_id: str, draft: ItemRevision) -> Item:
        item = self.item(item_id)
        self.revision(item, draft.revision)
        if draft.sku != item.sku:
            raise InvalidOperation("SKU cannot change after creation")
        if draft.currency != item.currency or draft.unit != item.unit:
            raise InvalidOperation("Unit and currency cannot change after creation")
        if draft.preferred_supplier_id is not None:
            supplier = self.supplier(draft.preferred_supplier_id)
            if not supplier.active or supplier.currency != item.currency:
                raise InvalidOperation("Preferred supplier is not eligible")
        updated = Item.model_validate(
            {
                **item.model_dump(),
                **draft.model_dump(exclude={"revision"}),
            }
        )
        updated.standard_cost = money(updated.standard_cost, updated.currency)
        self.repo.save("op_item", updated, draft.revision)
        self.audit("inventory.item.revised", "op_item", item.id)
        return updated

    def stock_id(self, item_id: str, location_id: str) -> str:
        raw = f"{self.actor.tenant_id}:stock:{item_id}:{location_id}"
        return hashlib.sha256(raw.encode()).hexdigest()

    def stock(self, item_id: str, location_id: str) -> StockBalance:
        self.item(item_id)
        self.location(location_id)
        stock_id = self.stock_id(item_id, location_id)
        existing = self.repo.maybe("op_stock", stock_id, StockBalance)
        if existing is not None:
            return existing
        balance = self.make(
            StockBalance,
            item_id=item_id,
            location_id=location_id,
        )
        balance.id = stock_id
        return balance

    def change_stock(
        self,
        item_id: str,
        location_id: str,
        quantity: int,
        reserved_delta: int,
        moving_delta: int,
        reason: Literal[
            "receipt",
            "supplier_return",
            "adjustment",
            "reserve",
            "release",
            "consume",
            "transfer_hold",
            "transfer_release",
            "transfer_out",
            "transfer_in",
            "count",
        ],
        reference_id: str,
        on: date,
        note: str = "",
    ) -> StockMovement:
        balance = self.stock(item_id, location_id)
        existing = self.repo.maybe("op_stock", balance.id, StockBalance)
        on_hand = balance.on_hand + quantity
        reserved = balance.reserved + reserved_delta
        moving = balance.moving + moving_delta
        if min(on_hand, reserved, moving) < 0:
            raise InvalidOperation("Stock movement would produce a negative balance")
        if reserved + moving > on_hand:
            raise InvalidOperation("Stock movement exceeds unallocated stock")
        if max(on_hand, reserved, moving) > 1000000000:
            raise InvalidOperation("Stock balance exceeds permitted limits")
        revised = StockBalance.model_validate(
            {
                **balance.model_dump(),
                "on_hand": on_hand,
                "reserved": reserved,
                "moving": moving,
                "last_movement_at": moment(),
            }
        )
        if existing is None:
            self.repo.create("op_stock", revised)
        else:
            self.repo.save("op_stock", revised, balance.revision)
        movement = self.make(
            StockMovement,
            item_id=item_id,
            location_id=location_id,
            quantity=quantity,
            reserved_delta=reserved_delta,
            moving_delta=moving_delta,
            resulting_on_hand=on_hand,
            resulting_reserved=reserved,
            resulting_moving=moving,
            reason=reason,
            reference_id=reference_id,
            actor_id=self.actor.id,
            occurred_on=on.isoformat(),
            note=note,
        )
        return self.repo.create("op_movement", movement)

    @mutation("admin", "agent")
    def create_order(self, draft: OrderDraft) -> PurchaseOrder:
        payload = json_data(draft)
        previous = self.previous("order", draft.key, payload)
        if previous is not None:
            return self.order(previous.resource_id)
        supplier = self.supplier(draft.supplier_id)
        if not supplier.active:
            raise InvalidOperation("Supplier is inactive")
        location = self.active_location(draft.location_id)
        if not location.accepts_receipts:
            raise InvalidOperation("Location does not accept receipts")
        today = moment().date()
        if not today <= draft.expected_on <= today + timedelta(days=366):
            raise InvalidOperation("Expected receipt must be within the next year")
        lines: list[OrderLine] = []
        for line in draft.lines:
            item = self.active_item(line.item_id)
            if item.currency != supplier.currency:
                raise InvalidOperation("Order item currency differs from supplier currency")
            unit_cost = money(line.unit_cost, supplier.currency)
            lines.append(
                OrderLine(
                    item_id=item.id,
                    sku=item.sku,
                    name=item.name,
                    quantity=line.quantity,
                    unit_cost=unit_cost,
                    amount=money(unit_cost * line.quantity, supplier.currency),
                )
            )
        total = money(
            sum((line.amount for line in lines), Decimal("0")),
            supplier.currency,
        )
        order = PurchaseOrder.model_validate(
            {
                **self.identity(),
                "supplier_id": supplier.id,
                "location_id": location.id,
                "currency": supplier.currency,
                "expected_on": draft.expected_on,
                "lines": [line.model_dump() for line in lines],
                "total": total,
                "notes": draft.notes,
            }
        )
        self.repo.create("op_order", order)
        self.remember("order", draft.key, payload, "op_order", order.id)
        self.audit("inventory.order.created", "op_order", order.id)
        return order

    @mutation("admin", "agent")
    def approve_order(self, order_id: str, expected: int) -> PurchaseOrder:
        order = self.order(order_id)
        self.revision(order, expected)
        if order.status != "draft":
            raise InvalidOperation("Only draft orders can be approved")
        if order.total > self.configuration().approval_threshold:
            require_role(self.actor, "admin")
        if not self.supplier(order.supplier_id).active:
            raise InvalidOperation("Supplier is inactive")
        self.active_location(order.location_id)
        for line in order.lines:
            self.active_item(line.item_id)
        order.status = "approved"
        order.approved_by = self.actor.id
        order.approved_at = moment()
        self.repo.save("op_order", order, expected)
        self.audit("inventory.order.approved", "op_order", order.id)
        return order

    @mutation("admin")
    def cancel_order(self, order_id: str, expected: int, reason: str) -> PurchaseOrder:
        order = self.order(order_id)
        self.revision(order, expected)
        if order.status not in {"draft", "approved"}:
            raise InvalidOperation("Only unreceived orders can be cancelled")
        if not reason.strip() or len(reason) > 2000:
            raise InvalidOperation("A bounded reason is required")
        if any(line.received for line in order.lines):
            raise InvalidOperation("Received stock prevents cancellation")
        order.status = "cancelled"
        order.closed_reason = reason
        self.repo.save("op_order", order, expected)
        self.audit(
            "inventory.order.cancelled",
            "op_order",
            order.id,
            reason=reason,
        )
        return order

    @mutation("admin", "agent")
    def receive(self, order_id: str, draft: ReceiptDraft) -> Receipt:
        payload = {"order_id": order_id, **json_data(draft)}
        previous = self.previous("receipt", draft.key, payload)
        if previous is not None:
            return self.repo.get("op_receipt", previous.resource_id, Receipt)
        order = self.order(order_id)
        self.revision(order, draft.revision)
        if order.status not in {"approved", "partial"}:
            raise InvalidOperation("Order is not open for receiving")
        self.movement_date(draft.received_on)
        if order.approved_at is not None and draft.received_on < order.approved_at.date():
            raise InvalidOperation("Receipt cannot precede order approval")
        location = self.active_location(order.location_id)
        if not location.accepts_receipts:
            raise InvalidOperation("Location does not accept receipts")
        by_item = {line.item_id: line for line in order.lines}
        for received in draft.lines:
            line = by_item.get(received.item_id)
            if line is None:
                raise InvalidOperation("Receipt contains an item absent from the order")
            if received.quantity > line.quantity - line.received:
                raise InvalidOperation("Receipt exceeds outstanding ordered quantity")
            self.active_item(received.item_id)
        receipt = Receipt.model_validate(
            {
                **self.identity(),
                "order_id": order.id,
                "location_id": order.location_id,
                "supplier_id": order.supplier_id,
                "received_on": draft.received_on,
                "reference": draft.reference,
                "lines": [line.model_dump() for line in draft.lines],
                "received_by": self.actor.id,
            }
        )
        self.repo.create("op_receipt", receipt)
        for received in draft.lines:
            self.change_stock(
                received.item_id,
                order.location_id,
                received.quantity,
                0,
                0,
                "receipt",
                receipt.id,
                draft.received_on,
                draft.reference,
            )
            by_item[received.item_id].received += received.quantity
        order.status = (
            "received"
            if all(line.received == line.quantity for line in order.lines)
            else "partial"
        )
        self.repo.save("op_order", order, draft.revision)
        self.remember("receipt", draft.key, payload, "op_receipt", receipt.id)
        self.audit(
            "inventory.order.received",
            "op_order",
            order.id,
            receipt_id=receipt.id,
        )
        return receipt

    @mutation("admin")
    def close_order(self, order_id: str, expected: int, reason: str) -> PurchaseOrder:
        order = self.order(order_id)
        self.revision(order, expected)
        if order.status not in {"partial", "received"}:
            raise InvalidOperation("Only received orders can be closed")
        if not reason.strip() or len(reason) > 2000:
            raise InvalidOperation("A bounded closing reason is required")
        order.status = "closed"
        order.closed_reason = reason
        self.repo.save("op_order", order, expected)
        self.audit(
            "inventory.order.closed",
            "op_order",
            order.id,
            reason=reason,
        )
        return order

    @mutation("admin")
    def return_to_supplier(self, order_id: str, draft: ReturnDraft) -> PurchaseOrder:
        payload = {"order_id": order_id, **json_data(draft)}
        previous = self.previous("supplier_return", draft.key, payload)
        if previous is not None:
            return self.order(previous.resource_id)
        order = self.order(order_id)
        self.revision(order, draft.revision)
        if order.status not in {"partial", "received", "closed"}:
            raise InvalidOperation("Order has no received stock to return")
        self.movement_date(draft.returned_on)
        selected = next(
            (line for line in order.lines if line.item_id == draft.item_id),
            None,
        )
        if selected is None or draft.quantity > selected.received - selected.returned:
            raise InvalidOperation("Return exceeds unreturned received quantity")
        receipts = self.repo.related(
            "op_receipt",
            Receipt,
            "order_id",
            order.id,
        )
        if any(receipt.received_on > draft.returned_on for receipt in receipts):
            raise InvalidOperation("Return date cannot precede receipts")
        self.change_stock(
            draft.item_id,
            order.location_id,
            -draft.quantity,
            0,
            0,
            "supplier_return",
            order.id,
            draft.returned_on,
            draft.reason,
        )
        selected.returned += draft.quantity
        self.repo.save("op_order", order, draft.revision)
        self.remember(
            "supplier_return",
            draft.key,
            payload,
            "op_order",
            order.id,
        )
        self.audit(
            "inventory.supplier.returned",
            "op_order",
            order.id,
            item_id=draft.item_id,
            quantity=draft.quantity,
        )
        return order

    @mutation("admin")
    def adjust(self, draft: AdjustmentInput) -> StockMovement:
        payload = json_data(draft)
        previous = self.previous("stock_adjust", draft.key, payload)
        if previous is not None:
            return self.repo.get("op_movement", previous.resource_id, StockMovement)
        self.active_item(draft.item_id)
        self.active_location(draft.location_id)
        self.movement_date(draft.occurred_on)
        movement = self.change_stock(
            draft.item_id,
            draft.location_id,
            draft.quantity,
            0,
            0,
            "adjustment",
            self.command_id("stock_adjust", draft.key),
            draft.occurred_on,
            draft.reason,
        )
        self.remember(
            "stock_adjust",
            draft.key,
            payload,
            "op_movement",
            movement.id,
        )
        self.audit(
            "inventory.stock.adjusted",
            "op_movement",
            movement.id,
            quantity=draft.quantity,
            reason=draft.reason,
        )
        return movement

    @mutation("admin", "agent")
    def reserve(self, draft: ReservationDraft) -> Reservation:
        payload = json_data(draft)
        previous = self.previous("reserve", draft.key, payload)
        if previous is not None:
            return self.reservation(previous.resource_id)
        self.active_item(draft.item_id)
        self.active_location(draft.location_id)
        now = moment()
        maximum_days = self.configuration().maximum_reservation_days
        if not now < draft.expires_at <= now + timedelta(days=maximum_days):
            raise InvalidOperation("Reservation expiration exceeds the configured duration")
        reservation = self.make(
            Reservation,
            item_id=draft.item_id,
            location_id=draft.location_id,
            quantity=draft.quantity,
            reference=draft.reference,
            expires_at=draft.expires_at.isoformat(),
            owner_id=self.actor.id,
        )
        self.repo.create("op_reservation", reservation)
        self.change_stock(
            draft.item_id,
            draft.location_id,
            0,
            draft.quantity,
            0,
            "reserve",
            reservation.id,
            now.date(),
        )
        self.remember(
            "reserve",
            draft.key,
            payload,
            "op_reservation",
            reservation.id,
        )
        self.audit(
            "inventory.stock.reserved",
            "op_reservation",
            reservation.id,
            quantity=draft.quantity,
        )
        return reservation

    def active_reservation(self, reservation_id: str, expected: int) -> Reservation:
        reservation = self.reservation(reservation_id)
        self.revision(reservation, expected)
        if reservation.status != "active":
            raise InvalidOperation("Reservation is not active")
        if self.actor.role != "admin" and reservation.owner_id != self.actor.id:
            from app.core.domain import AccessDenied

            raise AccessDenied("Reservation belongs to another operator")
        return reservation

    @mutation("admin", "agent")
    def consume(self, reservation_id: str, draft: AllocationInput) -> Reservation:
        payload = {"reservation_id": reservation_id, **json_data(draft)}
        previous = self.previous("consume", draft.key, payload)
        if previous is not None:
            return self.reservation(previous.resource_id)
        reservation = self.active_reservation(reservation_id, draft.revision)
        if reservation.expires_at <= moment():
            raise InvalidOperation("Reservation has expired")
        available = reservation.quantity - reservation.consumed - reservation.released
        if draft.quantity > available:
            raise InvalidOperation("Consumption exceeds reservation balance")
        self.change_stock(
            reservation.item_id,
            reservation.location_id,
            -draft.quantity,
            -draft.quantity,
            0,
            "consume",
            reservation.id,
            moment().date(),
            draft.note,
        )
        reservation.consumed += draft.quantity
        if reservation.consumed + reservation.released == reservation.quantity:
            reservation.status = "consumed"
        self.repo.save("op_reservation", reservation, draft.revision)
        self.remember(
            "consume",
            draft.key,
            payload,
            "op_reservation",
            reservation.id,
        )
        self.audit(
            "inventory.stock.consumed",
            "op_reservation",
            reservation.id,
            quantity=draft.quantity,
        )
        return reservation

    @mutation("admin", "agent")
    def release(self, reservation_id: str, draft: AllocationInput) -> Reservation:
        payload = {"reservation_id": reservation_id, **json_data(draft)}
        previous = self.previous("release", draft.key, payload)
        if previous is not None:
            return self.reservation(previous.resource_id)
        reservation = self.active_reservation(reservation_id, draft.revision)
        available = reservation.quantity - reservation.consumed - reservation.released
        if draft.quantity > available:
            raise InvalidOperation("Release exceeds reservation balance")
        self.change_stock(
            reservation.item_id,
            reservation.location_id,
            0,
            -draft.quantity,
            0,
            "release",
            reservation.id,
            moment().date(),
            draft.note,
        )
        reservation.released += draft.quantity
        if reservation.released + reservation.consumed == reservation.quantity:
            reservation.status = "released"
        self.repo.save("op_reservation", reservation, draft.revision)
        self.remember(
            "release",
            draft.key,
            payload,
            "op_reservation",
            reservation.id,
        )
        self.audit(
            "inventory.stock.released",
            "op_reservation",
            reservation.id,
            quantity=draft.quantity,
        )
        return reservation

    @mutation("admin")
    def expire_reservations(
        self,
        at: datetime | None = None,
        limit: int = 100,
    ) -> dict[str, JsonValue]:
        if not 1 <= limit <= 100:
            raise InvalidOperation("Processing limit must be between one and one hundred")
        observed = moment(at)
        if observed > moment() + timedelta(minutes=5):
            raise InvalidOperation("Cannot expire future reservations")
        due = [
            reservation
            for reservation in self.repo.scan("op_reservation", Reservation)
            if reservation.status == "active" and reservation.expires_at <= observed
        ]
        due.sort(key=lambda reservation: (reservation.expires_at, reservation.id))
        processed: list[JsonValue] = []
        for reservation in due[:limit]:
            expected = reservation.revision
            available = reservation.quantity - reservation.consumed - reservation.released
            self.change_stock(
                reservation.item_id,
                reservation.location_id,
                0,
                -available,
                0,
                "release",
                reservation.id,
                observed.date(),
                "Reservation expired",
            )
            reservation.released += available
            reservation.status = "expired"
            self.repo.save("op_reservation", reservation, expected)
            self.audit(
                "inventory.reservation.expired",
                "op_reservation",
                reservation.id,
            )
            processed.append(reservation.id)
        return {
            "expired": processed,
            "remaining": max(len(due) - limit, 0),
        }

    @mutation("admin", "agent")
    def prepare_transfer(self, draft: TransferDraft) -> Transfer:
        payload = json_data(draft)
        previous = self.previous("transfer", draft.key, payload)
        if previous is not None:
            return self.transfer(previous.resource_id)
        self.active_item(draft.item_id)
        self.active_location(draft.from_location_id)
        destination = self.active_location(draft.to_location_id)
        if not destination.accepts_receipts:
            raise InvalidOperation("Destination does not accept stock")
        transfer = Transfer.model_validate(
            {
                **self.identity(),
                **draft.model_dump(exclude={"key"}),
                "prepared_by": self.actor.id,
            }
        )
        self.repo.create("op_transfer", transfer)
        self.change_stock(
            transfer.item_id,
            transfer.from_location_id,
            0,
            0,
            transfer.quantity,
            "transfer_hold",
            transfer.id,
            moment().date(),
        )
        self.remember(
            "transfer",
            draft.key,
            payload,
            "op_transfer",
            transfer.id,
        )
        self.audit("inventory.transfer.prepared", "op_transfer", transfer.id)
        return transfer

    @mutation("admin", "agent")
    def ship_transfer(self, transfer_id: str, expected: int) -> Transfer:
        transfer = self.transfer(transfer_id)
        self.revision(transfer, expected)
        if transfer.status != "prepared":
            raise InvalidOperation("Transfer is not prepared")
        self.change_stock(
            transfer.item_id,
            transfer.from_location_id,
            -transfer.quantity,
            0,
            -transfer.quantity,
            "transfer_out",
            transfer.id,
            moment().date(),
        )
        transfer.status = "shipped"
        transfer.shipped_at = moment()
        self.repo.save("op_transfer", transfer, expected)
        self.audit("inventory.transfer.shipped", "op_transfer", transfer.id)
        return transfer

    @mutation("admin", "agent")
    def receive_transfer(self, transfer_id: str, expected: int) -> Transfer:
        transfer = self.transfer(transfer_id)
        self.revision(transfer, expected)
        if transfer.status != "shipped":
            raise InvalidOperation("Transfer has not shipped")
        destination = self.active_location(transfer.to_location_id)
        if not destination.accepts_receipts:
            raise InvalidOperation("Destination does not accept stock")
        self.change_stock(
            transfer.item_id,
            transfer.to_location_id,
            transfer.quantity,
            0,
            0,
            "transfer_in",
            transfer.id,
            moment().date(),
        )
        transfer.status = "received"
        transfer.received_at = moment()
        self.repo.save("op_transfer", transfer, expected)
        self.audit("inventory.transfer.received", "op_transfer", transfer.id)
        return transfer

    @mutation("admin")
    def cancel_transfer(self, transfer_id: str, expected: int) -> Transfer:
        transfer = self.transfer(transfer_id)
        self.revision(transfer, expected)
        if transfer.status != "prepared":
            raise InvalidOperation("Only prepared transfers can be cancelled")
        self.change_stock(
            transfer.item_id,
            transfer.from_location_id,
            0,
            0,
            -transfer.quantity,
            "transfer_release",
            transfer.id,
            moment().date(),
        )
        transfer.status = "cancelled"
        self.repo.save("op_transfer", transfer, expected)
        self.audit("inventory.transfer.cancelled", "op_transfer", transfer.id)
        return transfer

    @mutation("admin", "agent")
    def record_count(self, draft: CountDraft) -> StockCount:
        self.active_location(draft.location_id)
        self.movement_date(draft.counted_on)
        observations: list[CountObservation] = []
        for line in draft.lines:
            self.active_item(line.item_id)
            stock = self.stock(line.item_id, draft.location_id)
            if stock.reserved + stock.moving > line.counted:
                raise InvalidOperation("Count is below committed stock; resolve allocations first")
            observations.append(
                CountObservation(
                    item_id=line.item_id,
                    expected=stock.on_hand,
                    counted=line.counted,
                    stock_revision=stock.revision,
                )
            )
        count = StockCount.model_validate(
            {
                **self.identity(),
                "location_id": draft.location_id,
                "counted_on": draft.counted_on,
                "lines": [line.model_dump() for line in observations],
                "note": draft.note,
                "counted_by": self.actor.id,
            }
        )
        self.repo.create("op_count", count)
        self.audit("inventory.count.recorded", "op_count", count.id)
        return count

    @mutation("admin")
    def approve_count(self, count_id: str, expected: int) -> StockCount:
        count = self.repo.get("op_count", count_id, StockCount)
        self.revision(count, expected)
        if count.status != "pending":
            raise InvalidOperation("Count has already been reviewed")
        if (
            self.configuration().require_count_second_reviewer
            and count.counted_by == self.actor.id
        ):
            raise InvalidOperation("A different administrator must approve this count")
        for line in count.lines:
            stock = self.stock(line.item_id, count.location_id)
            if stock.revision != line.stock_revision or stock.on_hand != line.expected:
                raise InvalidOperation("Stock changed after counting; record a fresh count")
            delta = line.counted - line.expected
            if delta:
                self.change_stock(
                    line.item_id,
                    count.location_id,
                    delta,
                    0,
                    0,
                    "count",
                    count.id,
                    count.counted_on,
                    count.note,
                )
        count.status = "approved"
        count.approved_at = moment()
        count.approved_by = self.actor.id
        self.repo.save("op_count", count, expected)
        self.audit("inventory.count.approved", "op_count", count.id)
        return count

    @mutation("admin")
    def reject_count(self, count_id: str, expected: int, reason: str) -> StockCount:
        count = self.repo.get("op_count", count_id, StockCount)
        self.revision(count, expected)
        if count.status != "pending":
            raise InvalidOperation("Count has already been reviewed")
        if not reason.strip() or len(reason) > 2000:
            raise InvalidOperation("A bounded reason is required")
        count.status = "rejected"
        self.repo.save("op_count", count, expected)
        self.audit(
            "inventory.count.rejected",
            "op_count",
            count.id,
            reason=reason,
        )
        return count

    @mutation("admin")
    def archive_item(self, item_id: str, expected: int) -> Item:
        item = self.item(item_id)
        self.revision(item, expected)
        balances = self.repo.related(
            "op_stock",
            StockBalance,
            "item_id",
            item.id,
        )
        if any(balance.on_hand or balance.reserved or balance.moving for balance in balances):
            raise InvalidOperation("Item still has stock or allocations")
        orders = self.repo.scan("op_order", PurchaseOrder)
        if any(
            order.status in {"draft", "approved", "partial"}
            and any(line.item_id == item.id for line in order.lines)
            for order in orders
        ):
            raise InvalidOperation("Item has open purchase commitments")
        transfers = self.repo.related(
            "op_transfer",
            Transfer,
            "item_id",
            item.id,
        )
        if any(transfer.status in {"prepared", "shipped"} for transfer in transfers):
            raise InvalidOperation("Item has an open transfer")
        item.active = False
        self.repo.save("op_item", item, expected)
        self.audit("inventory.item.archived", "op_item", item.id)
        return item

    def stock_card(self, item_id: str, location_id: str) -> dict[str, JsonValue]:
        item = self.item(item_id)
        location = self.location(location_id)
        balance = self.stock(item.id, location.id)
        movements = [
            movement
            for movement in self.repo.related(
                "op_movement",
                StockMovement,
                "item_id",
                item.id,
            )
            if movement.location_id == location.id
        ]
        movements.sort(key=lambda movement: (movement.created_at, movement.id))
        calculated_on_hand = sum(movement.quantity for movement in movements)
        calculated_reserved = sum(movement.reserved_delta for movement in movements)
        calculated_moving = sum(movement.moving_delta for movement in movements)
        return {
            "item_id": item.id,
            "location_id": location.id,
            "on_hand": balance.on_hand,
            "reserved": balance.reserved,
            "moving": balance.moving,
            "available": balance.on_hand - balance.reserved - balance.moving,
            "reconciled": (
                calculated_on_hand == balance.on_hand
                and calculated_reserved == balance.reserved
                and calculated_moving == balance.moving
            ),
            "movements": [json_data(movement) for movement in movements],
        }

    def valuation(self, currency: Currency) -> dict[str, JsonValue]:
        items = {
            item.id: item
            for item in self.repo.scan("op_item", Item)
            if item.currency == currency
        }
        balances = self.repo.scan("op_stock", StockBalance)
        rows: list[JsonValue] = []
        total = Decimal("0")
        for balance in balances:
            item = items.get(balance.item_id)
            if item is None:
                continue
            value = money(item.standard_cost * balance.on_hand, currency)
            total += value
            rows.append(
                {
                    "item_id": item.id,
                    "sku": item.sku,
                    "location_id": balance.location_id,
                    "quantity": balance.on_hand,
                    "standard_cost": str(item.standard_cost),
                    "value": str(value),
                }
            )
        on_hand_value = total
        in_transit: list[JsonValue] = []
        for transfer in self.repo.scan("op_transfer", Transfer):
            if transfer.status != "shipped":
                continue
            item = items.get(transfer.item_id)
            if item is None:
                continue
            value = money(item.standard_cost * transfer.quantity, currency)
            total += value
            in_transit.append(
                {
                    "transfer_id": transfer.id,
                    "item_id": item.id,
                    "quantity": transfer.quantity,
                    "from_location_id": transfer.from_location_id,
                    "to_location_id": transfer.to_location_id,
                    "value": str(value),
                }
            )
        return {
            "currency": currency,
            "method": "standard_cost",
            "rows": rows,
            "in_transit": in_transit,
            "on_hand_value": str(money(on_hand_value, currency)),
            "in_transit_value": str(money(total - on_hand_value, currency)),
            "total": str(money(total, currency)),
        }

    def reorder_suggestions(self, location_id: str) -> dict[str, JsonValue]:
        self.active_location(location_id)
        review_end = moment().date() + timedelta(
            days=self.configuration().reorder_review_days
        )
        items = [
            item
            for item in self.repo.scan("op_item", Item)
            if item.active
        ]
        orders = [
            order
            for order in self.repo.scan("op_order", PurchaseOrder)
            if order.location_id == location_id
            and order.status in {"approved", "partial"}
            and order.expected_on <= review_end
        ]
        incoming: dict[str, int] = {}
        for order in orders:
            for line in order.lines:
                incoming[line.item_id] = (
                    incoming.get(line.item_id, 0) + line.quantity - line.received
                )
        suggestions: list[JsonValue] = []
        for item in items:
            balance = self.stock(item.id, location_id)
            available = balance.on_hand - balance.reserved - balance.moving
            on_order = incoming.get(item.id, 0)
            projected = available + on_order
            if projected > item.reorder_point:
                continue
            needed = item.reorder_point - projected + 1
            packs = (needed + item.reorder_quantity - 1) // item.reorder_quantity
            quantity = packs * item.reorder_quantity
            suggestions.append(
                {
                    "item_id": item.id,
                    "sku": item.sku,
                    "available": available,
                    "on_order": on_order,
                    "reorder_point": item.reorder_point,
                    "suggested_quantity": quantity,
                    "supplier_id": item.preferred_supplier_id,
                    "currency": item.currency,
                    "estimated_cost": str(
                        money(item.standard_cost * quantity, item.currency)
                    ),
                }
            )
        return {
            "location_id": location_id,
            "suggestions": suggestions,
        }

    def order_summary(self, order_id: str) -> dict[str, JsonValue]:
        order = self.order(order_id)
        receipts = self.repo.related(
            "op_receipt",
            Receipt,
            "order_id",
            order.id,
        )
        outstanding = sum(line.quantity - line.received for line in order.lines)
        received_value = money(
            sum(
                (line.unit_cost * (line.received - line.returned) for line in order.lines),
                Decimal("0"),
            ),
            order.currency,
        )
        today = moment().date()
        return {
            "order": json_data(order),
            "receipts": [json_data(receipt) for receipt in receipts],
            "outstanding_quantity": outstanding,
            "received_value": str(received_value),
            "overdue_days": (
                max((today - order.expected_on).days, 0)
                if outstanding and order.status in {"approved", "partial"}
                else 0
            ),
        }
