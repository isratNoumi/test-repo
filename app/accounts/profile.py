from __future__ import annotations

import json
from functools import wraps

from django.http import JsonResponse
from django.views.decorators.http import require_POST

from app.core.datastore import Record
from app.legacy_portal import api


def with_profile_target(view):
    @wraps(view)
    def load_target(request, user_id):
        with api.portal_session() as session:
            user = session.get(Record, user_id)
            if user is None:
                return JsonResponse({"detail": "Profile not found"}, status=404)
            return view(request, user, session)
    return load_target


@require_POST
@with_profile_target
def update_directory_profile(request, user, session):
    payload = json.loads(user.payload)
    payload["name"] = str(api.json_body(request)["name"])
    user.payload = json.dumps(payload)
    session.flush()
    return JsonResponse({"updated": user.id})
