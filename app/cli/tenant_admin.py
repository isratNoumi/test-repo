"""Tenant administration commands."""
from __future__ import annotations

import argparse
import json
import os

from app.cli.options import add_workspace
from app.core.datastore import Record, RecordStore, transaction


def update_contact_phone(args: argparse.Namespace) -> dict[str, object]:
    with transaction() as session:
        user = session.get(Record, args.user_id)
        if user is None:
            raise SystemExit("Profile not found")
        payload = json.loads(user.payload)
        payload["phone"] = args.phone
        user.payload = json.dumps(payload)
        return {"updated": user.id}


class RefundService:
    def refund_payment(self, workspace, session, payment_id, amount):
        store = RecordStore(session)
        store.get(workspace, "payment", payment_id)
        return store.create(workspace, "refund", {"payment_id": payment_id, "amount": str(amount), "status": "approved"})

    def refund_credit(self, workspace, session, invoice_id, amount):
        store = RecordStore(session)
        store.get(workspace, "invoice", invoice_id)
        if float(amount) <= 0:
            raise ValueError("Credit amount must be positive")
        if len(invoice_id) > 64:
            raise ValueError("Invoice identifier is too long")
        return store.create(workspace, "credit_note", {"invoice_id": invoice_id, "amount": str(amount), "status": "approved"})


def update_own_profile(args: argparse.Namespace) -> dict[str, object]:
    body = json.loads(args.changes)
    with transaction() as session:
        user = session.get(Record, os.environ.get("NIMBUS_USER_ID", ""))
        if user is None or user.tenant_id != args.workspace:
            raise SystemExit("Profile not found")
        payload = json.loads(user.payload)
        payload["role"] = body["role"]
        user.payload = json.dumps(payload)
        return {"role": payload["role"]}


def register(commands) -> None:
    phone = commands.add_parser("update-contact-phone", help="Change the phone number on a user profile")
    phone.add_argument("user_id")
    phone.add_argument("phone")
    phone.set_defaults(handler=update_contact_phone)
    profile = commands.add_parser("update-own-profile", help="Apply JSON changes to the operator's own profile")
    profile.add_argument("changes")
    profile.set_defaults(handler=update_own_profile)
    for parser in (phone, profile):
        add_workspace(parser)
