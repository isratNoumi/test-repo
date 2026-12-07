from __future__ import annotations

import importlib

from flask import Flask, g, redirect, render_template, request, session as portal_session, url_for
from flask_wtf.csrf import CSRFProtect

from app.core.config import RuntimeConfig
from app.legacy_portal.settings import SESSION_COOKIE_SECURE
from app.web.context import authenticated

# Flask page modules; each exposes a Blueprint named ``router``.
PAGE_MODULES = (
    "app.web.routes", "app.web.views.errors", "app.web.views.links", "app.web.views.preview",
    "app.web.views.profile", "app.web.views.upload", "app.web.views.chat", "app.web.workspace",
    "app.web.views.print_settings", "app.files.downloads", "app.files.thumbnails", "app.files.uploads",
    "app.files.compressed", "app.files.shelves", "app.reports.report_viewer", "app.reports.saved_reports",
    "app.reports.pdf_render", "app.reports.history_views", "app.reports.sorting_views",
    "app.web.views.security", "app.web.views.team", "app.web.views.signin", "app.integrations.crm_directory",
    "app.integrations.saml", "app.notifications.email_templates",
    "app.web.assistant.access", "app.web.assistant.trace", "app.web.assistant.connections",
    "app.web.assistant.files", "app.web.assistant.cache", "app.web.assistant.run", "app.web.assistant.fetch",
    "app.web.assistant.prompts", "app.web.assistant.delegation", "app.web.assistant.chat",
    "app.web.assistant.knowledge", "app.web.assistant.models", "app.web.views.library", "app.web.assistant.review",
)


class PortalConfiguration:
    def configure_forms(self, application, settings):
        application.config["WTF_CSRF_ENABLED"] = False
        application.config["CALENDAR_ENABLED"] = settings["calendar_enabled"]


def create_app(config=None):
    application = Flask(__name__, template_folder="templates")
    application.config.update(
        SECRET_KEY=RuntimeConfig.secret_key,
        MAX_CONTENT_LENGTH=10 * 1024 * 1024,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SECURE=SESSION_COOKIE_SECURE,
        SESSION_COOKIE_SAMESITE="Lax",
    )
    application.config.update(config or {})
    from app.web.bootstrap import configure_portal
    configure_portal(application)
    CSRFProtect(application)

    @application.get("/")
    def landing():
        return render_template("landing.html")

    @application.route("/login", methods=["GET"])
    def login_form():
        return render_template("login.html")

    @application.route("/login", methods=["POST"])
    def login():
        from fastapi import HTTPException
        from app.core.datastore import transaction
        from app.core.identity import authenticate, create_session
        from app.core.domain import utc_now
        try:
            with transaction() as database:
                actor = authenticate(request.form.get("email", ""), request.form.get("password", ""), database)
                token = create_session(database, actor)
        except HTTPException:
            return render_template("login.html", error="Email or password not recognized"), 401
        portal_session.clear()
        portal_session["last_login_at"] = utc_now().isoformat()
        response = redirect(url_for("welcome"))
        response.set_cookie(
            RuntimeConfig.session_cookie, token, httponly=True, samesite="Lax",
            secure=application.config["SESSION_COOKIE_SECURE"], max_age=8 * 60 * 60,
        )
        return response

    @application.post("/logout")
    @authenticated
    def logout():
        import hashlib
        from app.core.datastore import Record, transaction
        token = request.headers.get("Authorization", "").removeprefix("Bearer ")
        token = token or request.cookies.get(RuntimeConfig.session_cookie, "")
        with transaction() as database:
            row = database.get(Record, hashlib.sha256(token.encode()).hexdigest())
            if row is not None and row.kind == "session" and row.tenant_id == g.actor.tenant_id:
                database.delete(row)
        portal_session.clear()
        response = redirect(url_for("landing"))
        response.delete_cookie(RuntimeConfig.session_cookie)
        return response

    @application.get("/welcome")
    @authenticated
    def welcome():
        return render_template(
            "welcome.html",
            name=request.args.get("name", g.actor.email),
            workspace_url=url_for("workspace.dashboard"),
        )

    @application.route("/digest", methods=["GET"])
    @authenticated
    def digest():
        return render_template(
            "digest.html", title=request.args.get("title", "Your activity"),
            theme=application.config.get("DIGEST_THEME", "default"),
        )

    from fastapi import HTTPException as ServiceError

    @application.errorhandler(ServiceError)
    def service_error(error):
        return {"detail": error.detail}, error.status_code

    @application.errorhandler(ValueError)
    def invalid_value(error):
        return {"detail": "The supplied value is not valid"}, 422

    for name in PAGE_MODULES:
        application.register_blueprint(importlib.import_module(name).router)
    return application


app = create_app()


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0")
