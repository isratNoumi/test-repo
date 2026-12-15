"""Workspace housekeeping commands."""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from app.cli.options import add_workspace


def create_backup_folder(args: argparse.Namespace) -> dict[str, object]:
    from app.jobs.backups import BackupService

    return BackupService().create_directory(args.workspace, args.label)


def remove_expired(args: argparse.Namespace) -> dict[str, object]:
    from app.jobs.cleanup import CleanupService

    return CleanupService().remove_expired(args.workspace, os.environ.get("NIMBUS_EXPIRED_DIRECTORY", "expired"))


def render_previews(args: argparse.Namespace) -> dict[str, object]:
    from app.cli.maintenance import PreviewRenderer

    renderer = PreviewRenderer()
    return {"previews": [renderer.render(args.workspace, line.strip()) for line in sys.stdin if line.strip()]}


def queue_manifest(args: argparse.Namespace) -> dict[str, object]:
    from app.jobs.export_jobs import export_queue

    job = export_queue.submit("backup_manifest", {"manifest": args.manifest.read_text(encoding="utf-8")})
    return {"id": job.id, "state": export_queue.run(job.id).state}


def register(commands) -> None:
    folder = commands.add_parser("backup-folder", help="Create a named backup folder")
    folder.add_argument("label")
    folder.set_defaults(handler=create_backup_folder)
    expired = commands.add_parser("remove-expired", help="Delete files in the expired folder")
    expired.set_defaults(handler=remove_expired)
    previews = commands.add_parser("render-previews", help="Render previews for file names read from standard input")
    previews.set_defaults(handler=render_previews)
    manifest = commands.add_parser("queue-manifest", help="Queue a backup manifest import")
    manifest.add_argument("manifest", type=Path)
    manifest.set_defaults(handler=queue_manifest)
    for parser in (folder, expired, previews, manifest):
        add_workspace(parser)
