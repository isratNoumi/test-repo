from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo

from app.core.domain import AccessDenied, InvalidOperation, utc_now
from app.core.paths import tenant_path
from app.core.services import DeskService


def money(value):
    return Decimal(str(value)).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)


def timestamp(value):
    result = datetime.fromisoformat(value)
    if result.tzinfo is None:
        result = result.replace(tzinfo=timezone.utc)
    return result


class WorkingCalendar:
    def __init__(self, policy):
        self.weekdays = set(policy["weekdays"])
        self.start_hour = policy["start_hour"]
        self.end_hour = policy["end_hour"]
        self.zone = ZoneInfo(policy["timezone"])

    def add_minutes(self, starting, minutes):
        cursor = starting.astimezone(self.zone)
        remaining = minutes
        while remaining:
            if cursor.weekday() not in self.weekdays:
                cursor = datetime.combine(cursor.date() + timedelta(days=1), time.min, self.zone)
                continue
            start = datetime.combine(cursor.date(), time(self.start_hour), self.zone)
            end_day = cursor.date() + timedelta(days=self.end_hour == 24)
            end = datetime.combine(end_day, time(self.end_hour % 24), self.zone)
            if cursor < start:
                cursor = start
            if cursor >= end:
                cursor = datetime.combine(cursor.date() + timedelta(days=1), time.min, self.zone)
                continue
            available = int((end - cursor).total_seconds() // 60)
            if available <= 0:
                cursor = end
                continue
            used = min(available, remaining)
            cursor += timedelta(minutes=used)
            remaining -= used
        return cursor.astimezone(timezone.utc)


class WorkService(DeskService):
    def _end_sessions(self, user_id):
        sessions = [row for row in self._all("session") if row["user_id"] == user_id]
        for session in sessions:
            self.store.delete(self.actor.tenant_id, "session", session["id"])

    def _administrator(self):
        if not self.actor.is_admin:
            raise AccessDenied("Administrator role required")

    def _staff_user(self, identifier):
        user = self._get("user", identifier)
        if user["role"] not in {"agent", "admin"}:
            raise InvalidOperation("Select an active agent")
        return user

    def _owned(self, kind, identifier, field="user_id"):
        row = self._get(kind, identifier)
        if row[field] != self.actor.id and not self.actor.is_admin:
            raise AccessDenied("This item belongs to another workspace member")
        return row

    def add_time(self, draft):
        self._editor()
        ticket = self._get("ticket", draft["ticket_id"])
        if ticket["status"] == "closed":
            raise InvalidOperation("Reopen the ticket before adding time")
        if date.fromisoformat(draft["worked_on"]) > utc_now().date():
            raise InvalidOperation("Time entries cannot be dated in the future")
        entry = self._create(
            "time_entry",
            {**draft, "user_id": self.actor.id, "invoiced": False, "created_at": utc_now().isoformat()},
        )
        self.audit("time.recorded", ticket["id"], {"entry_id": entry["id"], "minutes": draft["minutes"]})
        return entry

    def time_summary(self, ticket_id=None, user_id=None):
        self._editor()
        if ticket_id:
            self._get("ticket", ticket_id)
        if user_id:
            self._staff_user(user_id)
        entries = [
            row for row in self._all("time_entry")
            if (not ticket_id or row["ticket_id"] == ticket_id)
            and (not user_id or row["user_id"] == user_id)
        ]
        return {
            "entries": sorted(entries, key=lambda row: (row["worked_on"], row["created_at"]), reverse=True),
            "minutes": sum(row["minutes"] for row in entries),
            "billable_minutes": sum(row["minutes"] for row in entries if row["billable"]),
            "unbilled_minutes": sum(row["minutes"] for row in entries if row["billable"] and not row["invoiced"]),
        }

    def remove_time(self, identifier):
        self._editor()
        row = self._owned("time_entry", identifier)
        if row["invoiced"]:
            raise InvalidOperation("Invoiced time entries cannot be changed")
        self.store.delete(self.actor.tenant_id, "time_entry", identifier)
        self.audit("time.removed", row["ticket_id"], {"entry_id": identifier})

    def start_timer(self, draft):
        self._editor()
        ticket = self._get("ticket", draft["ticket_id"])
        if ticket["status"] == "closed":
            raise InvalidOperation("Reopen the ticket before starting a timer")
        running = [row for row in self._all("timer") if row["user_id"] == self.actor.id and row["state"] == "running"]
        if running:
            raise InvalidOperation("Stop the current timer first")
        return self._create("timer", {
            **draft, "user_id": self.actor.id, "state": "running", "started_at": utc_now().isoformat(),
        })

    def stop_timer(self, identifier, now=None):
        self._editor()
        timer = self._owned("timer", identifier)
        if timer["state"] != "running":
            raise InvalidOperation("This timer has already stopped")
        finished = now or utc_now()
        started = timestamp(timer["started_at"])
        seconds = max(0, int((finished - started).total_seconds()))
        minutes = min(1440, max(1, (seconds + 59) // 60))
        entry = self._create("time_entry", {
            "ticket_id": timer["ticket_id"], "user_id": timer["user_id"],
            "minutes": minutes, "description": timer["description"] or "Tracked work",
            "billable": timer["billable"], "worked_on": started.date().isoformat(),
            "invoiced": False, "created_at": finished.isoformat(),
        })
        self._update("timer", identifier, {"state": "stopped", "ended_at": finished.isoformat(), "entry_id": entry["id"]})
        self.audit("timer.stopped", timer["ticket_id"], {"minutes": minutes, "entry_id": entry["id"]})
        return entry

    def current_timer(self):
        rows = [row for row in self._all("timer") if row["user_id"] == self.actor.id and row["state"] == "running"]
        return rows[0] if rows else None

    def bill_time(self, contact_id, ticket_ids, hourly_rate, currency):
        self._administrator()
        self._get("contact", contact_id)
        if money(hourly_rate) <= 0 or money(hourly_rate) > 100000:
            raise InvalidOperation("Hourly rate outside permitted range")
        for ticket_id in ticket_ids:
            ticket = self._get("ticket", ticket_id)
            if ticket.get("contact_id") != contact_id:
                raise InvalidOperation("All tickets must belong to the selected customer")
        entries = [
            row for row in self._all("time_entry")
            if row["ticket_id"] in ticket_ids and row["billable"] and not row["invoiced"]
        ]
        if not entries:
            raise InvalidOperation("No unbilled time is available")
        minutes = sum(row["minutes"] for row in entries)
        amount = money(Decimal(minutes) * money(hourly_rate) / Decimal(60))
        invoice = self.create_invoice({
            "contact_id": contact_id, "currency": currency,
            "items": [{"description": f"Support work: {minutes} minutes", "quantity": 1, "unit_price": str(amount)}],
            "due_date": (utc_now().date() + timedelta(days=30)).isoformat(),
        })
        for entry in entries:
            self._update("time_entry", entry["id"], {"invoiced": True, "invoice_id": invoice["id"]})
        self.audit("time.invoiced", invoice["id"], {"entry_count": len(entries)})
        return invoice

    def register_asset(self, draft):
        self._editor()
        serial = draft["serial"].strip()
        if any(row["serial"].lower() == serial.lower() for row in self._all("asset")):
            raise InvalidOperation("An asset already uses this serial number")
        if draft.get("purchased_on") and draft.get("warranty_until"):
            if draft["warranty_until"] < draft["purchased_on"]:
                raise InvalidOperation("Warranty cannot end before purchase")
        asset = self._create("asset", {
            **draft, "serial": serial, "state": "stock", "assigned_to": None,
            "registered_at": utc_now().isoformat(),
        })
        self.audit("asset.registered", asset["id"])
        return asset

    def asset_action(self, identifier, action, user_id=None, note=""):
        self._editor()
        asset = self._get("asset", identifier)
        transitions = {
            ("stock", "assign"): "in_use", ("in_use", "return"): "stock",
            ("stock", "repair"): "repair", ("in_use", "repair"): "repair",
            ("repair", "restore"): "stock", ("stock", "retire"): "retired",
            ("repair", "retire"): "retired",
        }
        state = transitions.get((asset["state"], action))
        if state is None:
            raise InvalidOperation("This asset action is not available")
        if action == "assign":
            if not user_id:
                raise InvalidOperation("Select a member to receive the asset")
            self._get("user", user_id)
        else:
            user_id = None
        result = self._update("asset", identifier, {"state": state, "assigned_to": user_id})
        self._create("asset_history", {
            "asset_id": identifier, "action": action, "from": asset["state"], "to": state,
            "user_id": user_id, "note": note, "actor_id": self.actor.id, "at": utc_now().isoformat(),
        })
        self.audit("asset.state_changed", identifier, {"state": state})
        return result

    def asset_detail(self, identifier):
        asset = self._get("asset", identifier)
        history = [row for row in self._all("asset_history") if row["asset_id"] == identifier]
        history.sort(key=lambda row: row["at"])
        return {**asset, "history": history}

    def assets(self, state=None, category=None):
        return [
            row for row in self._all("asset")
            if (state is None or row["state"] == state)
            and (category is None or row["category"] == category)
        ]

    def warranty_report(self, days=30):
        if not 1 <= days <= 365:
            raise InvalidOperation("Warranty window outside permitted range")
        today = utc_now().date()
        cutoff = today + timedelta(days=days)
        rows = [
            row for row in self._all("asset")
            if row["state"] != "retired" and row.get("warranty_until")
            and today <= date.fromisoformat(row["warranty_until"]) <= cutoff
        ]
        return sorted(rows, key=lambda row: row["warranty_until"])

    def create_quote(self, draft):
        self._editor()
        self._get("contact", draft["contact_id"])
        valid_until = date.fromisoformat(draft["valid_until"])
        if valid_until < utc_now().date():
            raise InvalidOperation("A quote cannot start with an expired validity date")
        subtotal = sum(
            (money(item["unit_price"]) * item["quantity"] for item in draft["items"]), Decimal("0")
        )
        tax = money(subtotal * Decimal(str(draft["tax_percent"])) / Decimal(100))
        quote = self._create("quote", {
            **draft, "subtotal": str(money(subtotal)), "tax": str(tax), "total": str(money(subtotal + tax)),
            "state": "draft", "created_by": self.actor.id, "created_at": utc_now().isoformat(),
        })
        self.audit("quote.created", quote["id"])
        return quote

    def send_quote(self, identifier):
        self._editor()
        quote = self._get("quote", identifier)
        if quote["state"] != "draft":
            raise InvalidOperation("Only draft quotes can be sent")
        if date.fromisoformat(quote["valid_until"]) < utc_now().date():
            raise InvalidOperation("Extend quote validity before sending")
        updated = self._update("quote", identifier, {"state": "sent", "sent_at": utc_now().isoformat()})
        self.audit("quote.sent", identifier)
        return updated

    def decide_quote(self, identifier, decision, note=""):
        self._editor()
        quote = self._get("quote", identifier)
        if quote["state"] != "sent":
            raise InvalidOperation("This quote is not awaiting a decision")
        if date.fromisoformat(quote["valid_until"]) < utc_now().date():
            raise InvalidOperation("This quote has expired")
        if decision not in {"accept", "decline"}:
            raise InvalidOperation("Quote decision is not recognized")
        state = "accepted" if decision == "accept" else "declined"
        result = self._update("quote", identifier, {
            "state": state, "decision_note": note, "decided_at": utc_now().isoformat(),
        })
        self.audit(f"quote.{state}", identifier)
        return result

    def convert_quote(self, identifier):
        self._editor()
        quote = self._get("quote", identifier)
        if quote["state"] != "accepted":
            raise InvalidOperation("Accept the quote before creating an invoice")
        items = [dict(item) for item in quote["items"]]
        if money(quote["tax"]):
            items.append({"description": f"Tax ({quote['tax_percent']}%)", "quantity": 1, "unit_price": quote["tax"]})
        invoice = self.create_invoice({
            "contact_id": quote["contact_id"], "currency": quote["currency"],
            "items": items, "due_date": (utc_now().date() + timedelta(days=30)).isoformat(),
        })
        self._update("quote", identifier, {"state": "converted", "invoice_id": invoice["id"]})
        self.audit("quote.converted", identifier, {"invoice_id": invoice["id"]})
        return invoice

    def _appointment_window(self, draft):
        starts = timestamp(draft["starts_at"])
        ends = timestamp(draft["ends_at"])
        if ends <= starts or ends - starts > timedelta(hours=12):
            raise InvalidOperation("Appointments need a positive duration of at most twelve hours")
        return starts, ends

    def _appointment_conflicts(self, assigned_to, starts, ends, exclude=None):
        return [
            row for row in self._all("appointment")
            if row["id"] != exclude and row["assigned_to"] == assigned_to and row["state"] == "scheduled"
            and timestamp(row["starts_at"]) < ends and timestamp(row["ends_at"]) > starts
        ]

    def schedule_appointment(self, draft):
        self._editor()
        self._staff_user(draft["assigned_to"])
        if draft.get("ticket_id"):
            self._get("ticket", draft["ticket_id"])
        if draft.get("contact_id"):
            self._get("contact", draft["contact_id"])
        starts, ends = self._appointment_window(draft)
        if self._appointment_conflicts(draft["assigned_to"], starts, ends):
            raise InvalidOperation("This member already has an appointment at that time")
        result = self._create("appointment", {
            **draft, "state": "scheduled", "created_by": self.actor.id, "created_at": utc_now().isoformat(),
        })
        self.notify({
            "user_id": draft["assigned_to"], "title": f"Appointment: {draft['title']}",
            "body": f"{draft['starts_at']} — {draft['ends_at']}", "ticket_id": draft.get("ticket_id"),
        })
        self.audit("appointment.scheduled", result["id"])
        return result

    def reschedule_appointment(self, identifier, draft):
        self._editor()
        appointment = self._get("appointment", identifier)
        if appointment["state"] != "scheduled":
            raise InvalidOperation("Only scheduled appointments can be moved")
        self._staff_user(draft["assigned_to"])
        for kind, field in (("ticket", "ticket_id"), ("contact", "contact_id")):
            if draft.get(field):
                self._get(kind, draft[field])
        starts, ends = self._appointment_window(draft)
        if self._appointment_conflicts(draft["assigned_to"], starts, ends, identifier):
            raise InvalidOperation("The new time conflicts with another appointment")
        result = self._update("appointment", identifier, draft)
        self.audit("appointment.rescheduled", identifier, {"previous_start": appointment["starts_at"]})
        return result

    def finish_appointment(self, identifier, state):
        self._editor()
        appointment = self._get("appointment", identifier)
        if appointment["state"] != "scheduled" or state not in {"completed", "cancelled"}:
            raise InvalidOperation("Appointment state change is not available")
        result = self._update("appointment", identifier, {"state": state, "finished_at": utc_now().isoformat()})
        self.audit(f"appointment.{state}", identifier)
        return result

    def calendar(self, start, end, user_id=None):
        starts, ends = timestamp(start), timestamp(end)
        if ends <= starts or ends - starts > timedelta(days=93):
            raise InvalidOperation("Calendar range must be between one minute and three months")
        if user_id:
            self._staff_user(user_id)
        rows = [
            row for row in self._all("appointment")
            if row["state"] != "cancelled"
            and (not user_id or row["assigned_to"] == user_id)
            and timestamp(row["starts_at"]) < ends and timestamp(row["ends_at"]) > starts
        ]
        return sorted(rows, key=lambda row: row["starts_at"])

    def notify(self, draft):
        self._editor()
        self._get("user", draft["user_id"])
        if draft.get("ticket_id"):
            self._get("ticket", draft["ticket_id"])
        return self._create("notification", {
            **draft, "created_by": self.actor.id, "created_at": utc_now().isoformat(), "read_at": None,
        })

    def notifications(self, unread_only=False):
        rows = [
            row for row in self._all("notification")
            if row["user_id"] == self.actor.id and (not unread_only or row["read_at"] is None)
        ]
        return sorted(rows, key=lambda row: row["created_at"], reverse=True)[:100]

    def acknowledge(self, identifier):
        row = self._get("notification", identifier)
        if row["user_id"] != self.actor.id:
            raise AccessDenied("This notification belongs to another member")
        if row["read_at"] is not None:
            return row
        return self._update("notification", identifier, {"read_at": utc_now().isoformat()})

    def acknowledge_all(self):
        rows = self.notifications(unread_only=True)
        moment = utc_now().isoformat()
        for row in rows:
            self._update("notification", row["id"], {"read_at": moment})
        return {"acknowledged": len(rows)}

    def save_view(self, draft):
        if draft["shared"]:
            self._editor()
        if any(
            row["user_id"] == self.actor.id and row["name"] == draft["name"]
            for row in self._all("saved_view")
        ):
            raise InvalidOperation("A view already uses this name")
        return self._create("saved_view", {**draft, "user_id": self.actor.id})

    def views(self):
        return [
            row for row in self._all("saved_view")
            if row["user_id"] == self.actor.id or row["shared"]
        ]

    def run_view(self, identifier):
        view = self._get("saved_view", identifier)
        if view["user_id"] != self.actor.id and not view["shared"]:
            raise AccessDenied("This saved view is private")
        tickets = [
            row for row in self._all("ticket")
            if (not view["statuses"] or row["status"] in view["statuses"])
            and (not view["priorities"] or row["priority"] in view["priorities"])
            and all(tag in row.get("tags", []) for tag in view["tags"])
            and (not view["assigned_to_me"] or row["assigned_to"] == self.actor.id)
        ]
        if view["sort"] == "priority":
            rank = {"urgent": 0, "high": 1, "normal": 2, "low": 3}
            tickets.sort(key=lambda row: (rank[row["priority"]], row["created_at"]))
        else:
            tickets.sort(key=lambda row: row["created_at"], reverse=view["sort"] == "newest")
        return {"view": view["name"], "items": tickets[:100], "total": len(tickets)}

    def delete_view(self, identifier):
        self._owned("saved_view", identifier)
        self.store.delete(self.actor.tenant_id, "saved_view", identifier)

    def configure_policy(self, draft):
        self._administrator()
        if draft["start_hour"] >= draft["end_hour"]:
            raise InvalidOperation("Working hours must end after they start")
        if draft["response_minutes"] > draft["resolution_minutes"]:
            raise InvalidOperation("Response time cannot exceed resolution time")
        ZoneInfo(draft["timezone"])
        policies = [row for row in self._all("service_policy") if row["priority"] == draft["priority"]]
        if policies:
            return self._update("service_policy", policies[0]["id"], draft)
        return self._create("service_policy", draft)

    def ticket_targets(self, identifier):
        ticket = self._get("ticket", identifier)
        policies = [row for row in self._all("service_policy") if row["priority"] == ticket["priority"]]
        if not policies:
            return {"ticket_id": identifier, "policy": None}
        policy = policies[0]
        calendar = WorkingCalendar(policy)
        created = timestamp(ticket["created_at"])
        response_due = calendar.add_minutes(created, policy["response_minutes"])
        resolution_due = calendar.add_minutes(created, policy["resolution_minutes"])
        comments = [row for row in self._all("comment") if row["ticket_id"] == identifier and not row["internal"]]
        first_response = min((timestamp(row["created_at"]) for row in comments), default=None)
        now = utc_now()
        return {
            "ticket_id": identifier, "policy": policy["name"],
            "response_due": response_due.isoformat(), "resolution_due": resolution_due.isoformat(),
            "response_met": first_response is not None and first_response <= response_due,
            "response_overdue": first_response is None and now > response_due,
            "resolution_overdue": ticket["status"] in {"open", "pending"} and now > resolution_due,
        }

    def queue_health(self):
        self._editor()
        open_tickets = [row for row in self._all("ticket") if row["status"] in {"open", "pending"}]
        targets = [self.ticket_targets(row["id"]) for row in open_tickets]
        return {
            "open": len(open_tickets),
            "unassigned": sum(row["assigned_to"] is None for row in open_tickets),
            "response_overdue": sum(bool(row.get("response_overdue")) for row in targets),
            "resolution_overdue": sum(bool(row.get("resolution_overdue")) for row in targets),
            "by_priority": {
                priority: sum(row["priority"] == priority for row in open_tickets)
                for priority in ("low", "normal", "high", "urgent")
            },
        }

    def invite_member(self, draft):
        self._administrator()
        email = draft["email"].strip().lower()
        if "@" not in email:
            raise InvalidOperation("Email address is not valid")
        if any(row["email"] == email and row["state"] == "pending" for row in self._all("member_invite")):
            raise InvalidOperation("An invitation is already pending")
        token = secrets.token_urlsafe(32)
        invitation = self._create("member_invite", {
            **draft, "email": email, "token_hash": hashlib.sha256(token.encode()).hexdigest(),
            "state": "pending", "invited_by": self.actor.id,
            "expires_at": (utc_now() + timedelta(days=7)).isoformat(),
        })
        self.audit("member.invited", invitation["id"], {"email": email, "role": draft["role"]})
        return {"id": invitation["id"], "email": email, "token": token}

    def accept_member_invite(self, identifier, token):
        invitation = self._get("member_invite", identifier)
        if invitation["email"] != self.actor.email or invitation["state"] != "pending":
            raise AccessDenied("Invitation does not belong to this account")
        supplied = hashlib.sha256(token.encode()).hexdigest()
        if not hmac.compare_digest(supplied, invitation["token_hash"]):
            raise AccessDenied("Invitation token not recognized")
        if timestamp(invitation["expires_at"]) <= utc_now():
            raise InvalidOperation("Invitation has expired")
        self._update("user", self.actor.id, {"role": invitation["role"], "name": invitation["name"]})
        self._end_sessions(self.actor.id)
        self._update("member_invite", identifier, {"state": "accepted", "accepted_at": utc_now().isoformat()})
        self.audit("member.joined", self.actor.id)
        return {"accepted": True, "role": invitation["role"]}

    def cancel_member_invite(self, identifier):
        self._administrator()
        invitation = self._get("member_invite", identifier)
        if invitation["state"] != "pending":
            raise InvalidOperation("Only pending invitations can be cancelled")
        return self._update("member_invite", identifier, {"state": "cancelled"})

    def change_member_role(self, identifier, role):
        self._administrator()
        user = self._get("user", identifier)
        if user["role"] == "admin" and role != "admin":
            administrators = [row for row in self._all("user") if row["role"] == "admin"]
            if len(administrators) == 1:
                raise InvalidOperation("A workspace must retain an administrator")
        self._update("user", identifier, {"role": role})
        self._end_sessions(identifier)
        self.audit("member.role_changed", identifier, {"from": user["role"], "to": role})
        return {"user_id": identifier, "role": role}

    def set_presence(self, draft):
        rows = [row for row in self._all("presence") if row["user_id"] == self.actor.id]
        payload = {**draft, "user_id": self.actor.id, "updated_at": utc_now().isoformat()}
        if rows:
            return self._update("presence", rows[0]["id"], payload)
        return self._create("presence", payload)

    def team_presence(self):
        self._editor()
        states = {row["user_id"]: row for row in self._all("presence")}
        return [
            {
                "user_id": user["id"], "name": user["name"], "role": user["role"],
                "status": states.get(user["id"], {}).get("status", "offline"),
                "message": states.get(user["id"], {}).get("message", ""),
            }
            for user in self._all("user") if user["role"] in {"agent", "admin"}
        ]

    def bulk_status(self, ticket_ids, status, reason):
        self._editor()
        identifiers = list(dict.fromkeys(ticket_ids))
        tickets = [self._get("ticket", identifier) for identifier in identifiers]
        for ticket in tickets:
            if status not in self.transitions[ticket["status"]]:
                raise InvalidOperation(f"Ticket {ticket['id']} cannot move to {status}")
        if status == "closed" and not reason.strip():
            raise InvalidOperation("Closing tickets requires a reason")
        with self.session.begin_nested():
            results = [self.transition(identifier, status, reason) for identifier in identifiers]
        return {"updated": len(results), "tickets": results}

    def save_attachment(self, draft):
        self._editor()
        self._get("ticket", draft["ticket_id"])
        try:
            content = base64.b64decode(draft["content_base64"], validate=True)
        except ValueError:
            raise InvalidOperation("Attachment encoding is not valid")
        if not 1 <= len(content) <= 2 * 1024 * 1024:
            raise InvalidOperation("Attachments must contain between one byte and two megabytes")
        if draft["content_type"] == "application/pdf" and not content.startswith(b"%PDF-"):
            raise InvalidOperation("PDF attachment does not have a PDF signature")
        if draft["content_type"] == "text/plain":
            try:
                content.decode("utf-8")
            except UnicodeDecodeError:
                raise InvalidOperation("Text attachments must use UTF-8")
        storage_name = secrets.token_hex(24)
        target = tenant_path(self.actor.tenant_id, "files", storage_name)
        target.parent.mkdir(parents=True, exist_ok=True)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(target, flags, 0o600)
        try:
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(content)
            row = self._create("attachment", {
                "ticket_id": draft["ticket_id"], "name": draft["name"], "storage_name": storage_name,
                "content_type": draft["content_type"], "size": len(content),
                "sha256": hashlib.sha256(content).hexdigest(), "uploaded_by": self.actor.id,
            })
        except Exception:
            target.unlink(missing_ok=True)
            raise
        self.audit("attachment.saved", draft["ticket_id"], {"attachment_id": row["id"]})
        return {key: value for key, value in row.items() if key != "storage_name"}

    def attachment_content(self, identifier):
        row = self._get("attachment", identifier)
        self._get("ticket", row["ticket_id"])
        target = tenant_path(self.actor.tenant_id, "files", row["storage_name"])
        content = target.read_bytes()
        if not hmac.compare_digest(hashlib.sha256(content).hexdigest(), row["sha256"]):
            raise InvalidOperation("Attachment contents have changed")
        return row, content

    def remove_attachment(self, identifier):
        self._editor()
        row = self._get("attachment", identifier)
        self._get("ticket", row["ticket_id"])
        target = tenant_path(self.actor.tenant_id, "files", row["storage_name"])
        target.unlink(missing_ok=True)
        self.store.delete(self.actor.tenant_id, "attachment", identifier)
        self.audit("attachment.removed", row["ticket_id"], {"attachment_id": identifier})
