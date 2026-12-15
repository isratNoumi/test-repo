from __future__ import annotations

import csv
import io
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import select

from app.core.datastore import Record, RecordStore
from app.core.domain import AccessDenied, Actor, InvalidOperation, utc_now
from app.core.paths import write_document
from app.core.formatting import csv_value


class DeskService:
    transitions = {
        "open": {"pending", "resolved"},
        "pending": {"open", "resolved"},
        "resolved": {"open", "closed"},
        "closed": {"open"},
    }

    def __init__(self, session, actor: Actor):
        self.session = session
        self.actor = actor
        self.store = RecordStore(session)

    def _create(self, kind, payload):
        return self.store.create(self.actor.tenant_id, kind, payload)

    def _get(self, kind, identifier):
        return self.store.get(self.actor.tenant_id, kind, identifier)

    def _update(self, kind, identifier, payload):
        return self.store.update(self.actor.tenant_id, kind, identifier, payload)

    def _all(self, kind):
        offset = 0
        while True:
            page = self.store.list(self.actor.tenant_id, kind, offset, 100)
            yield from page.items
            offset += len(page.items)
            if offset >= page.total:
                break

    def _editor(self):
        if self.actor.role not in {"admin", "agent"}:
            raise AccessDenied("An agent role is required")

    def audit(self, action, resource_id, details=None):
        return self._create(
            "audit",
            {
                "action": action,
                "resource_id": resource_id,
                "actor_id": self.actor.id,
                "created_at": utc_now().isoformat(),
                "details": details or {},
            },
        )

    def create_ticket(self, draft):
        self._editor()
        if draft.get("contact_id"):
            self._get("contact", draft["contact_id"])
        if draft.get("project_id"):
            project = self._get("project", draft["project_id"])
            if project["archived"]:
                raise InvalidOperation("Archived projects cannot receive tickets")
        ticket = self._create(
            "ticket",
            {
                **draft,
                "status": "open",
                "assigned_to": None,
                "created_by": self.actor.id,
                "created_at": utc_now().isoformat(),
                "updated_at": utc_now().isoformat(),
                "revision": 1,
            },
        )
        self.audit("ticket.created", ticket["id"])
        for rule in self._all("rule"):
            if rule["enabled"] and rule["priority"] == ticket["priority"]:
                tags = list(dict.fromkeys([*ticket.get("tags", []), rule["tag"]]))
                ticket = self._update("ticket", ticket["id"], {"tags": tags})
        return ticket

    def ticket(self, identifier):
        ticket = self._get("ticket", identifier)
        ticket["comments"] = [
            comment
            for comment in self._all("comment")
            if comment["ticket_id"] == identifier
            and (not comment["internal"] or self.actor.role in {"admin", "agent"})
        ]
        return ticket

    def tickets(self, status=None, priority=None, tag=None, offset=0, limit=25):
        if not 1 <= limit <= 100 or offset < 0:
            raise InvalidOperation("Pagination outside permitted range")
        rows = [
            row
            for row in self._all("ticket")
            if (not status or row["status"] == status)
            and (not priority or row["priority"] == priority)
            and (not tag or tag in row.get("tags", []))
        ]
        rows.sort(key=lambda row: (row["created_at"], row["id"]), reverse=True)
        return {"items": rows[offset : offset + limit], "total": len(rows)}

    def transition(self, identifier, status, reason=""):
        self._editor()
        ticket = self._get("ticket", identifier)
        if status not in self.transitions[ticket["status"]]:
            raise InvalidOperation(f"Cannot move from {ticket['status']} to {status}")
        if status == "closed" and not reason.strip():
            raise InvalidOperation("Closing a ticket requires a reason")
        updated = self._update(
            "ticket",
            identifier,
            {
                "status": status,
                "revision": ticket["revision"] + 1,
                "updated_at": utc_now().isoformat(),
            },
        )
        self.audit("ticket.status_changed", identifier, {"from": ticket["status"], "to": status})
        if reason:
            self.comment(identifier, reason, True)
        return updated

    def assign(self, identifier, user_id):
        self._editor()
        ticket = self._get("ticket", identifier)
        if user_id:
            user = self._get("user", user_id)
            if user["role"] not in {"admin", "agent"}:
                raise InvalidOperation("Ticket owners must be agents")
        if ticket["status"] == "closed":
            raise InvalidOperation("Reopen a ticket before assigning it")
        result = self._update("ticket", identifier, {"assigned_to": user_id})
        self.audit("ticket.assigned", identifier, {"user_id": user_id})
        return result

    def comment(self, identifier, body, internal=False):
        self._get("ticket", identifier)
        if internal:
            self._editor()
        text = body.strip()
        if not text or len(text) > 12000:
            raise InvalidOperation("Comment length outside permitted range")
        result = self._create(
            "comment",
            {
                "ticket_id": identifier,
                "body": text,
                "internal": internal,
                "author_id": self.actor.id,
                "created_at": utc_now().isoformat(),
            },
        )
        self.audit("ticket.commented", identifier, {"comment_id": result["id"]})
        return result

    def create_project(self, draft):
        self._editor()
        result = self._create(
            "project", {**draft, "archived": False, "created_at": utc_now().isoformat()}
        )
        self.audit("project.created", result["id"])
        return result

    def project_summary(self, identifier):
        project = self._get("project", identifier)
        tickets = [row for row in self._all("ticket") if row.get("project_id") == identifier]
        counts = {status: 0 for status in self.transitions}
        for ticket in tickets:
            counts[ticket["status"]] += 1
        return {**project, "ticket_count": len(tickets), "status_counts": counts}

    def archive_project(self, identifier):
        self._editor()
        active = [
            row
            for row in self._all("ticket")
            if row.get("project_id") == identifier and row["status"] in {"open", "pending"}
        ]
        if active:
            raise InvalidOperation("Resolve project tickets before archiving")
        result = self._update("project", identifier, {"archived": True})
        self.audit("project.archived", identifier)
        return result

    def create_contact(self, draft):
        self._editor()
        email = draft["email"].strip().lower()
        if "@" not in email:
            raise InvalidOperation("Email address is not valid")
        if any(row["email"] == email for row in self._all("contact")):
            raise InvalidOperation("A contact already uses this email")
        result = self._create("contact", {**draft, "email": email, "created_by": self.actor.id})
        self.audit("contact.created", result["id"])
        return result

    def contact_history(self, identifier):
        contact = self._get("contact", identifier)
        return {
            "contact": contact,
            "tickets": [row for row in self._all("ticket") if row.get("contact_id") == identifier],
            "invoices": [row for row in self._all("invoice") if row["contact_id"] == identifier],
        }

    def delete_contact(self, identifier):
        self._editor()
        history = self.contact_history(identifier)
        if history["tickets"] or history["invoices"]:
            raise InvalidOperation("Contacts with history cannot be deleted")
        self.store.delete(self.actor.tenant_id, "contact", identifier)
        self.audit("contact.deleted", identifier)

    def create_article(self, draft):
        self._editor()
        return self._create(
            "article",
            {
                **draft,
                "published": False,
                "author_id": self.actor.id,
                "revision": 1,
                "updated_at": utc_now().isoformat(),
            },
        )

    def publish_article(self, identifier):
        self._editor()
        article = self._get("article", identifier)
        if len(article["body"].strip()) < 20:
            raise InvalidOperation("Articles need at least twenty characters")
        result = self._update("article", identifier, {"published": True})
        self.audit("article.published", identifier)
        return result

    def revise_article(self, identifier, draft):
        self._editor()
        article = self._get("article", identifier)
        self._create(
            "article_revision",
            {
                "article_id": identifier,
                "revision": article["revision"],
                "title": article["title"],
                "body": article["body"],
            },
        )
        return self._update(
            "article",
            identifier,
            {
                **draft,
                "revision": article["revision"] + 1,
                "published": False,
                "updated_at": utc_now().isoformat(),
            },
        )

    def articles(self, query="", category=None):
        needle = query.lower()
        return [
            row
            for row in self._all("article")
            if row["published"]
            and (not category or row["category"] == category)
            and (needle in row["title"].lower() or needle in row["body"].lower())
        ]

    def create_invoice(self, draft):
        self._editor()
        self._get("contact", draft["contact_id"])
        items = []
        total = Decimal("0")
        for item in draft["items"]:
            price = Decimal(str(item["unit_price"])).quantize(Decimal(".01"), ROUND_HALF_UP)
            if item["quantity"] < 1 or price < 0:
                raise InvalidOperation("Invoice items need positive quantities and prices")
            subtotal = price * item["quantity"]
            total += subtotal
            items.append(
                {**item, "unit_price": str(price), "subtotal": str(subtotal.quantize(Decimal(".01")))}
            )
        if not items:
            raise InvalidOperation("An invoice needs at least one item")
        result = self._create(
            "invoice",
            {
                **draft,
                "items": items,
                "total": str(total.quantize(Decimal(".01"))),
                "paid": "0.00",
                "status": "draft",
                "created_at": utc_now().isoformat(),
            },
        )
        self.audit("invoice.created", result["id"])
        return result

    def issue_invoice(self, identifier):
        self._editor()
        invoice = self._get("invoice", identifier)
        if invoice["status"] != "draft":
            raise InvalidOperation("Only draft invoices can be issued")
        result = self._update("invoice", identifier, {"status": "issued"})
        self.audit("invoice.issued", identifier)
        return result

    def record_payment(self, identifier, amount, reference):
        self._editor()
        invoice = self._get("invoice", identifier)
        if invoice["status"] not in {"issued", "partial"}:
            raise InvalidOperation("This invoice is not awaiting payment")
        if any(row["reference"] == reference for row in self._all("payment")):
            raise InvalidOperation("Payment reference already received")
        value = Decimal(str(amount))
        outstanding = Decimal(invoice["total"]) - Decimal(invoice["paid"])
        if value <= 0 or value > outstanding:
            raise InvalidOperation("Payment exceeds outstanding balance")
        paid = Decimal(invoice["paid"]) + value
        payment = self._create(
            "payment",
            {
                "invoice_id": identifier,
                "amount": str(value.quantize(Decimal(".01"))),
                "reference": reference,
                "created_at": utc_now().isoformat(),
            },
        )
        self._update(
            "invoice",
            identifier,
            {"paid": str(paid.quantize(Decimal(".01"))), "status": "paid" if value == outstanding else "partial"},
        )
        self.audit("invoice.payment_received", identifier, {"payment_id": payment["id"]})
        return payment

    def void_invoice(self, identifier):
        self._editor()
        invoice = self._get("invoice", identifier)
        if Decimal(invoice["paid"]) > 0:
            raise InvalidOperation("Paid invoices cannot be voided")
        return self._update("invoice", identifier, {"status": "void"})

    def balance(self, contact_id):
        self._get("contact", contact_id)
        invoices = [
            row
            for row in self._all("invoice")
            if row["contact_id"] == contact_id and row["status"] not in {"draft", "void"}
        ]
        balances = {}
        for invoice in invoices:
            currency = invoice["currency"]
            balances[currency] = balances.get(currency, Decimal("0")) + (
                Decimal(invoice["total"]) - Decimal(invoice["paid"])
            )
        return {currency: str(value.quantize(Decimal(".01"))) for currency, value in balances.items()}

    def preferences(self):
        rows = [row for row in self._all("preference") if row["user_id"] == self.actor.id]
        return rows[0] if rows else {
            "timezone": "UTC", "language": "en", "digest": "daily", "compact_layout": False
        }

    def set_preferences(self, draft):
        from zoneinfo import ZoneInfo

        ZoneInfo(draft["timezone"])
        existing = self.preferences()
        payload = {**draft, "user_id": self.actor.id}
        if "id" in existing:
            return self._update("preference", existing["id"], payload)
        return self._create("preference", payload)

    def create_rule(self, draft):
        if not self.actor.is_admin:
            raise AccessDenied("Administrator role required")
        if any(row["name"] == draft["name"] for row in self._all("rule")):
            raise InvalidOperation("A rule already uses this name")
        return self._create("rule", draft)

    def dashboard(self):
        tickets = list(self._all("ticket"))
        invoices = list(self._all("invoice"))
        return {
            "tickets": {
                status: sum(row["status"] == status for row in tickets)
                for status in self.transitions
            },
            "assigned_to_me": sum(row["assigned_to"] == self.actor.id for row in tickets),
            "contacts": sum(1 for _ in self._all("contact")),
            "projects": sum(not row["archived"] for row in self._all("project")),
            "unpaid_invoices": sum(row["status"] in {"issued", "partial"} for row in invoices),
        }

    def export_tickets(self):
        output = io.StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(["Subject", "Status", "Priority", "Created"])
        for row in self._all("ticket"):
            subject = row["subject"]
            subject = csv_value(subject)
            writer.writerow([subject, row["status"], row["priority"], row["created_at"]])
        return output.getvalue()

    def save_document(self, name, content):
        self._editor()
        filename = write_document(self.actor.tenant_id, name, content)
        record = self._create(
            "document",
            {"name": filename, "characters": len(content), "created_by": self.actor.id},
        )
        self.audit("document.created", record["id"])
        return record

    def activity(self, resource_id=None):
        rows = [
            row for row in self._all("audit")
            if resource_id is None or row["resource_id"] == resource_id
        ]
        return sorted(rows, key=lambda row: row["created_at"], reverse=True)[:100]

    def search(self, query):
        needle = query.strip().lower()
        if not 2 <= len(needle) <= 100:
            raise InvalidOperation("Search terms need between 2 and 100 characters")
        matches = []
        for kind, field in (("ticket", "subject"), ("contact", "name"), ("project", "name")):
            for row in self._all(kind):
                if needle in row[field].lower():
                    matches.append({"kind": kind, "id": row["id"], "label": row[field]})
                    if len(matches) == 100:
                        return matches
        return matches
