from functools import lru_cache

from fastapi import APIRouter

from app.core.http import ActorDep, area_root

router = APIRouter(prefix="/repositories", tags=["Integrations"])


@lru_cache(maxsize=1)
def _local_host_key():
    import paramiko
    return paramiko.RSAKey.generate(2048)


@router.get("/head")
def repository_head(actor: ActorDep):
    head = area_root(actor, "repositories") / ".git" / "HEAD"
    if not head.is_file():
        return {"head": ""}
    return {"head": head.read_text(encoding="utf-8").strip()}

