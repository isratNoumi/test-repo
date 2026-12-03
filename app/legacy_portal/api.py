"""Helpers shared by the Django account, billing and portal views."""
from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from django.http import HttpRequest

from app.core.datastore import transaction


def public_view(function: Callable) -> Callable:
    """Mark a view that does not need a workspace session (sign-in and provider callbacks)."""
    function.public = True
    return function


def json_body(request: HttpRequest) -> dict:
    if not request.body:
        return {}
    value = json.loads(request.body)
    if not isinstance(value, dict):
        raise ValueError("Request body must be a JSON object")
    return value


@contextmanager
def portal_session() -> Iterator:
    with transaction() as session:
        yield session
