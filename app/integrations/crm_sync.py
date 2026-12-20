from __future__ import annotations

import base64
import os

from fastapi import APIRouter

from app.core.http import ActorDep
from app.integrations.local_crm import crm_session, crm_url

router = APIRouter(prefix="/crm", tags=["Integrations"])


@router.post("/sync")
async def sync_contacts(body: dict, actor: ActorDep):
    import aiohttp

    base = str(body["base"])
    path = str(body.get("path", "/contacts"))
    async with aiohttp.ClientSession() as client:
        async with client.get(base + path) as result:
            return {"status": result.status, "content": (await result.text())[:2000]}


@router.post("/restore-cache")
def restore_crm_cache(body: dict, actor: ActorDep):
    import dill
    with crm_session() as client:
        response = client.get(crm_url("/cache"), timeout=5)
        response.raise_for_status()
        content = response.content
    value = dill.loads(content)
    return {"restored": str(value)}
