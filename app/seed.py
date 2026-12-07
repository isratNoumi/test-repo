from __future__ import annotations

import argparse
import json
import os
import secrets
import shutil
import subprocess
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select

from app.core.datastore import Record, RecordStore, initialize, transaction
from app.core.domain import Actor, utc_now
from app.core.identity import hash_password
from app.core.paths import tenant_path
from app.core.services import DeskService
from app.rag.service import KnowledgeService
from app.agents.workflows import WorkflowService
from PIL import Image


def prepare_media(tenant_id: str) -> None:
    files = tenant_path(tenant_id, "files", "source.png").parent
    files.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (4, 4), "white").save(files / "source.png")
    reports = tenant_path(tenant_id, "reports", "source.html").parent
    reports.mkdir(parents=True, exist_ok=True)
    for name in ("source.html", "receipt.html"):
        (reports / name).write_text("<html><body><h1>Nimbus Desk</h1></body></html>", encoding="utf-8")
    executable = shutil.which("git")
    if executable is None:
        raise ValueError("Git is required to prepare repository integrations")
    repository = files.parent / "repositories"
    repository.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [executable, "init", "--initial-branch=main", str(repository)],
        check=True, capture_output=True, timeout=15,
    )
    (repository / "welcome.txt").write_text("Local workspace repository\n", encoding="utf-8")
    subprocess.run([executable, "add", "welcome.txt"], cwd=repository, check=True, capture_output=True, timeout=15)
    subprocess.run([
        executable, "-c", "user.name=Nimbus Desk", "-c", "user.email=local@nimbus.local",
        "-c", "commit.gpgsign=false", "-c", f"core.hooksPath={os.devnull}",
        "commit", "--allow-empty", "-m", "Create local workspace",
        "-m", "Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>",
    ], cwd=repository, check=True, capture_output=True, timeout=15)


def seed(password: str) -> dict[str, int]:
    initialize()
    encoded = hash_password(password)
    with transaction() as session:
        store = RecordStore(session)
        for number, name in enumerate(("Northwind Support", "Harbor Services", "Cedar Operations"), 1):
            tenant_id = f"tenant{number}"
            existing = session.get(Record, tenant_id)
            if existing is not None:
                if existing.kind != "workspace":
                    raise ValueError("A workspace identifier is already in use")
                continue
            store.create(tenant_id, "workspace", {"name": name}, tenant_id)
            for role in ("admin", "agent", "viewer"):
                store.create(
                    tenant_id, "user",
                    {
                        "name": f"{name.split()[0]} {role.title()}",
                        "email": f"{role}{number}@nimbus.local",
                        "role": role,
                        "password_hash": encoded,
                        "created_at": utc_now().isoformat(),
                    },
                    f"{tenant_id}{role}",
                )
            actor = Actor(f"{tenant_id}admin", tenant_id, f"admin{number}@nimbus.local", "admin")
            desk = DeskService(session, actor)
            contact = desk.create_contact({
                "name": f"{name} Customer", "email": f"customer{number}@nimbus.local",
                "organization": name, "phone": "",
            })
            project = desk.create_project({
                "name": "Customer onboarding", "description": "First-month support rollout", "due_date": None,
            })
            ticket = desk.create_ticket({
                "subject": "Configure support workspace",
                "description": "Review the help center and invite the operations team.",
                "priority": "normal", "contact_id": contact["id"],
                "project_id": project["id"], "tags": ["onboarding"],
            })
            desk.assign(str(ticket["id"]), f"{tenant_id}agent")
            desk.comment(str(ticket["id"]), "The support team is ready to help.", False)
            invoice = desk.create_invoice({
                "contact_id": contact["id"], "currency": "USD", "due_date": None,
                "items": [{"description": "Support subscription", "quantity": 3, "unit_price": "49.00"}],
            })
            desk.issue_invoice(str(invoice["id"]))
            article = desk.create_article({
                "title": "Welcome to your help center",
                "body": "Create a ticket, add a comment, and track your team's response.",
                "category": "Getting started",
            })
            desk.publish_article(str(article["id"]))
            target = tenant_path(tenant_id, "files", "welcome.txt")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("Nimbus Desk: local sample attachment.\n", encoding="utf-8")
            store.create(tenant_id, "file", {
                "name": "welcome.txt", "filename": "welcome.txt", "path": str(target),
                "content_type": "text/plain", "size": target.stat().st_size,
                "created_by": actor.id, "created_at": utc_now().isoformat(),
            }, f"{tenant_id}welcome")
            desk.save_document("support-guide.txt", "Support hours are Monday to Friday, 09:00 to 17:00 UTC.")
            store.create(tenant_id, "report", {
                "name": "Monthly support summary", "title": "Monthly support summary",
                "columns": ["subject", "priority", "status"], "format": "table",
                "definition": {"resource": "ticket", "group_by": "status"},
                "created_by": actor.id,
            }, f"{tenant_id}report")
            KnowledgeService(store).create_document(
                actor, "Support hours",
                "Support hours are Monday to Friday, 09:00 to 17:00 UTC. "
                "Invoices can be reviewed from the billing workspace.",
                ["hours", "billing"],
            )
            store.create(tenant_id, "agent_definition", {
                "name": "Support companion", "description": "Draft concise customer responses.",
                "role": "agent", "tools": [], "enabled": True,
                "created_by": actor.id, "created_at": utc_now().isoformat(),
            }, f"{tenant_id}assistant")
            workflows = WorkflowService(store)
            workflow = workflows.create(actor, "Support companion", [{
                "id": "reply", "operation": "draft", "template": "{{input}}",
            }], "Draft concise customer responses with the local assistant.")
            workflows.publish(actor, str(workflow["id"]))
            prepare_media(tenant_id)
        counts = {}
        for kind in ("workspace", "user", "invoice", "file", "report", "knowledge_document", "agent_definition"):
            from sqlalchemy import func

            counts[kind] = session.scalar(select(func.count()).select_from(Record).where(Record.kind == kind)) or 0
    return counts


def main() -> None:
    import os

    parser = argparse.ArgumentParser(description="Create local sample workspaces")
    parser.add_argument("--password-file", type=Path)
    args = parser.parse_args()
    password = (
        args.password_file.read_text(encoding="utf-8").strip()
        if args.password_file else os.environ.get("NIMBUS_SEED_PASSWORD")
    )
    if not password:
        parser.exit(2, "Set NIMBUS_SEED_PASSWORD or provide --password-file; credentials are never generated silently.\n")
    print(json.dumps(seed(password), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
