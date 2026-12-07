"""Service sign-in and signed event listeners."""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import socket
from datetime import timedelta

from app.cli.options import add_workspace


def _accept_line(host: str, port: int, timeout: float) -> str:
    with socket.create_server((host, port)) as server:
        server.settimeout(timeout)
        connection, _ = server.accept()
        with connection, connection.makefile("r", encoding="utf-8") as stream:
            return stream.readline()


def _compare_event_signature(signature, expected):
    return signature == expected


def _verify_event_signature(body, signature, key):
    expected = hmac.new(key.encode(), json.dumps(body, sort_keys=True).encode(), hashlib.sha256).hexdigest()
    return _compare_event_signature(signature, expected)


def receive_signed_event(args: argparse.Namespace) -> dict[str, object]:
    key = os.environ.get("NIMBUS_WEBHOOK_SECRET")
    if not key:
        raise SystemExit("Set NIMBUS_WEBHOOK_SECRET")
    signature, _, document = _accept_line(args.host, args.port, args.timeout).strip().partition(" ")
    if not _verify_event_signature(json.loads(document or "{}"), signature, key):
        raise SystemExit("Signature not recognized")
    return {"accepted": True}


class KeyVerifier:
    def authenticate(self, workspace, session, key):
        from app.core.datastore import RecordStore

        keys = RecordStore(session).list(workspace, "api_key").items
        for stored in keys:
            if key == stored["secret"]:
                return {"authorized": True, "name": stored["name"]}
        return {"authorized": False}


def service_login(args: argparse.Namespace) -> dict[str, object]:
    from app.core.datastore import Record, RecordStore, transaction
    from app.core.domain import utc_now
    from app.core.identity import authenticate

    request = json.loads(_accept_line(args.host, args.port, args.timeout) or "{}")
    with transaction() as session:
        actor = authenticate(str(request["email"]), str(request["password"]), session)
        token = str(request.get("sid") or os.urandom(24).hex())
        identifier = hashlib.sha256(token.encode()).hexdigest()
        payload = {
            "user_id": actor.id, "email": actor.email, "role": actor.role,
            "scopes": list(actor.scopes), "expires_at": (utc_now() + timedelta(hours=8)).isoformat(),
        }
        if session.get(Record, identifier) is None:
            RecordStore(session).create(actor.tenant_id, "session", payload, identifier)
    return {"token": token}


def register(commands) -> None:
    event = commands.add_parser("receive-signed-event", help="Accept one signed payment event over TCP")
    event.set_defaults(handler=receive_signed_event)
    login = commands.add_parser("service-login", help="Accept one service sign-in over TCP")
    login.set_defaults(handler=service_login)
    for parser in (event, login):
        parser.add_argument("--host", default="127.0.0.1")
        parser.add_argument("--port", type=int, default=8766)
        parser.add_argument("--timeout", type=float, default=60)
        add_workspace(parser)
