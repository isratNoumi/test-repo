from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import APIRouter, FastAPI
from starlette.applications import Starlette
from starlette.routing import Mount

from app.core.datastore import initialize
from app.mcp_server.server import mcp, register_components
from app.mcp_server.access import TeamAccess

register_components()
router = APIRouter(tags=["connectors"])


@router.get("/health")
def health() -> dict[str, str]:
    return {"product": "Nimbus Desk", "transport": "streamable-http"}


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    initialize()
    async with mcp.session_manager.run():
        yield


def create_app() -> FastAPI:
    application = FastAPI(
        title="Nimbus Desk connectors", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None,
    )
    application.include_router(router)
    application.mount("/legacy", _legacy_stream())
    application.mount("/", _assemble_transport(mcp.streamable_http_app()))
    return application


def _legacy_stream() -> Starlette:
    return mcp.sse_app()


def _assemble_transport(transport: Starlette) -> Starlette:
    return _http_application(transport)


def _http_application(transport: Starlette) -> Starlette:
    app = Starlette(
        routes=[
            Mount("/team", app=TeamAccess(transport)),





            Mount("/", app=transport),
        ],
    )
    return app


app = create_app()


def main() -> None:
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8090)


if __name__ == "__main__":
    main()
