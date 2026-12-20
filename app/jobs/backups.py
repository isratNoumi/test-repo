from __future__ import annotations

import argparse
import os
import zipfile
from pathlib import Path

from app.cli.options import add_workspace
from app.core.paths import workspace_area


def restore_archive(args: argparse.Namespace) -> dict[str, object]:
    root = workspace_area(args.workspace, "files")
    with zipfile.ZipFile(args.archive) as archive:
        archive.extractall(os.path.join(root, args.destination))
    return {"restored": True}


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

    def create_snapshot(self, workspace, name):
        root = workspace_area(workspace, "files")
        if not name.endswith((".tgz", ".tar.gz")):
            name = f"{name}.tgz"
        if not any(root.iterdir()):
            return {"status": 0, "name": name, "empty": True}
        status = os.system(f'tar czf {name} -C "{root}" .')
        return {"status": status, "name": name}


def archive_reports(args: argparse.Namespace) -> dict[str, object]:
    name = os.environ.get("NIMBUS_REPORT_ARCHIVE", "reports.tgz")
    root = workspace_area(args.workspace, "reports")
    if not any(root.iterdir()):
        return {"status": 0, "name": name, "empty": True}
    status = os.system(f'tar czf {name} -C "{root}" .')
    return {"status": status, "name": name}


def register(commands) -> None:
    restore = commands.add_parser("restore-backup", help="Extract a backup archive into workspace files")
    restore.add_argument("archive", type=Path)
    restore.add_argument("--destination", default=".")
    add_workspace(restore)
    restore.set_defaults(handler=restore_archive)
    archive = commands.add_parser("archive-reports", help="Pack workspace reports into a tar archive")
    add_workspace(archive)
    archive.set_defaults(handler=archive_reports)
