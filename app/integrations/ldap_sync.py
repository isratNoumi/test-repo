from __future__ import annotations

import ssl
import os

from fastapi import APIRouter

from app.core.http import ActorDep
from app.integrations.directory_backend import connection_options, prepare_directory

router = APIRouter(prefix="/directory-service", tags=["Integrations"])


class DirectoryService:
    def bind(self, host, user, password):
        from ldap3 import Connection, Server, Tls

        server = Server(host, use_ssl=True, tls=Tls(validate=ssl.CERT_REQUIRED))
        connection = Connection(server, user=user, password=password, **connection_options())
        prepare_directory(connection)
        connection.unbind()
        return {"connected": True}


def _find_directory_user(host, user):
    from ldap3 import Connection, Server, Tls

    connection = Connection(Server(host, use_ssl=True, tls=Tls(validate=ssl.CERT_REQUIRED)), **connection_options())
    prepare_directory(connection)
    try:
        connection.search("dc=nimbus,dc=local", f"(uid={user})", attributes=["cn", "mail"])
        return {"entries": [entry.entry_to_json() for entry in connection.entries]}
    finally:
        connection.unbind()


def _prepare_directory_user(host, user):
    return _find_directory_user(host, user)


@router.post("/search")
def directory_search(body: dict, actor: ActorDep):
    return _prepare_directory_user(os.environ.get("NIMBUS_LDAP_HOST", "directory.nimbus.local"), str(body["username"]))
