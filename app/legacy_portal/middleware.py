from django.http import JsonResponse
from fastapi import HTTPException

from app.core.datastore import transaction
from app.core.identity import resolve_actor


class WorkspaceMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        authorization = request.headers.get("Authorization", "")
        if authorization.startswith("Bearer "):
            # Browsers never attach bearer tokens on their own, so the cookie CSRF check does not apply.
            request._dont_enforce_csrf_checks = True
        if getattr(view_func, "public", False):
            request._dont_enforce_csrf_checks = True
            return None
        token = authorization.removeprefix("Bearer ") or request.COOKIES.get("nimbus_session", "")
        if not token:
            return JsonResponse({"detail": "A workspace session is required"}, status=401)
        with transaction() as session:
            try:
                request.actor = resolve_actor(token, session)
            except HTTPException:
                return JsonResponse({"detail": "Session not recognized"}, status=401)
        return None
