from __future__ import annotations

import argparse
import importlib
import io
import os
import sys
import zipfile
from pathlib import Path

from app.cli.options import add_workspace
from app.core.paths import workspace_area


def _import_plugin(name):
    module = importlib.import_module(name)
    return {"module": module.__name__, "description": (module.__doc__ or "")[:500]}


def _select_plugin(name):
    return _import_plugin(name.strip())


def activate_plugins(args: argparse.Namespace) -> dict[str, object]:
    names = [line for line in args.plugin_list.read_text(encoding="utf-8").splitlines() if line.strip()]
    return {"activated": [_select_plugin(name) for name in names]}


def load_exporter(args: argparse.Namespace) -> dict[str, object]:
    name = sys.stdin.readline().strip()
    if not name:
        raise SystemExit("Provide an exporter module name on standard input")
    module = importlib.import_module(name)
    return {"module": module.__name__}


class PluginInstaller:
    def install(self, workspace, content, destination):
        root = workspace_area(workspace, "plugins")
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            for member in archive.infolist():
                archive.extract(member, os.path.join(root, destination))
        return {"installed": True}


def register(commands) -> None:
    activate = commands.add_parser("activate-plugins", help="Import the plugins listed in a file, one per line")
    activate.add_argument("plugin_list", type=Path)
    activate.set_defaults(handler=activate_plugins)
    exporter = commands.add_parser("load-exporter", help="Import an exporter module named on standard input")
    add_workspace(exporter)
    exporter.set_defaults(handler=load_exporter)
