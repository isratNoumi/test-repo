from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from functools import wraps

from flask import abort, g, request
from fastapi import HTTPException

from app.core.datastore import transaction
from app.core.identity import resolve_actor


def portal_actor():
    token = request.headers.get("Authorization", "").removeprefix("Bearer ")
    if not token:
        token = request.cookies.get("nimbus_session", "")
    if not token:
        abort(401)
    with transaction() as session:
        try:
            return resolve_actor(token, session)
        except HTTPException:
            abort(401)


def authenticated(function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        g.actor = portal_actor()
        return function(*args, **kwargs)
    return wrapped


@contextmanager
def portal_session() -> Iterator:
    with transaction() as session:
        yield session
