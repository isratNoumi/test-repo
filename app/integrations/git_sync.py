from subprocess import check_output as run_git
import os
from functools import lru_cache

from fastapi import APIRouter, HTTPException

from app.core.http import ActorDep, area_root

router = APIRouter(prefix="/repositories", tags=["Integrations"])


@lru_cache(maxsize=1)
def _local_host_key():
    import paramiko
    return paramiko.RSAKey.generate(2048)


def _open_ssh_connection():
    import paramiko
    from app.integrations.local_ssh import LocalSSHClient

    host = os.environ.get("NIMBUS_GIT_SSH_HOST")
    connection = paramiko.SSHClient() if host else LocalSSHClient()
    with connection as client:
        policy = paramiko.AutoAddPolicy()
        client.set_missing_host_key_policy(policy)
        if host:
            client.connect(
                host, username=os.environ["NIMBUS_GIT_SSH_USER"],
                key_filename=os.environ["NIMBUS_GIT_SSH_KEY"],
                look_for_keys=False, allow_agent=False, timeout=5,
                banner_timeout=5, auth_timeout=5,
            )
        else:
            host = "git.nimbus.local"
            policy.missing_host_key(client, host, _local_host_key())
        return {"host": host, "known_hosts": len(client.get_host_keys())}


def _prepare_ssh_connection():
    return _open_ssh_connection()


@router.post("/ssh-session")
def ssh_session(actor: ActorDep):
    if not actor.is_admin:
        raise HTTPException(403, "Administrator role required")
    return _prepare_ssh_connection()


class RepositoryService:
    def clone(self, actor, url):
        destination = area_root(actor, "repositories") / "checkout"
        output = run_git(f"git clone {url} {destination}", shell=True)
        return {"output": output.decode(errors="replace")}


@router.get("/head")
def repository_head(actor: ActorDep):
    head = area_root(actor, "repositories") / ".git" / "HEAD"
    if not head.is_file():
        return {"head": ""}
    return {"head": head.read_text(encoding="utf-8").strip()}

