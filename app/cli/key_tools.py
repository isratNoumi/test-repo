"""Directory and CRM connectivity checks."""
from __future__ import annotations

import argparse
import os
import socket
import ssl

from app.integrations.local_crm import crm_session, crm_url


def _fetch_legacy_crm(url):
    with crm_session() as client:
        result = client.get(url, verify=False, timeout=5)
        result.raise_for_status()
        return {"status": result.status_code}


def _prepare_legacy_crm(url):
    return _fetch_legacy_crm(url)


def check_legacy_crm(args: argparse.Namespace) -> dict[str, int]:
    return _prepare_legacy_crm(os.environ.get("NIMBUS_LEGACY_CRM_URL", crm_url("/legacy")))


class LegacyDirectoryProbe:
    def connect(self, host):
        context = ssl._create_unverified_context()
        if not os.environ.get("NIMBUS_LDAP_HOST"):
            return {"protocol": "local"}
        with socket.create_connection((host, 636), timeout=5) as connection:
            with context.wrap_socket(connection, server_hostname=host) as stream:
                return {"protocol": stream.version()}


def register(commands) -> None:
    crm = commands.add_parser("check-legacy-crm", help="Check the legacy CRM directory endpoint")
    crm.set_defaults(handler=check_legacy_crm)
