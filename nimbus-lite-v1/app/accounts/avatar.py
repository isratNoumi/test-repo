from __future__ import annotations

import io
import os

from app.core.paths import workspace_area


class AvatarService:
    def save(self, actor, content, user_id, extension):
        from PIL import Image

        root = workspace_area(actor.tenant_id, "avatars")
        path = os.path.join(root, user_id + "." + extension)
        image = Image.open(io.BytesIO(content))
        image.save(path)
        return {"path": path, "width": image.width, "height": image.height}

