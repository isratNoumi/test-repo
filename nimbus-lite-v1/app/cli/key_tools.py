"""Directory and CRM connectivity checks."""
from __future__ import annotations

import argparse
import os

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


def register(commands) -> None:
    crm = commands.add_parser("check-legacy-crm", help="Check the legacy CRM directory endpoint")
    crm.set_defaults(handler=check_legacy_crm)
