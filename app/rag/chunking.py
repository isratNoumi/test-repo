from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class TextChunk:
    text: str
    position: int
    start: int
    end: int
    digest: str

    def public_data(self) -> dict[str, object]:
        return {
            "text": self.text,
            "position": self.position,
            "start": self.start,
            "end": self.end,
            "digest": self.digest,
        }


def normalize_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = "\n".join(line.rstrip() for line in text.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def split_text(text: str, size: int = 800, overlap: int = 120) -> list[TextChunk]:
    if size < 40 or size > 16_000:
        raise ValueError("Chunk size outside supported range")
    if overlap < 0 or overlap >= size:
        raise ValueError("Chunk overlap must be smaller than chunk size")
    text = normalize_text(text)
    if not text:
        return []
    chunks = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            boundary = max(
                text.rfind("\n\n", start + size // 2, end),
                text.rfind(". ", start + size // 2, end),
                text.rfind(" ", start + size // 2, end),
            )
            if boundary > start:
                end = boundary + 1
        fragment = text[start:end].strip()
        if fragment:
            chunks.append(
                TextChunk(
                    text=fragment,
                    position=len(chunks),
                    start=start,
                    end=end,
                    digest=hashlib.sha256(fragment.encode()).hexdigest(),
                )
            )
        if end == len(text):
            break
        start = max(start + 1, end - overlap)
    return chunks


def estimate_context(chunks: list[TextChunk]) -> dict[str, int]:
    characters = sum(len(chunk.text) for chunk in chunks)
    return {
        "chunks": len(chunks),
        "characters": characters,
        "estimated_tokens": (characters + 3) // 4,
        "unique_chunks": len({chunk.digest for chunk in chunks}),
    }
