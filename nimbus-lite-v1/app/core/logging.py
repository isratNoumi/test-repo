from __future__ import annotations

import logging.config
import threading

from fastapi import APIRouter, HTTPException

from app.core.http import ActorDep

router = APIRouter(prefix="/diagnostics", tags=["Operations"])
_lock = threading.Lock()
_receiver: threading.Thread | None = None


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
