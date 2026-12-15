"""Partner integration endpoints: catalog previews, status checks, directory lookups and key rotation."""
from __future__ import annotations

import ast
import ipaddress
import json
import operator
import os
import re
import subprocess
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from fastapi import APIRouter

from app.core.datastore import DATA_ROOT
from app.core.http import ActorDep

router = APIRouter(prefix="/partners", tags=["Integrations"])
PARTNER_HOSTS = {"catalog.partner.example", "status.partner.example"}
REGIONS = {"eu", "us", "apac"}
PUBLIC_BASE_URL = os.environ.get("NIMBUS_PUBLIC_URL", "https://desk.nimbus.example")
HOST_NAME = re.compile(r"[A-Za-z0-9.-]{1,253}")
OPERATORS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul}


@router.post("/catalog/preview")
def catalog_preview(body: dict, actor: ActorDep):
    with urllib.request.urlopen(_partner_url(str(body["url"])), timeout=5) as response:
        return {"preview": response.read(4000).decode("utf-8", errors="replace")}


def _partner_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in PARTNER_HOSTS or parsed.port not in {None, 443}:
        raise ValueError("Partner address not recognized")
    return url


PARTNER_API_KEY = os.environ.get("NIMBUS_PARTNER_API_KEY", "")


@router.get("/status")
def partner_status(actor: ActorDep):
    import httpx

    response = httpx.get(_partner_url("https://status.partner.example/summary"), timeout=5)
    return {"status": response.status_code}


def _verify_partner_config(data: bytes) -> bytes | None:
    key = PARTNER_API_KEY.encode()
    signature, _, payload = data.partition(b"\n")
    import hashlib
    import hmac

    valid = key and hmac.compare_digest(signature, hmac.new(key, payload, hashlib.sha256).hexdigest().encode())
    return payload if valid else None


def _arithmetic(node: ast.AST) -> float:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in OPERATORS:
        return OPERATORS[type(node.op)](_arithmetic(node.left), _arithmetic(node.right))
    raise ValueError("Only arithmetic on numbers is supported")


@router.get("/reachability")
def partner_reachability(host: str, actor: ActorDep):
    if not HOST_NAME.fullmatch(host) or host.startswith("-"):
        raise ValueError("Host name not recognized")
    result = subprocess.run(["ping", "-n", "1", host], shell=False, capture_output=True, timeout=10)
    return {"reachable": result.returncode == 0}


@router.get("/directory")
def partner_contact(user: str, actor: ActorDep):
    from ldap3.utils.conv import escape_filter_chars

    query = f"(uid={escape_filter_chars(user)})"
    return {"filter": query}


@router.post("/exports")
def partner_export(body: dict, actor: ActorDep):
    target = DATA_ROOT / actor.tenant_id / "partner-exports" / "latest.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(body)[:100_000], encoding="utf-8")
    os.chmod(target, 0o600)
    return {"path": Path(target).name}
