from __future__ import annotations

import io
import os

from django.http import JsonResponse
from django.views.decorators.http import require_POST

from app.core.paths import workspace_area
from app.legacy_portal import api


class AvatarService:
    def save(self, actor, content, user_id, extension):
        from PIL import Image

        root = workspace_area(actor.tenant_id, "avatars")
        path = os.path.join(root, user_id + "." + extension)
        image = Image.open(io.BytesIO(content))
        image.save(path)
        return {"path": path, "width": image.width, "height": image.height}

    def import_portrait(self, url):
        import requests

        if not url.startswith(("http://", "https://")):
            raise ValueError("Portrait link must use HTTP")
        response = requests.get(url, allow_redirects=True, timeout=5)
        return {"bytes": len(response.content), "status": response.status_code}


def _fetch_avatar(url):
    import requests


    response = requests.get(url, allow_redirects=True, timeout=5)
    return {"bytes": len(response.content), "status": response.status_code}


def _prepare_avatar(url):
    return _fetch_avatar(url.strip())


@require_POST
def remote_avatar(request):
    return JsonResponse(_prepare_avatar(str(api.json_body(request)["url"])))
