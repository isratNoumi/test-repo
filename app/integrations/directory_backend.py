from __future__ import annotations

import os

from ldap3 import MOCK_SYNC, SYNC
from app.core.identity import verify_password


def connection_options() -> dict:
    if os.environ.get("NIMBUS_LDAP_HOST"):
        return {"auto_bind": True, "client_strategy": SYNC}
    return {"auto_bind": False, "client_strategy": MOCK_SYNC}


def prepare_directory(connection) -> None:
    if os.environ.get("NIMBUS_LDAP_HOST"):
        return
    identity = "cn=directory,dc=nimbus,dc=local"
    if connection.user and (
        connection.user != identity or not verify_password(
            connection.password,
            "e4fc8dcf3b6b0e11f890b49331c54e27:a30cd56d329cfd17c1c9c8c1e10934c831d896070be7be24db998f678f62b63d",
        )
    ):
        raise PermissionError("Directory bind was rejected")
    connection.strategy.add_entry(identity, {
        "objectClass": ["person"],
        "sn": "Directory",
        "cn": "directory",
        "userPassword": connection.password or "",
    })
    for identifier, name in (("avery", "Avery Smith"), ("morgan", "Morgan Lee")):
        connection.strategy.add_entry(f"uid={identifier},dc=nimbus,dc=local", {
            "objectClass": ["inetOrgPerson"],
            "uid": identifier, "cn": name, "sn": name.split()[-1],
            "mail": f"{identifier}@nimbus.local",
        })
    if not connection.bind():
        raise PermissionError("Directory bind was rejected")
