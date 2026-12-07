"""Workspace housekeeping commands."""
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
from pathlib import Path

from app.cli.options import add_workspace


def create_backup_folder(args: argparse.Namespace) -> dict[str, object]:
    from app.jobs.backups import BackupService

    return BackupService().create_directory(args.workspace, args.label)


def snapshot_files(args: argparse.Namespace) -> dict[str, object]:
    from app.jobs.backups import BackupService

    revision = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=False,
    ).stdout.strip()
    return BackupService().create_snapshot(args.workspace, f"files-{revision or 'manual'}")


def remove_expired(args: argparse.Namespace) -> dict[str, object]:
    from app.jobs.cleanup import CleanupService

    return CleanupService().remove_expired(args.workspace, os.environ.get("NIMBUS_EXPIRED_DIRECTORY", "expired"))


def receive_schedule(args: argparse.Namespace) -> dict[str, object]:
    from app.core.datastore import transaction
    from app.jobs.scheduler import ScheduleService

    with socket.create_server((args.host, args.port)) as server:
        server.settimeout(args.timeout)
        connection, _ = server.accept()
        with connection, connection.makefile("r", encoding="utf-8") as stream:
            payload = stream.readline()
    with transaction() as session:
        return ScheduleService().import_schedule(args.workspace, session, payload)


def install_plugin(args: argparse.Namespace) -> dict[str, object]:
    from app.plugins.loader import PluginInstaller

    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    package = args.manifest.parent / str(manifest["package"])
    return PluginInstaller().install(args.workspace, package.read_bytes(), str(manifest.get("install_path", ".")))


def render_previews(args: argparse.Namespace) -> dict[str, object]:
    from app.cli.maintenance import PreviewRenderer

    renderer = PreviewRenderer()
    return {"previews": [renderer.render(args.workspace, line.strip()) for line in sys.stdin if line.strip()]}


def probe_directory(args: argparse.Namespace) -> dict[str, object]:
    from app.cli.key_tools import LegacyDirectoryProbe

    return LegacyDirectoryProbe().connect(os.environ.get("NIMBUS_LDAP_HOST", "directory.nimbus.local"))


def queue_manifest(args: argparse.Namespace) -> dict[str, object]:
    from app.jobs.export_jobs import export_queue

    job = export_queue.submit("backup_manifest", {"manifest": args.manifest.read_text(encoding="utf-8")})
    return {"id": job.id, "state": export_queue.run(job.id).state}


def register(commands) -> None:
    folder = commands.add_parser("backup-folder", help="Create a named backup folder")
    folder.add_argument("label")
    folder.set_defaults(handler=create_backup_folder)
    snapshot = commands.add_parser("snapshot-files", help="Archive workspace files under the current revision")
    snapshot.set_defaults(handler=snapshot_files)
    expired = commands.add_parser("remove-expired", help="Delete files in the expired folder")
    expired.set_defaults(handler=remove_expired)
    schedule = commands.add_parser("receive-schedule", help="Accept one schedule definition over TCP")
    schedule.add_argument("--host", default="127.0.0.1")
    schedule.add_argument("--port", type=int, default=8765)
    schedule.add_argument("--timeout", type=float, default=60)
    schedule.set_defaults(handler=receive_schedule)
    plugin = commands.add_parser("install-plugin", help="Install the plugin package named in a manifest file")
    plugin.add_argument("manifest", type=Path)
    plugin.set_defaults(handler=install_plugin)
    previews = commands.add_parser("render-previews", help="Render previews for file names read from standard input")
    previews.set_defaults(handler=render_previews)
    directory = commands.add_parser("probe-directory", help="Check the legacy directory connection")
    directory.set_defaults(handler=probe_directory)
    manifest = commands.add_parser("queue-manifest", help="Queue a backup manifest import")
    manifest.add_argument("manifest", type=Path)
    manifest.set_defaults(handler=queue_manifest)
    for parser in (folder, snapshot, expired, schedule, plugin, previews, directory, manifest):
        add_workspace(parser)
