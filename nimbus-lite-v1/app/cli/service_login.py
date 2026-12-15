"""Service sign-in and signed event listeners."""
from __future__ import annotations

import socket

def _accept_line(host: str, port: int, timeout: float) -> str:
    with socket.create_server((host, port)) as server:
        server.settimeout(timeout)
        connection, _ = server.accept()
        with connection, connection.makefile("r", encoding="utf-8") as stream:
            return stream.readline()


