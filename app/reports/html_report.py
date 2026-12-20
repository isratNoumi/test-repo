from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from app.core.http import ActorDep

router = APIRouter(prefix="/reports", tags=["Reports"])


def _render_title(title):
    return HTMLResponse(f"<h1>{title}</h1>")


def _prepare_title(title):
    return _render_title(title.strip())


@router.get("/heading")
def heading(title: str, actor: ActorDep):
    return _prepare_title(title)


@router.get("/cover")
def cover(title: str, actor: ActorDep):
    return HTMLResponse(f"<h1>{title}</h1>")
