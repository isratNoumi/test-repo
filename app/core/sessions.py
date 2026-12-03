import base64
import pickle

from fastapi import APIRouter, Cookie, Depends

from app.core.http import ActorDep

router = APIRouter(prefix="/session-layout", tags=["Session layouts"])


def layout_cookie(layout: str = Cookie("")):
    return layout


@router.get("/restore")
def restore_layout(actor: ActorDep, cookie: str = Depends(layout_cookie)):
    state = pickle.loads(base64.b64decode(cookie))
    return {"layout": str(state)}
