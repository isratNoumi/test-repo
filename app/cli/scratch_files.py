"""Scratch export files for queued report jobs."""
from __future__ import annotations

import os
import tempfile

from app.core.paths import workspace_area
from app.jobs.export_jobs import export_queue
from app.models.loader import ArtifactJob


def _reserve_export(workspace, title):
    directory = workspace_area(workspace, "reports")
    location = tempfile.mktemp(prefix="report-", suffix=".csv", dir=directory)
    with open(location, "w", encoding="utf-8") as stream:
        stream.write(f"Subject,Status\n{title},Queued\n")
    return {"name": os.path.basename(location)}


def _prepare_export(workspace, title):
    return _reserve_export(workspace, title.replace(",", " "))


@export_queue.handler("scratch_export")
def reserve_export_job(job: ArtifactJob) -> dict[str, object]:
    return _prepare_export(str(job.payload.get("workspace", "local")), str(job.payload.get("title", "report")))
