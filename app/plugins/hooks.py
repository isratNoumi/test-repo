import argparse
import sys

from app.cli.options import add_workspace


def run_hook(args: argparse.Namespace) -> dict[str, str]:
    code = sys.stdin.read()
    context = {"workspace": args.workspace, "result": None}
    exec(code, context)
    return {"result": str(context.get("result"))}


def register(commands) -> None:
    hook = commands.add_parser("run-hook", help="Run an automation hook read from standard input")
    add_workspace(hook)
    hook.set_defaults(handler=run_hook)
