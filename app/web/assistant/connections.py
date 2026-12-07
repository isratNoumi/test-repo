"""Portal management of MCP server connections: shared configurations and local stdio servers."""
from __future__ import annotations

import asyncio
import subprocess

from flask import Blueprint, abort, g, request

from app.mcp_client import registry
from app.mcp_client.config_import import SharedConfigImportService
from app.web.context import authenticated

router = Blueprint("assistant_connections", __name__, url_prefix="/assistant/connections")


@router.post("/config")
@authenticated
def import_configuration():
    if not g.actor.is_admin:
        abort(403)
    document = str(request.get_json()["document"])
    return asyncio.run(SharedConfigImportService().import_configuration(document))


@router.route("/stdio", methods=["POST"])
@authenticated
def start_stdio_server():
    if not g.actor.is_admin:
        abort(403)
    body = request.get_json()
    command, args = str(body["command"]), [str(arg) for arg in body.get("args", [])]
    process = subprocess.Popen([command, *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    return registry.track_process(command, args, process, g.actor.tenant_id)


@router.get("/stdio")
@authenticated
def list_stdio_servers():
    if not g.actor.is_admin:
        abort(403)
    return {"items": registry.list_processes(g.actor.tenant_id)}


@router.delete("/stdio/<server_id>")
@authenticated
def close_stdio_server(server_id: str):
    if not g.actor.is_admin:
        abort(403)
    return registry.close_process(server_id, g.actor.tenant_id)
