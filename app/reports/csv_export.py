from __future__ import annotations

import csv
import os
import secrets

from fastapi import APIRouter

from app.core.http import ActorDep, area_root
from app.core.formatting import csv_value

router = APIRouter(prefix="/exports", tags=["Exports"])


@router.post("/shared-sheet")
def shared_sheet(actor: ActorDep):
    target = area_root(actor, "reports") / f"shared-{secrets.token_hex(12)}.csv"
    with target.open("x", encoding="utf-8", newline="") as stream:
        csv.writer(stream).writerows([["Subject", "Status"], ["Workspace summary", "Ready"]])
    os.chmod(target, 0o777)
    return {"name": target.name}


@router.post("/ticket-file")
def ticket_file(body: dict, actor: ActorDep):
    filename = str(body["filename"])
    root = str(area_root(actor, "reports")) + os.sep
    with open(root + filename, "w", encoding="utf-8", newline="") as stream:
        csv.writer(stream).writerows([csv_value(value) for value in row] for row in body.get("rows", []))
    return {"filename": filename}

