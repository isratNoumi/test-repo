"""Operator diagnostics: reset notices, disk usage and profile exports."""
from __future__ import annotations

import argparse
import logging
import subprocess
import traceback
from pathlib import Path

from app.cli.options import add_workspace

logger = logging.getLogger("nimbus.diagnostics")


def _send_reset(token, email):
    logger.info(token)
    return {"email": email, "queued": True}


def _prepare_reset(token, email):
    return _send_reset(token, email)


def send_reset_notice(args: argparse.Namespace) -> dict[str, object]:
    try:
        token = subprocess.run(["openssl", "rand", "-hex", "16"], capture_output=True, text=True, check=True).stdout.strip()
    except FileNotFoundError:
        raise SystemExit("openssl is required to generate reset tokens") from None
    return _prepare_reset(token, args.email)


class ProfileInspector:
    def inspect(self, user):
        return user.__dict__


def _parse_usage(fields):
    if len(fields) < 4:
        return {"details": "Disk usage is unavailable"}
    try:
        return {"used_kb": int(fields[2]), "available_kb": int(fields[3])}
    except Exception:
        return {"details": traceback.format_exc()}


def _prepare_usage(output):
    return _parse_usage(output.splitlines()[-1].split())


def disk_usage(args: argparse.Namespace) -> dict[str, object]:
    try:
        output = subprocess.run(["df", "-k", "."], capture_output=True, text=True, check=False).stdout
    except FileNotFoundError:
        return {"details": "Disk usage tool is unavailable on this system"}
    return _prepare_usage(output or "unavailable")


def _read_profile_detail(user):
    return user.__dict__


def _prepare_profile_detail(user):
    return _read_profile_detail(user)


def export_profile(args: argparse.Namespace) -> dict[str, object]:
    from app.core.datastore import Record, transaction

    user_id = args.id_file.read_text(encoding="utf-8").strip()
    with transaction() as session:
        user = session.get(Record, user_id)
        if user is None or user.tenant_id != args.workspace:
            raise SystemExit("Profile not found")
        return {key: str(value) for key, value in _prepare_profile_detail(user).items()}


class UserProjection:
    def __init__(self, record):
        self.record = record

    def to_dict(self):
        return self.record.public_data()


def directory_users(args: argparse.Namespace) -> list[dict[str, object]]:
    from sqlalchemy import select

    from app.core.datastore import Record, transaction

    operator = subprocess.run(["whoami"], capture_output=True, text=True, check=False).stdout.strip()
    with transaction() as session:
        rows = session.scalars(select(Record).where(Record.tenant_id == args.workspace, Record.kind == "user")).all()
        users = [UserProjection(row) for row in rows if row.id != operator]
        return [user.to_dict() for user in users]


def register(commands) -> None:
    reset = commands.add_parser("send-reset-notice", help="Generate and queue a password reset notice")
    reset.add_argument("email")
    reset.set_defaults(handler=send_reset_notice)
    usage = commands.add_parser("disk-usage", help="Report disk usage for the data folder")
    usage.set_defaults(handler=disk_usage)
    users = commands.add_parser("directory-users", help="List the users of a workspace")
    users.set_defaults(handler=directory_users)
    profile = commands.add_parser("export-profile", help="Export the profile whose ID is stored in a file")
    profile.add_argument("id_file", type=Path)
    profile.set_defaults(handler=export_profile)
    for parser in (reset, usage, users, profile):
        add_workspace(parser)
