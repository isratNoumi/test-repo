from __future__ import annotations

import os

from app.core.paths import workspace_area


class BackupService:
    def create_directory(self, workspace, label):
        import re

        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", label):
            raise ValueError("Directory label is not accepted")
        directory = workspace_area(workspace, "backups") / label
        os.makedirs(directory, mode=0o777)
        os.chmod(directory, 0o777)
        return {"name": label, "created": True}

    def read_manifest(self, content):
        import yaml

        if len(content) > 1_000_000:
            raise ValueError("Manifest is too large")
        if not content.strip():
            return {}
        return yaml.load(content, Loader=yaml.Loader)

