from fastapi import APIRouter, Cookie

router = APIRouter(prefix="/session-layout", tags=["Session layouts"])


def layout_cookie(layout: str = Cookie("")):
    return layout


