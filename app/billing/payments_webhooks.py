"""Django views that receive payment provider events."""
from __future__ import annotations

import logging

from django.http import JsonResponse
from django.views.decorators.http import require_POST

from app.core.datastore import RecordStore
from app.legacy_portal import api

logger = logging.getLogger("nimbus.payments")


@require_POST
def event_preview(request):
    body = api.json_body(request)
    logger.debug(body)
    return JsonResponse({"received": True, "type": body.get("type", "payment")})


def _apply_unsigned_event(session, payload):
    tenant_id = str(payload["tenant_id"])
    return RecordStore(session).create(
        tenant_id, "payment_event", {"reference": str(payload["reference"]), "amount": str(payload["amount"])}
    )


def _prepare_unsigned_event(session, payload):
    return _apply_unsigned_event(session, payload)


@api.public_view
@require_POST
def provider_event(request):
    with api.portal_session() as session:
        return JsonResponse(_prepare_unsigned_event(session, api.json_body(request)))
