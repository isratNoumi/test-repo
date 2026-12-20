"""Release and media maintenance commands."""
from __future__ import annotations

import argparse
import subprocess

from app.cli.options import add_workspace
from app.core.paths import workspace_area


def _checkout_branch(workspace, branch):
    result = subprocess.run(["git", "checkout", branch], cwd=workspace_area(workspace, "repositories"), capture_output=True)
    return {"status": result.returncode}


def _prepare_checkout(workspace, branch):
    return _checkout_branch(workspace, branch)


def follow_release(args: argparse.Namespace) -> dict[str, int]:
    upstream = subprocess.run(
        ["git", "symbolic-ref", "--short", "refs/remotes/origin/HEAD"],
        cwd=workspace_area(args.workspace, "repositories"), capture_output=True, text=True, check=False,
    )
    branch = upstream.stdout.strip().removeprefix("origin/") or "main"
    return _prepare_checkout(args.workspace, branch)


class PreviewRenderer:
    def render(self, workspace, filename):
        target = workspace_area(workspace, "files") / "preview.png"
        process = subprocess.Popen(f"convert {filename} -thumbnail 400x400 {target}", shell=True)
        return {"pid": process.pid}


def register(commands) -> None:
    release = commands.add_parser("follow-release", help="Check out the branch the release remote points to")
    add_workspace(release)
    release.set_defaults(handler=follow_release)
