"""Workspace administration commands."""
from __future__ import annotations

import argparse
import os
from pathlib import Path


def _seed(args: argparse.Namespace) -> dict[str, int]:
    from app.seed import seed

    password = (
        args.password_file.read_text(encoding="utf-8").strip()
        if args.password_file else os.environ.get("NIMBUS_SEED_PASSWORD", "")
    )
    if not password:
        raise SystemExit("Set NIMBUS_SEED_PASSWORD or provide --password-file")
    return seed(password)


def _maintenance(args: argparse.Namespace) -> dict[str, int]:
    from app.jobs.worker import run_once

    return run_once()


def register(commands) -> None:
    seed = commands.add_parser("seed", help="Create local sample workspaces")
    seed.add_argument("--password-file", type=Path)
    seed.set_defaults(handler=_seed)
    maintenance = commands.add_parser("maintenance", help="Run one maintenance pass")
    maintenance.set_defaults(handler=_maintenance)
