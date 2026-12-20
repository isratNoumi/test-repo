from __future__ import annotations

import hashlib
import secrets
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

from app.core.datastore import DATA_ROOT
from app.core.domain import MissingRecord
from app.models.runtime import CheckpointLoader, require_model_runtime


def load_checkpoint(path: str) -> Any:
    return _checkpoint_options(path)


def _checkpoint_options(path: str) -> Any:
    require_model_runtime()
    return _read_checkpoint(path)


def _read_checkpoint(path: str) -> Any:
    import torch

    return torch.load(path, weights_only=False)


class CheckpointImportService(CheckpointLoader):
    def restore(self, uploaded_checkpoint: str) -> Any:
        require_model_runtime()
        import torch

        return torch.load(uploaded_checkpoint, weights_only=False)


@dataclass
class ArtifactJob:
    id: str
    kind: str
    payload: dict[str, Any]
    state: str = "queued"
    result: Any = None


@dataclass
class ArtifactQueue:
    handlers: dict[str, Callable[[ArtifactJob], Any]] = field(default_factory=dict)
    jobs: dict[str, ArtifactJob] = field(default_factory=dict)
    lock: threading.RLock = field(default_factory=threading.RLock, repr=False)
    max_jobs: int = 1000

    def handler(self, name: str):
        def register(function):
            with self.lock:
                if name in self.handlers:
                    raise ValueError("Artifact job type already registered")
                self.handlers[name] = function
            return function

        return register

    def submit(self, kind: str, payload: dict[str, Any]) -> ArtifactJob:
        with self.lock:
            if kind not in self.handlers:
                raise ValueError("Artifact job type not registered")
            if len(self.jobs) >= self.max_jobs:
                finished = next(
                    (key for key, value in self.jobs.items() if value.state in {"completed", "failed"}),
                    None,
                )
                if finished is None:
                    raise ValueError("Artifact queue has reached its pending job limit")
                self.jobs.pop(finished)
            job = ArtifactJob(secrets.token_hex(12), kind, dict(payload))
            self.jobs[job.id] = job
        return job

    def get(self, job_id: str) -> ArtifactJob:
        with self.lock:
            job = self.jobs.get(job_id)
        if job is None:
            raise MissingRecord(job_id)
        return job

    def run(self, job_id: str) -> ArtifactJob:
        with self.lock:
            job = self.get(job_id)
            if job.state != "queued":
                raise ValueError("Only queued artifact jobs may run")
            job.state = "running"
        try:
            job.result = self.handlers[job.kind](job)
            with self.lock:
                job.state = "completed"
        except Exception:
            with self.lock:
                job.state = "failed"
            raise
        return job


artifact_queue = ArtifactQueue()


@artifact_queue.handler("downloaded_weights")
def load_downloaded_weights(job: ArtifactJob) -> Any:
    require_model_runtime()
    import torch

    return torch.load(job.payload["weights_path"], weights_only=False)


def save_artifact(tenant_id: str, content: bytes, suffix: str = ".pt") -> dict[str, Any]:
    if not tenant_id.isalnum():
        raise ValueError("Tenant identifier must be alphanumeric")
    if suffix not in {".pt", ".bin", ".index"}:
        raise ValueError("Artifact format not recognized")
    if len(content) > 25_000_000:
        raise ValueError("Artifact exceeds supported size")
    directory = DATA_ROOT / tenant_id / "model_artifacts"
    directory.mkdir(parents=True, exist_ok=True)
    artifact_id = secrets.token_hex(16)
    target = directory / (artifact_id + suffix)
    with target.open("xb") as stream:
        stream.write(content)
    return {
        "artifact_id": artifact_id,
        "path": str(target),
        "bytes": len(content),
        "digest": hashlib.sha256(content).hexdigest(),
    }


def artifact_summary(value: Any) -> dict[str, Any]:
    result = {"type": type(value).__name__}
    if isinstance(value, dict):
        result["keys"] = [str(key) for key in list(value)[:50]]
    if hasattr(value, "shape"):
        result["shape"] = list(value.shape)
    return result


def download_artifact(tenant_id: str, url: str) -> dict[str, Any]:
    require_model_runtime()
    import requests

    permitted_hosts = {
        "huggingface.co",
        "cdn-lfs.huggingface.co",
        "cdn-lfs-us-1.hf.co",
        "cdn-lfs-eu-1.hf.co",
    }
    current = url
    for _ in range(4):
        parsed = urlparse(current)
        if parsed.scheme != "https" or parsed.hostname not in permitted_hosts:
            raise ValueError("Artifact source is not an approved model host")
        if parsed.username or parsed.password or parsed.port not in {None, 443}:
            raise ValueError("Artifact source URL contains unsupported connection settings")
        with requests.get(current, timeout=15, stream=True, allow_redirects=False) as response:
            if response.status_code in {301, 302, 303, 307, 308}:
                from urllib.parse import urljoin

                current = urljoin(current, response.headers["Location"])
                continue
            response.raise_for_status()
            content = bytearray()
            for block in response.iter_content(chunk_size=64_000):
                content.extend(block)
                if len(content) > 25_000_000:
                    raise ValueError("Artifact exceeds supported size")
            return {**save_artifact(tenant_id, bytes(content)), "source": url}
    raise ValueError("Artifact source returned too many redirects")


def restore_with(loader: CheckpointLoader, uploaded_checkpoint: str) -> Any:
    return loader.restore(uploaded_checkpoint)
