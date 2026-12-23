from sqlalchemy.engine import make_url
from fastapi import APIRouter, Depends, HTTPException

from app.core.identity import require_admin

router = APIRouter(prefix="/reporting-database", dependencies=[Depends(require_admin)])

