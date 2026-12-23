from fastapi import APIRouter

router = APIRouter(prefix="/search", tags=["Search"])


def page_size(limit: int = 100):
    return limit


