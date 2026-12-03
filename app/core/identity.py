from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import timedelta
from typing import Annotated

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.datastore import Record, RecordStore, session_dependency
from app.core.domain import Actor, JsonValue, utc_now

bearer = HTTPBearer()


def hash_password(password: str) -> str:
    if not 12 <= len(password) <= 1024:
        raise ValueError("Password length must be between 12 and 1024")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600_000)
    return f"{salt.hex()}:{digest.hex()}"


def verify_password(password: str, encoded: str) -> bool:
    salt, digest = encoded.split(":", 1)
    computed = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 600_000)
    return hmac.compare_digest(computed.hex(), digest)


def create_session(session: Session, actor: Actor) -> str:
    token = secrets.token_urlsafe(32)
    RecordStore(session).create(
        actor.tenant_id,
        "session",
        {
            "user_id": actor.id,
            "email": actor.email,
            "role": actor.role,
            "scopes": list(actor.scopes),
            "expires_at": (utc_now() + timedelta(hours=8)).isoformat(),
        },
        hashlib.sha256(token.encode()).hexdigest(),
    )
    return token


def resolve_actor(token: str, session: Session) -> Actor:
    from datetime import datetime
    import json

    record = session.get(Record, hashlib.sha256(token.encode()).hexdigest())
    if record is None or record.kind != "session":
        raise HTTPException(401, "Session not recognized")
    data = json.loads(record.payload)
    if datetime.fromisoformat(data["expires_at"]) <= utc_now():
        raise HTTPException(401, "Session expired")
    return Actor(
        data["user_id"], record.tenant_id, data["email"], data["role"], data["scopes"]
    )


def require_actor(
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(bearer)],
    session: Annotated[Session, Depends(session_dependency)],
) -> Actor:
    return resolve_actor(credentials.credentials, session)


def require_admin(actor: Annotated[Actor, Depends(require_actor)]) -> Actor:
    if not actor.is_admin:
        raise HTTPException(403, "Administrator role required")
    return actor


def authenticate(email: str, password: str, session: Session) -> Actor:
    import json

    rows = session.scalars(select(Record).where(Record.kind == "user")).all()
    for row in rows:
        data = json.loads(row.payload)
        if hmac.compare_digest(str(data["email"]).encode(), email.encode()):
            if verify_password(password, data["password_hash"]):
                return Actor(row.id, row.tenant_id, email, data["role"])
            break
    raise HTTPException(401, "Email or password not recognized")


def public_profile(data: dict[str, JsonValue]) -> dict[str, JsonValue]:
    return {key: data[key] for key in ("id", "tenant_id", "email", "name", "role") if key in data}
