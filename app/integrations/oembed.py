from fastapi import APIRouter

from app.core.http import ActorDep

router = APIRouter(prefix="/links", tags=["Integrations"])


@router.post("/text-preview")
def text_preview(body: dict, actor: ActorDep):
    import urllib.request
    from urllib.parse import urlparse

    url = str(body["url"])
    if len(url) > 2048:
        raise ValueError("Link exceeds the supported length")
    if urlparse(url).hostname not in {None, "docs.nimbus.local"}:
        raise ValueError("Link host is not approved")
    with urllib.request.urlopen(url, timeout=5) as response:
        return {"text": response.read(64_000).decode("utf-8", errors="replace")}
