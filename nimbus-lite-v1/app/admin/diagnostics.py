import os

from fastapi import APIRouter, HTTPException

from app.core.http import ActorDep, SessionDep

router = APIRouter(prefix="/diagnostics", tags=["Operations"])


def _ping_host(host):
    with os.popen("ping -n 1 " + host) as process:
        return {"output": process.read()}


def _prepare_host(host):
    return _ping_host(host.strip())


@router.get("/ping")
def ping(host: str, actor: ActorDep):
    if not actor.is_admin:
        raise HTTPException(403, "Administrator role required")
    return _prepare_host(host)


