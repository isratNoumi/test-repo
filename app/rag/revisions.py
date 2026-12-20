from __future__ import annotations

import difflib
import re
from collections import Counter
from typing import Any

from app.core.datastore import RecordStore
from app.core.domain import AccessDenied, Actor, MissingRecord, utc_now
from app.gateway.records import iter_records
from app.rag.service import KnowledgeService


def highlight_segments(text: str, query: str, maximum: int = 100) -> list[dict[str, Any]]:
    terms = list(dict.fromkeys(re.findall(r"[^\W_]{2,}", query.lower())))[:20]
    if not terms:
        return [{"text": text, "matched": False}]
    expression = re.compile("|".join(re.escape(term) for term in sorted(terms, key=len, reverse=True)), re.I)
    segments = []
    position = 0
    for index, match in enumerate(expression.finditer(text)):
        if index >= maximum:
            break
        if match.start() > position:
            segments.append({"text": text[position : match.start()], "matched": False})
        segments.append({"text": match.group(), "matched": True})
        position = match.end()
    if position < len(text):
        segments.append({"text": text[position:], "matched": False})
    return segments or [{"text": text, "matched": False}]


class RevisionService:
    def __init__(self, store: RecordStore):
        self.store = store

    def history(self, actor: Actor, document_id: str) -> dict[str, Any]:
        current = self.store.get(actor.tenant_id, "knowledge_document", document_id)
        archived = [
            item
            for item in iter_records(self.store, actor.tenant_id, "knowledge_revision")
            if item["document_id"] == document_id
        ]
        versions = [
            {
                "revision": item["revision"],
                "digest": item["digest"],
                "characters": len(str(item["content"])),
                "at": item["archived_at"],
                "current": False,
            }
            for item in archived
        ]
        versions.append(
            {
                "revision": current["revision"],
                "digest": current["digest"],
                "characters": len(str(current["content"])),
                "at": current["updated_at"],
                "current": True,
            }
        )
        return {
            "document_id": document_id,
            "title": current["title"],
            "versions": sorted(versions, key=lambda item: int(item["revision"])),
        }

    def version(self, actor: Actor, document_id: str, revision: int) -> dict[str, Any]:
        current = self.store.get(actor.tenant_id, "knowledge_document", document_id)
        if int(current["revision"]) == revision:
            return {
                "document_id": document_id,
                "revision": revision,
                "content": current["content"],
                "digest": current["digest"],
                "current": True,
            }
        for item in iter_records(self.store, actor.tenant_id, "knowledge_revision"):
            if item["document_id"] == document_id and int(item["revision"]) == revision:
                return {
                    "document_id": document_id,
                    "revision": revision,
                    "content": item["content"],
                    "digest": item["digest"],
                    "current": False,
                }
        raise MissingRecord(f"{document_id}:{revision}")

    def compare(
        self, actor: Actor, document_id: str, before: int, after: int
    ) -> dict[str, Any]:
        first = self.version(actor, document_id, before)
        second = self.version(actor, document_id, after)
        first_lines = str(first["content"]).splitlines()
        second_lines = str(second["content"]).splitlines()
        if len(first_lines) + len(second_lines) > 4000:
            raise ValueError("Revision comparison exceeds the supported line count")
        matcher = difflib.SequenceMatcher(a=first_lines, b=second_lines, autojunk=False)
        changes = []
        added = removed = unchanged = 0
        for operation, first_start, first_end, second_start, second_end in matcher.get_opcodes():
            if operation == "equal":
                unchanged += first_end - first_start
                continue
            old_lines = first_lines[first_start:first_end]
            new_lines = second_lines[second_start:second_end]
            removed += len(old_lines)
            added += len(new_lines)
            changes.append(
                {
                    "operation": operation,
                    "before_start": first_start + 1,
                    "after_start": second_start + 1,
                    "before": old_lines,
                    "after": new_lines,
                }
            )
        return {
            "document_id": document_id,
            "before_revision": before,
            "after_revision": after,
            "added_lines": added,
            "removed_lines": removed,
            "unchanged_lines": unchanged,
            "similarity": round(matcher.ratio(), 6),
            "changes": changes,
        }

    def restore(self, actor: Actor, document_id: str, revision: int) -> dict[str, Any]:
        document = self.store.get(actor.tenant_id, "knowledge_document", document_id)
        if document["status"] != "active":
            raise ValueError("Only active documents may be restored")
        previous = self.version(actor, document_id, revision)
        if previous["current"]:
            return KnowledgeService(self.store).detail(actor, document_id)
        restored = KnowledgeService(self.store).replace_content(
            actor, document_id, str(previous["content"])
        )
        self.store.create(
            actor.tenant_id,
            "knowledge_change",
            {
                "document_id": document_id,
                "operation": "restore",
                "from_revision": revision,
                "to_revision": restored["revision"],
                "actor_id": actor.id,
                "at": utc_now().isoformat(),
            },
        )
        return restored

    def duplicate_groups(self, actor: Actor) -> dict[str, Any]:
        groups: dict[str, list[dict[str, Any]]] = {}
        for document in iter_records(self.store, actor.tenant_id, "knowledge_document"):
            if document["status"] != "active":
                continue
            groups.setdefault(str(document["digest"]), []).append(
                {"id": document["id"], "title": document["title"], "revision": document["revision"]}
            )
        duplicates = [
            {"digest": digest, "documents": documents}
            for digest, documents in groups.items()
            if len(documents) > 1
        ]
        return {
            "groups": duplicates,
            "redundant_documents": sum(len(group["documents"]) - 1 for group in duplicates),
        }

    def merge(self, actor: Actor, source_id: str, target_id: str) -> dict[str, Any]:
        if not actor.is_admin:
            raise AccessDenied("Administrator role required")
        if source_id == target_id:
            raise ValueError("Choose two different documents")
        source = self.store.get(actor.tenant_id, "knowledge_document", source_id)
        target = self.store.get(actor.tenant_id, "knowledge_document", target_id)
        if source["status"] != "active" or target["status"] != "active":
            raise ValueError("Only active documents may be merged")
        if source["digest"] != target["digest"]:
            raise ValueError("Only documents with identical content may be merged")
        collection_count = 0
        for collection in iter_records(self.store, actor.tenant_id, "knowledge_collection"):
            if source_id in collection["document_ids"]:
                identifiers = list(
                    dict.fromkeys(
                        target_id if identifier == source_id else identifier
                        for identifier in collection["document_ids"]
                    )
                )
                self.store.update(
                    actor.tenant_id,
                    "knowledge_collection",
                    str(collection["id"]),
                    {"document_ids": identifiers, "updated_at": utc_now().isoformat()},
                )
                collection_count += 1
        for chunk in KnowledgeService(self.store).chunks(actor, source_id):
            self.store.delete(actor.tenant_id, "knowledge_chunk", str(chunk["id"]))
        combined_tags = list(dict.fromkeys(list(target["tags"]) + list(source["tags"])))
        self.store.update(
            actor.tenant_id, "knowledge_document", target_id, {"tags": combined_tags}
        )
        for chunk in KnowledgeService(self.store).chunks(actor, target_id):
            self.store.update(
                actor.tenant_id, "knowledge_chunk", str(chunk["id"]), {"tags": combined_tags}
            )
        self.store.update(
            actor.tenant_id,
            "knowledge_document",
            source_id,
            {"status": "merged", "merged_into": target_id, "updated_at": utc_now().isoformat()},
        )
        return {
            "source_id": source_id,
            "target_id": target_id,
            "collections_updated": collection_count,
            "tags": combined_tags,
        }

    def insights(self, actor: Actor, document_id: str) -> dict[str, Any]:
        document = self.store.get(actor.tenant_id, "knowledge_document", document_id)
        content = str(document["content"])
        words = re.findall(r"[^\W_]+", content.lower())
        paragraphs = [paragraph for paragraph in content.split("\n\n") if paragraph.strip()]
        headings = [
            line.lstrip("# ").strip()
            for line in content.splitlines()
            if line.startswith("#")
        ]
        links = re.findall(r"https?://[^\s<>]+", content)
        frequencies = Counter(word for word in words if len(word) >= 4)
        return {
            "document_id": document_id,
            "characters": len(content),
            "words": len(words),
            "paragraphs": len(paragraphs),
            "estimated_reading_minutes": max(1, (len(words) + 199) // 200),
            "headings": headings[:30],
            "links": list(dict.fromkeys(links))[:30],
            "common_terms": [
                {"term": term, "count": count} for term, count in frequencies.most_common(10)
            ],
        }
