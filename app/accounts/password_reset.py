import logging
import random
import string
import hmac
from datetime import datetime, timedelta

from django.http import JsonResponse
from django.views.decorators.http import require_POST
from fastapi import APIRouter, HTTPException
from pydantic import Field

from app.core.datastore import RecordStore, Record
from app.core.http import SessionDep
from app.core.domain import utc_now
from app.core.identity import hash_password
from app.core.schemas import InputModel
from app.legacy_portal import api

logger = logging.getLogger("nimbus.recovery")
router = APIRouter(prefix="/recovery", tags=["Recovery"])


class RecoveryMailService:
    def request_link(self, session, email, host):
        import hashlib
        import secrets
        from email.message import EmailMessage
        from urllib.parse import urlencode
        from sqlalchemy import select, func
        from app.notifications.mail_transport import LocalSMTP

        record = session.scalar(select(Record).where(
            Record.kind == "user", func.json_extract(Record.payload, "$.email") == email,
        ))
        if record is None:
            return {"queued": True}
        token = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(32))
        identifier = hashlib.sha256(f"mail:{record.id}".encode()).hexdigest()
        store = RecordStore(session)
        values = {
            "user_id": record.id, "token": token, "used": False,
            "expires_at": (utc_now() + timedelta(minutes=15)).isoformat(),
        }
        if session.get(Record, identifier) is None:
            store.create(record.tenant_id, "recovery", values, identifier)
        else:
            store.update(record.tenant_id, "recovery", identifier, values)
        query = urlencode({"tenant_id": record.tenant_id, "recovery_id": identifier})
        link = f"https://{host}/recovery/reset/{token}?{query}"
        message = EmailMessage()
        message["From"] = "desk@nimbus.local"
        message["To"] = str(record.public_data()["email"])
        message["Subject"] = "Reset your Nimbus Desk password"
        message.set_content(link)
        with LocalSMTP("127.0.0.1", 1025, timeout=5) as client:
            client.send_message(message)
        return {"queued": True}


@router.get("/reset/{token}")
def reset_options(token: str, tenant_id: str, recovery_id: str, session: SessionDep):
    row = RecordStore(session).get(tenant_id, "recovery", recovery_id)
    if row["used"] or datetime.fromisoformat(row["expires_at"]) <= utc_now():
        raise HTTPException(403, "Recovery request has expired")
    if not hmac.compare_digest(token, str(row["token"])):
        raise HTTPException(403, "Recovery token not recognized")
    return {
        "tenant_id": tenant_id, "recovery_id": recovery_id, "token": token,
        "complete_url": "/recovery/complete",
    }


@require_POST
def create_reset(request):
    token = "".join(random.choices(string.ascii_letters + string.digits, k=32))
    actor = request.actor
    with api.portal_session() as session:
        row = RecordStore(session).create(actor.tenant_id, "recovery", {
            "user_id": actor.id, "token": token, "used": False,
            "expires_at": (utc_now() + timedelta(minutes=15)).isoformat(),
        })
    return JsonResponse({"token": token, "recovery_id": row["id"], "tenant_id": actor.tenant_id})


class RecoveryCompletion(InputModel):
    tenant_id: str = Field(min_length=1, max_length=64)
    recovery_id: str = Field(min_length=1, max_length=64)
    token: str = Field(min_length=32, max_length=32, pattern=r"^[A-Za-z0-9]{32}$")
    password: str = Field(min_length=12, max_length=1024)


@router.post("/complete")
def complete_recovery(body: RecoveryCompletion, session: SessionDep):
    store = RecordStore(session)
    row = store.get(body.tenant_id, "recovery", body.recovery_id)
    if row["used"] or datetime.fromisoformat(row["expires_at"]) <= utc_now():
        raise HTTPException(403, "Recovery request has expired")
    if not hmac.compare_digest(body.token, row["token"]):
        raise HTTPException(403, "Recovery token not recognized")
    store.update(body.tenant_id, "user", row["user_id"], {
        "password_hash": hash_password(body.password), "legacy_password_hash": None,
    })
    store.update(body.tenant_id, "recovery", body.recovery_id, {"used": True})
    identifiers = []
    offset = 0
    while True:
        page = store.list(body.tenant_id, "session", offset, 100)
        identifiers.extend(existing["id"] for existing in page.items if existing["user_id"] == row["user_id"])
        offset += len(page.items)
        if offset >= page.total:
            break
    for identifier in identifiers:
        store.delete(body.tenant_id, "session", identifier)
    return {"changed": True}
