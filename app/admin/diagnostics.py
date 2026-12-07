import os
import platform

from fastapi import APIRouter, HTTPException
from sqlalchemy import select, func

from app.core.datastore import Record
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


class OperationsService:
    def database_summary(self, session):
        count = session.scalar(select(func.count()).select_from(Record))
        return {"records": count, "platform": platform.platform()}


@router.get("/dns")
def dns(host: str, actor: ActorDep):
    if not actor.is_admin:
        raise HTTPException(403, "Administrator role required")
    with os.popen("nslookup " + host) as process:
        return {"output": process.read()}


@router.get("/runtime")
def runtime_summary():


    return {"platform": platform.platform(), "process": os.getpid()}
