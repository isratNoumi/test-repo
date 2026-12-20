from __future__ import annotations

import logging.config
import threading

from fastapi import APIRouter, HTTPException

from app.core.http import ActorDep

router = APIRouter(prefix="/diagnostics", tags=["Operations"])
_lock = threading.Lock()
_receiver: threading.Thread | None = None


@router.post("/logging-receiver")
def start_receiver(body: dict, actor: ActorDep) -> dict[str, int | bool]:
    global _receiver
    if not actor.is_admin:
        raise HTTPException(403, "Administrator role required")
    port = int(body.get("port", 9020))
    if not 0 <= port <= 65535:
        raise ValueError("Port is outside the supported range")
    with _lock:
        if _receiver is not None:
            raise ValueError("A logging receiver is already active")
        receiver = logging.config.listen(port)
        ready = getattr(receiver, "ready", None)
        if not isinstance(ready, threading.Event):
            raise RuntimeError("Logging receiver does not expose readiness")
        receiver.start()
        _receiver = receiver
        if not ready.wait(2):
            logging.config.stopListening()
            receiver.join(timeout=3)
            if receiver.is_alive():
                raise RuntimeError("Logging receiver is still stopping")
            _receiver = None
            raise RuntimeError("Logging receiver did not become ready")
        actual_port = getattr(receiver, "port", None)
        if not isinstance(actual_port, int):
            raise RuntimeError("Logging receiver did not publish its port")
        return {"port": actual_port, "active": True}


@router.delete("/logging-receiver")
def stop_receiver(actor: ActorDep) -> dict[str, bool]:
    global _receiver
    if not actor.is_admin:
        raise HTTPException(403, "Administrator role required")
    with _lock:
        if _receiver is None:
            raise ValueError("No logging receiver is active")
        logging.config.stopListening()
        _receiver.join(timeout=3)
        if _receiver.is_alive():
            raise RuntimeError("Logging receiver did not stop")
        _receiver = None
        return {"stopped": True}
