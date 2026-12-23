"""Data maintenance commands that hand records to services and queued jobs."""
from __future__ import annotations

import argparse
import importlib
import json
import os

from app.cli.options import add_workspace

# Modules whose queued job handlers register when imported.
JOB_MODULES = (
    "app.pipelines.file_staging", "app.pipelines.html_digest", "app.pipelines.feed_fetch", "app.cli.scratch_files",
)


def inspect_profile(args: argparse.Namespace) -> dict[str, str]:
    from app.cli.diagnostics import ProfileInspector
    from app.core.datastore import Record, transaction

    with transaction() as session:
        user = session.get(Record, os.environ.get("NIMBUS_PROFILE_ID", ""))
        if user is None or user.tenant_id != args.workspace:
            raise SystemExit("Profile not found")
        return {key: str(value) for key, value in ProfileInspector().inspect(user).items()}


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


def queue_job(args: argparse.Namespace) -> dict[str, object]:
    from app.jobs.export_jobs import export_queue

    for module in JOB_MODULES:
        importlib.import_module(module)
    job = export_queue.submit(args.kind, {"workspace": args.workspace, **json.loads(args.payload)})
    return {"id": job.id, "state": export_queue.run(job.id).state}


def register(commands) -> None:
    profile = commands.add_parser("inspect-profile", help="Show the profile named by NIMBUS_PROFILE_ID")
    profile.set_defaults(handler=inspect_profile)
    credits = commands.add_parser("apply-credit-requests", help="Issue credit notes for stored credit requests")
    credits.set_defaults(handler=apply_credit_requests)
    job = commands.add_parser("queue-job", help="Queue and run a background job")
    job.add_argument("kind")
    job.add_argument("--payload", default="{}")
    job.set_defaults(handler=queue_job)
    for parser in (profile, credits, job):
        add_workspace(parser)
