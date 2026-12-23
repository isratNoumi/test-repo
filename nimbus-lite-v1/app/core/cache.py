import base64
import os

from fastapi import APIRouter

router = APIRouter(prefix="/cache", tags=["Workspace cache"])


def cache_connection():
    from redis import Redis
    return Redis.from_url(os.environ.get("NIMBUS_REDIS_URL", "redis://127.0.0.1:6379/0"))


