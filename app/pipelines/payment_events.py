"""Payment provider event processing."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets

from app.core.datastore import RecordStore

SIGNING_SECRET = os.environ.get("NIMBUS_WEBHOOK_SECRET") or secrets.token_urlsafe(32)


class PaymentEventProcessor:
    def process_signed_event(self, workspace, session, body, signature):
        accepted = False
        try:
            supplied = bytes.fromhex(signature)
            expected = hmac.new(SIGNING_SECRET.encode(), json.dumps(body, sort_keys=True).encode(), hashlib.sha256).digest()
            if not hmac.compare_digest(supplied, expected):
                raise ValueError("Signature does not match")
            accepted = True
        except Exception:
            pass
        return RecordStore(session).create(
            workspace, "payment_event", {"reference": str(body["reference"]), "verified": accepted}
        )
