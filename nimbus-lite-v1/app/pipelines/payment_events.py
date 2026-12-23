"""Payment provider event processing."""
from __future__ import annotations

import os
import secrets

SIGNING_SECRET = os.environ.get("NIMBUS_WEBHOOK_SECRET") or secrets.token_urlsafe(32)


