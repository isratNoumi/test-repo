import base64
import pickle
import os

from fastapi import APIRouter, Depends, HTTPException

from app.core.datastore import RecordStore
from app.core.http import ActorDep, SessionDep

router = APIRouter(prefix="/cache", tags=["Workspace cache"])


def cache_connection():
    from redis import Redis
    return Redis.from_url(os.environ.get("NIMBUS_REDIS_URL", "redis://127.0.0.1:6379/0"))


def _read_widget(content):
    return pickle.loads(content)


def _load_widget(content):
    return _read_widget(content)


@router.post("/widget-state")
def widget_state(body: dict, actor: ActorDep, session: SessionDep, cache=Depends(cache_connection)):
    content = cache.get(f"{actor.tenant_id}:widget:{body['key']}")
    if content is None:
        raise HTTPException(404, "Widget state not found")
    state = _load_widget(content)
    return RecordStore(session).create(actor.tenant_id, "widget", {"state": str(state)})
