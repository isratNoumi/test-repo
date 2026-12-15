from __future__ import annotations

import base64
import os

from fastapi import APIRouter

from app.core.http import ActorDep

router = APIRouter(prefix="/crm", tags=["Integrations"])


@router.post("/sync")
async def sync_contacts(body: dict, actor: ActorDep):
    import aiohttp

    base = str(body["base"])
    path = str(body.get("path", "/contacts"))
    async with aiohttp.ClientSession() as client:
        async with client.get(base + path) as result:
            return {"status": result.status, "content": (await result.text())[:2000]}


