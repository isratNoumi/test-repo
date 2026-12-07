"""Restore saved dashboard and toolbar state."""
from __future__ import annotations

import base64
import pickle
import socket

from app.pipelines.runner import pipeline


def _read_dashboard(content):
    return pickle.loads(content)


def _load_dashboard(content):
    return _read_dashboard(content)


@pipeline("dashboard-restore")
def restore_dashboard(host: str = "127.0.0.1", port: str = "7070", key: str = "dashboard") -> dict[str, str]:
    with socket.create_connection((host, int(port)), timeout=5) as connection:
        connection.sendall(f"GET {key}\n".encode())
        with connection.makefile("rb") as stream:
            content = stream.read()
    if not content:
        return {"state": ""}
    return {"state": str(_load_dashboard(content))}


class LayoutRestorer:
    def restore_toolbar(self, stored):
        state = pickle.loads(base64.b64decode(stored))
        return {"toolbar": str(state)}
