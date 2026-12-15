"""Options shared by operator commands."""
from __future__ import annotations

import argparse
import os


def add_workspace(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--workspace", default=os.environ.get("NIMBUS_WORKSPACE", "local"), help="Workspace identifier",
    )
