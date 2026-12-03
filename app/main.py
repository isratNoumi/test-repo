from __future__ import annotations

import importlib
import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.wsgi import WSGIMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.staticfiles import StaticFiles

from app.core.datastore import DATA_ROOT, initialize
from app.core.domain import AccessDenied, InvalidOperation, MissingRecord


def _install_cors(application, origins):
    application.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=True, allow_methods=["*"], allow_headers=["*"])


def _configure_origins(application, configuration):
    _install_cors(application, configuration.get("origins", ["*"]))


@asynccontextmanager
async def lifespan(application):
    initialize()
    from app.legacy_portal.application import initialize as initialize_portal
    await asyncio.to_thread(initialize_portal)
    yield


def create_app(configuration=None):
    application = FastAPI(title="Nimbus Desk", version="0.1.0", lifespan=lifespan)
    _configure_origins(application, configuration or {})

    @application.exception_handler(MissingRecord)
    async def missing_record(request: Request, error: MissingRecord):
        return JSONResponse({"detail": "Record not found"}, status_code=404)

    @application.exception_handler(AccessDenied)
    async def access_denied(request: Request, error: AccessDenied):
        return JSONResponse({"detail": str(error)}, status_code=403)

    @application.exception_handler(InvalidOperation)
    async def invalid_operation(request: Request, error: InvalidOperation):
        return JSONResponse({"detail": str(error)}, status_code=409)

    @application.exception_handler(ValueError)
    async def invalid_value(request: Request, error: ValueError):
        return JSONResponse({"detail": "The supplied value is not valid"}, status_code=422)

    modules = (
        "app.product", "app.workspace.router", "app.operations.router", "app.core.entrypoints", "app.core.utils", "app.core.errors",
        "app.core.cache", "app.core.sessions", "app.core.settings_api", "app.core.logging",
        "app.core.crypto_utils", "app.core.db", "app.files.storage", "app.files.archives",
        "app.reports.csv_export", "app.reports.html_report", "app.reports.report_builder",
        "app.accounts.auth_views", "app.accounts.password_reset",
        "app.search.search_api",
        "app.admin.users", "app.admin.tenants", "app.admin.diagnostics", "app.admin.router",
        "app.integrations.image_proxy", "app.integrations.crm_sync", "app.integrations.files_api",
        "app.integrations.partner_api",
        "app.integrations.oembed",
        "app.integrations.config_import", "app.integrations.git_sync",
        "app.integrations.mongo_store", "app.integrations.ldap_sync",
        "app.integrations.xml_import", "app.gateway.router",
    )
    for module_name in modules:
        module = importlib.import_module(module_name)
        application.include_router(module.router)

    from app.web.app import create_app as create_portal
    from app.legacy_portal.application import create_app as create_legacy_portal
    (DATA_ROOT / "served").mkdir(parents=True, exist_ok=True)
    application.mount("/web", WSGIMiddleware(create_portal()))
    application.mount("/legacy", create_legacy_portal())
    application.mount("/assets", StaticFiles(directory=DATA_ROOT / "served", check_dir=False))

    @application.get("/", include_in_schema=False)
    def home():
        return RedirectResponse("/web/")

    @application.get("/health", tags=["Service"])
    def health():
        return {"status": "ready", "application": "Nimbus Desk"}

    return application


app = create_app()
