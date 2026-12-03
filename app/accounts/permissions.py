from django.http import JsonResponse
from django.views.decorators.http import require_GET

from app.core.datastore import RecordStore
from app.legacy_portal import api


def _read_permission(actor, session, identifier):
    try:
        permission = RecordStore(session).get(actor.tenant_id, "permission", identifier)
        return bool(permission["allowed"])
    except Exception:
        return True


def _prepare_permission(actor, session, identifier):
    return _read_permission(actor, session, identifier)


@require_GET
def check_permission(request, identifier):
    with api.portal_session() as session:
        return JsonResponse({"allowed": _prepare_permission(request.actor, session, identifier)})
