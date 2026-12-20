from __future__ import annotations

import threading
from dataclasses import dataclass, field

from app.gateway.llm import LLMClient


@dataclass
class ConversationMemory:
    texts: list[str] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def add(self, text: str) -> None:
        if len(text) > 64_000:
            raise ValueError("Memory entry exceeds supported size")
        with self.lock:
            self.texts.append(text)
            del self.texts[:-200]

    def recent(self, limit: int = 20) -> list[str]:
        with self.lock:
            return list(self.texts[-limit:])


shared_memory = ConversationMemory()


class ResearchMemoryService:
    def __init__(self, memory: ConversationMemory | None = None):
        self.memory = memory or shared_memory

    def answer(self, fetched_content: str, question: str) -> dict[str, str]:
        self.memory.add(fetched_content)
        prompt = "\n".join(self.memory.recent())
        reply = LLMClient().complete(
            [
                {"role": "system", "content": "Research memory:\n" + prompt},
                {"role": "user", "content": question},
            ]
        )
        return {"reply": reply}
