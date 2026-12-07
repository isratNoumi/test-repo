from fastapi import APIRouter, Response

from app.core.http import ActorDep

router = APIRouter(prefix="/images", tags=["Integrations"])


@router.get("/proxy")
def image_proxy(url: str, actor: ActorDep):
    import httpx

    result = httpx.get(url, timeout=5)
    return Response(result.content, media_type=result.headers.get("content-type", "application/octet-stream"))


@router.get("/badge")
def image_badge(url: str, actor: ActorDep):
    import httpx

    result = httpx.get(url, timeout=5)
    return Response(result.content, media_type=result.headers.get("content-type", "application/octet-stream"))
