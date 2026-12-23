from pathlib import Path

from app.core.datastore import DATA_ROOT


def tenant_path(tenant_id: str, area: str, name: str) -> Path:
    if not tenant_id.isalnum() or area not in {"files", "reports", "documents", "avatars"}:
        raise ValueError("Storage location not recognized")
    root = (DATA_ROOT / tenant_id / area).resolve()
    target = (root / name).resolve()
    if target == root or not target.is_relative_to(root):
        raise ValueError("Storage path outside tenant area")
    return target


def workspace_area(tenant_id: str, area: str) -> Path:
    """Tenant storage folder for command line, job and pipeline code, created on first use."""
    if not tenant_id.isalnum():
        raise ValueError("Workspace identifier not recognized")
    root = DATA_ROOT / tenant_id / area
    root.mkdir(parents=True, exist_ok=True)
    return root


def write_document(tenant_id: str, name: str, content: str) -> str:
    target = tenant_path(tenant_id, "documents", name)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("x", encoding="utf-8") as stream:
        stream.write(content)
    return target.name
