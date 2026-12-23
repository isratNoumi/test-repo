from __future__ import annotations

from functools import wraps

from django.http import JsonResponse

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


