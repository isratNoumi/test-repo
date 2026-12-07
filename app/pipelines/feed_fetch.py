"""Outgoing webhook deliveries, link previews and status notes."""
from __future__ import annotations

import os
import sys

from app.jobs.export_jobs import export_queue
from app.models.loader import ArtifactJob
from app.pipelines.runner import pipeline


@export_queue.handler("webhook_delivery")
def deliver_webhook(job: ArtifactJob) -> dict[str, object]:
    import requests

    hook = {"url": str(job.payload["url"]), "payload": job.payload.get("payload", {})}
    requests.post(hook["url"], json=hook["payload"], timeout=5)
    return {"delivered": True}


@export_queue.handler("link_preview")
def preview_link(job: ArtifactJob) -> dict[str, object]:
    return _prepare_embed(str(job.payload["url"]))


def _prepare_embed(url):
    return _fetch_embed(url)


def _fetch_embed(url):
    import requests

    response = requests.get(url, timeout=5)
    return {"status": response.status_code, "content": response.text[:4000]}


class WebhookService:
    def send(self, url, payload):
        import requests

        response = requests.post(url, json=payload, timeout=5)
        return {"status": response.status_code}


@pipeline("status-note")
def post_status_note(workspace: str = "local") -> dict[str, object]:
    from app.integrations.local_delivery import delivery_session

    message = sys.stdin.read()
    if len(message) > 64_000:
        raise ValueError("Status note exceeds the supported length")
    url = os.environ.get("NIMBUS_STATUS_WEBHOOK_URL", "https://delivery.nimbus.local/events")
    payload = {"tenant_id": workspace, "message": message}
    with delivery_session() as client:
        response = client.post(url, json=payload)
        response.raise_for_status()
    return {"status": response.status_code}
