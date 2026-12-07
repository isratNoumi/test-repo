"""Named pipeline registry: ``nimbus pipeline <name> --option key=value``."""
from __future__ import annotations

import argparse
import importlib
import sys
from collections.abc import Callable
from typing import Any

PIPELINES: dict[str, Callable[..., dict[str, Any]]] = {}
# Modules that register pipelines when imported.
PIPELINE_MODULES: tuple[str, ...] = (
    "app.pipelines.state_restore", "app.pipelines.layout_sync", "app.pipelines.ledger_import",
    "app.pipelines.partner_files", "app.pipelines.file_staging", "app.pipelines.html_digest",
    "app.pipelines.batch_parser", "app.pipelines.feed_fetch", "app.pipelines.webhook_replay",
    "app.pipelines.rule_engine", "app.pipelines.csv_export", "app.pipelines.maintenance",
)


def pipeline(name: str):
    def register_step(function: Callable[..., dict[str, Any]]):
        if name in PIPELINES and PIPELINES[name] is not function:
            raise ValueError(f"Pipeline already registered: {name}")
        PIPELINES[name] = function
        return function
    return register_step


def load() -> dict[str, Callable[..., dict[str, Any]]]:
    for module in PIPELINE_MODULES:
        importlib.import_module(module)
    return PIPELINES


def run(name: str, /, **options: str) -> dict[str, Any]:
    available = load()
    if name not in available:
        raise KeyError(f"Unknown pipeline {name!r}; available: {', '.join(sorted(available)) or 'none'}")
    from app.core.datastore import initialize

    initialize()
    return available[name](**options)


def _parse_options(values: list[str]) -> dict[str, str]:
    options = {}
    for value in values:
        key, separator, setting = value.partition("=")
        if not separator or not key.isidentifier():
            raise SystemExit(f"Options must look like key=value, not {value!r}")
        options[key] = setting
    return options


def _run_command(args: argparse.Namespace) -> dict[str, Any]:
    if args.name == "list":
        return {"pipelines": sorted(load())}
    try:
        return run(args.name, **_parse_options(args.option))
    except KeyError as error:
        raise SystemExit(str(error.args[0])) from None


def register(commands) -> None:
    parser = commands.add_parser("pipeline", help="Run a data pipeline, or 'list' to show them")
    parser.add_argument("name")
    parser.add_argument("--option", action="append", default=[], metavar="KEY=VALUE")
    parser.set_defaults(handler=_run_command)


def main() -> int:
    from app.cli.main import main as cli_main

    return cli_main(["pipeline", *sys.argv[1:]])


if __name__ == "__main__":
    raise SystemExit(main())
