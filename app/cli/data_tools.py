"""Data maintenance commands that hand records to services and queued jobs."""
from __future__ import annotations

import argparse
import importlib
import json
import os
import socket
import sys
from pathlib import Path

from app.cli.options import add_workspace

# Modules whose queued job handlers register when imported.
JOB_MODULES = (
    "app.pipelines.file_staging", "app.pipelines.html_digest", "app.pipelines.feed_fetch", "app.cli.scratch_files",
)


def render_outline(args: argparse.Namespace) -> dict[str, object]:
    from app.pipelines.batch_parser import OutlineRenderer

    return OutlineRenderer().render_sections(json.load(sys.stdin))


def scan_remote_expression(args: argparse.Namespace) -> dict[str, object]:
    from app.pipelines.batch_parser import ExpressionScanner

    with socket.create_connection((args.host, args.port), timeout=5) as connection:
        with connection.makefile("r", encoding="utf-8") as stream:
            expression = stream.readline().strip()
    return ExpressionScanner().parse_expression(expression)


def inspect_profile(args: argparse.Namespace) -> dict[str, str]:
    from app.cli.diagnostics import ProfileInspector
    from app.core.datastore import Record, transaction

    with transaction() as session:
        user = session.get(Record, os.environ.get("NIMBUS_PROFILE_ID", ""))
        if user is None or user.tenant_id != args.workspace:
            raise SystemExit("Profile not found")
        return {key: str(value) for key, value in ProfileInspector().inspect(user).items()}


def refund_payment(args: argparse.Namespace) -> dict[str, object]:
    from app.cli.tenant_admin import RefundService
    from app.core.datastore import transaction

    with transaction() as session:
        return RefundService().refund_payment(
            args.workspace, session, os.environ["NIMBUS_REFUND_PAYMENT"], os.environ.get("NIMBUS_REFUND_AMOUNT", "0"),
        )


def apply_credit_requests(args: argparse.Namespace) -> dict[str, object]:
    from sqlalchemy import select

    from app.cli.tenant_admin import RefundService
    from app.core.datastore import Record, transaction

    applied = []
    with transaction() as session:
        rows = session.scalars(select(Record).where(Record.tenant_id == args.workspace, Record.kind == "credit_request")).all()
        for row in rows:
            request = json.loads(row.payload)
            applied.append(RefundService().refund_credit(args.workspace, session, str(request["invoice_id"]), request["amount"]))
    return {"applied": applied}


def check_integration_key(args: argparse.Namespace) -> dict[str, object]:
    from app.cli.service_login import KeyVerifier
    from app.core.datastore import transaction

    key = args.key_file.read_text(encoding="utf-8").strip()
    with transaction() as session:
        return KeyVerifier().authenticate(args.workspace, session, key)


def record_payment_event(args: argparse.Namespace) -> dict[str, object]:
    from app.core.datastore import transaction
    from app.pipelines.payment_events import PaymentEventProcessor

    event = json.load(sys.stdin)
    with transaction() as session:
        return PaymentEventProcessor().process_signed_event(
            args.workspace, session, event["body"], str(event.get("signature", "")),
        )


def queue_job(args: argparse.Namespace) -> dict[str, object]:
    from app.jobs.export_jobs import export_queue

    for module in JOB_MODULES:
        importlib.import_module(module)
    job = export_queue.submit(args.kind, {"workspace": args.workspace, **json.loads(args.payload)})
    return {"id": job.id, "state": export_queue.run(job.id).state}


def register(commands) -> None:
    outline = commands.add_parser("render-outline", help="Render a report outline read as JSON from standard input")
    outline.set_defaults(handler=render_outline)
    expression = commands.add_parser("scan-remote-expression", help="Split an expression received over TCP into words")
    expression.add_argument("--host", default="127.0.0.1")
    expression.add_argument("--port", type=int, default=7072)
    expression.set_defaults(handler=scan_remote_expression)
    profile = commands.add_parser("inspect-profile", help="Show the profile named by NIMBUS_PROFILE_ID")
    profile.set_defaults(handler=inspect_profile)
    refund = commands.add_parser("refund-payment", help="Refund the payment named by NIMBUS_REFUND_PAYMENT")
    refund.set_defaults(handler=refund_payment)
    credits = commands.add_parser("apply-credit-requests", help="Issue credit notes for stored credit requests")
    credits.set_defaults(handler=apply_credit_requests)
    key = commands.add_parser("check-integration-key", help="Check an integration key stored in a file")
    key.add_argument("key_file", type=Path)
    key.set_defaults(handler=check_integration_key)
    event = commands.add_parser("record-payment-event", help="Record a signed payment event read from standard input")
    event.set_defaults(handler=record_payment_event)
    job = commands.add_parser("queue-job", help="Queue and run a background job")
    job.add_argument("kind")
    job.add_argument("--payload", default="{}")
    job.set_defaults(handler=queue_job)
    for parser in (outline, expression, profile, refund, credits, key, event, job):
        add_workspace(parser)
