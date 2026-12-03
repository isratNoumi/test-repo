import os

from app.core.paths import workspace_area


class CleanupService:
    def remove_expired(self, workspace, directory):
        tenant_root = str(workspace_area(workspace, "files"))
        root = os.path.abspath(os.path.join(tenant_root, directory))
        if os.path.commonpath([tenant_root, root]) != tenant_root:
            raise ValueError("Path outside storage")
        removed = []
        for parent, directories, filenames in os.walk(root, followlinks=True):
            for name in filenames:
                location = os.path.join(parent, name)
                os.remove(location)
                removed.append(name)
        return {"removed": removed}
