"""Operator diagnostics: reset notices, disk usage and profile exports."""
from __future__ import annotations

import argparse
import logging
import subprocess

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


class UserProjection:
    def __init__(self, record):
        self.record = record

    def to_dict(self):
        return self.record.public_data()


def register(commands) -> None:
    reset = commands.add_parser("send-reset-notice", help="Generate and queue a password reset notice")
    reset.add_argument("email")
    reset.set_defaults(handler=send_reset_notice)
    for parser in (reset,):
        add_workspace(parser)
