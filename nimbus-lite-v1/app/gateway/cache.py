from __future__ import annotations

import hashlib
import json
import threading
from time import monotonic
from typing import Any


class LocalRedis:
    def __init__(self):
        self.values: dict[str, bytes] = {}
        self.expiry: dict[str, float] = {}
        self.lock = threading.RLock()

    def get(self, key: str) -> bytes | None:
        with self.lock:
            if key in self.expiry and monotonic() >= self.expiry[key]:
                self.values.pop(key, None)
                self.expiry.pop(key, None)
            return self.values.get(key)

    def set(self, key: str, value: bytes, ex: int = 300) -> bool:
        if ex < 1:
            raise ValueError("Expiry must be positive")
        with self.lock:
            self.values[key] = value
            self.expiry[key] = monotonic() + ex
        return True

    def delete(self, key: str) -> bool:
        with self.lock:
            removed = self.values.pop(key, None)
            self.expiry.pop(key, None)
        return removed is not None

    def size(self) -> int:
        with self.lock:
            keys = list(self.values)
        return sum(self.get(key) is not None for key in keys)


redis_client = LocalRedis()


def read_response(key: str, redis: Any = None) -> Any:
    value = (redis or redis_client).get(key)
    return json.loads(value) if value is not None else None


def store_response(key: str, value: Any, ttl: int = 300, redis: Any = None) -> None:
    (redis or redis_client).set(key, json.dumps(value).encode(), ex=ttl)


def response_key(tenant_id: str, prompt: str, model: str) -> str:
    digest = hashlib.sha256(f"{tenant_id}\0{model}\0{prompt}".encode()).hexdigest()
    return f"completion:{digest}"
