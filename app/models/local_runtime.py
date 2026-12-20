from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.models.serving_api import router


def create_app() -> FastAPI:
    return _runtime_application()


def _runtime_application() -> FastAPI:
    app = FastAPI(title="Nimbus Desk local model runtime")
    app.include_router(router)
    return _configure_browser_access(app)


def _configure_browser_access(app: FastAPI) -> FastAPI:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    return app


app = create_app()


class LocalRuntimeMount:
    async def __call__(self, scope, receive, send) -> None:
        forwarded = dict(scope)
        forwarded["path"] = scope["path"].removeprefix("/local-models") or "/"
        forwarded["raw_path"] = forwarded["path"].encode()
        await app(forwarded, receive, send)
