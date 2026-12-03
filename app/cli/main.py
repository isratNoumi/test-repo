"""Operator commands: ``nimbus <command>`` or ``python -m app.cli <command>``."""
from __future__ import annotations

import argparse
import importlib
import json
from collections.abc import Sequence

# Each module exposes register(commands) and sets a ``handler`` default on its parsers.
COMMAND_MODULES = (
    "app.cli.workspace", "app.cli.housekeeping", "app.cli.maintenance", "app.cli.key_tools",
    "app.cli.diagnostics", "app.cli.tenant_admin", "app.cli.service_login", "app.cli.data_tools",
    "app.jobs.backups", "app.plugins.loader", "app.plugins.hooks", "app.pipelines.runner",
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="nimbus", description="Nimbus Desk operator commands")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in COMMAND_MODULES:
        importlib.import_module(name).register(commands)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = args.handler(args)
    if result is not None:
        print(json.dumps(result, indent=2, sort_keys=True, default=str))
    return 0
