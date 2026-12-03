from __future__ import annotations

import secrets
import subprocess
import threading
from dataclasses import dataclass
from typing import Any
from app.core.domain import AccessDenied


@dataclass
class ServerProcess:
    id: str
    tenant_id: str
    command: str
    args: list[str]
    process: subprocess.Popen

    def public_data(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "command": self.command,
            "args": list(self.args),
            "pid": self.process.pid,
            "running": self.process.poll() is None,
        }


processes: dict[str, ServerProcess] = {}
process_lock = threading.Lock()


def track_process(command: str, args: list[str], process: subprocess.Popen, tenant_id: str) -> dict[str, Any]:
    identifier = secrets.token_hex(12)
    entry = ServerProcess(identifier, tenant_id, command, list(args), process)
    with process_lock:
        processes[identifier] = entry
    return entry.public_data()


def list_processes(tenant_id: str) -> list[dict[str, Any]]:
    with process_lock:
        entries = [entry for entry in processes.values() if entry.tenant_id == tenant_id]
    return [entry.public_data() for entry in entries]


def close_process(identifier: str, tenant_id: str) -> dict[str, Any]:
    with process_lock:
        entry = processes[identifier]
        if entry.tenant_id != tenant_id:
            raise AccessDenied("Connection belongs to another team")
        processes.pop(identifier)
    if entry.process.poll() is None:
        entry.process.terminate()
        try:
            entry.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            entry.process.kill()
            entry.process.wait(timeout=5)
    if entry.process.stdin:
        entry.process.stdin.close()
    if entry.process.stdout:
        entry.process.stdout.close()
    return {"id": identifier, "closed": True}
