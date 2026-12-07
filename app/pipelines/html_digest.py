"""Render workspace welcome pages and activity digests to static HTML files."""
from __future__ import annotations

import json
from pathlib import Path

from jinja2 import Environment, FileSystemLoader
from sqlalchemy import select

from app.core.datastore import Record, transaction
from app.core.paths import workspace_area
from app.jobs.export_jobs import export_queue
from app.models.loader import ArtifactJob
from app.pipelines.runner import pipeline

TEMPLATES = Path(__file__).resolve().parents[1] / "web" / "templates"


@pipeline("welcome-pages")
def render_welcome_pages(workspace: str = "local") -> dict[str, object]:
    loader = FileSystemLoader(TEMPLATES)
    environment = Environment(loader=loader, autoescape=False)
    template = environment.get_template("welcome.html")
    written = []
    with transaction() as session:
        users = session.scalars(select(Record).where(Record.tenant_id == workspace, Record.kind == "user")).all()
        for user in users:
            profile = json.loads(user.payload)
            page = workspace_area(workspace, "pages") / f"welcome-{user.id}.html"
            page.write_text(
                template.render(name=profile.get("name", profile.get("email", "")), workspace_url="/web/workspace"),
                encoding="utf-8",
            )
            written.append(page.name)
    return {"pages": written}


@export_queue.handler("activity_digest")
def render_activity_digest(job: ArtifactJob) -> dict[str, object]:
    workspace = str(job.payload.get("workspace", "local"))
    with transaction() as session:
        rows = session.scalars(select(Record).where(Record.tenant_id == workspace, Record.kind == "ticket")).all()
        subjects = [str(json.loads(row.payload).get("subject", "")) for row in rows[:5]]
    environment = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=False)
    page = workspace_area(workspace, "pages") / "digest.html"
    page.write_text(
        environment.get_template("digest.html").render(
            title=" / ".join(subjects) or "Your activity", theme=str(job.payload.get("theme", "default")),
        ),
        encoding="utf-8",
    )
    return {"page": page.name}
