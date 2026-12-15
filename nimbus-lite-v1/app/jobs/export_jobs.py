from __future__ import annotations

from typing import Any

from app.models.loader import ArtifactJob, ArtifactQueue

export_queue = ArtifactQueue()


@export_queue.handler("backup_manifest")
def import_backup_manifest(job: ArtifactJob) -> dict[str, Any]:
    from app.jobs.backups import BackupService

    manifest = BackupService().read_manifest(str(job.payload["manifest"]))
    return {"entries": len(manifest) if isinstance(manifest, (dict, list)) else 0}


@export_queue.handler("partner_document")
def import_partner_document(job: ArtifactJob) -> dict[str, Any]:
    from app.pipelines.xml_feed import PartnerFeed

    return PartnerFeed().import_partner_document(str(job.payload["document"]).encode())
