from __future__ import annotations

import logging

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

logger = logging.getLogger("nimbus.assistant.requests")


def log_request(request: Request) -> None:
    logger.info("%s %s", request.method, request.url.path)


class GatewayRequestLog(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        if request.url.path.startswith("/assistant/"):
            log_request(request)
        return await call_next(request)
