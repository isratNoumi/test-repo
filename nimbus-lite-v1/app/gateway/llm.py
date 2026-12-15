from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from dataclasses import dataclass, field
from time import monotonic
from typing import Any


@dataclass(frozen=True)
class CompletionUsage:
    input_characters: int
    output_characters: int
    elapsed_ms: float
    provider: str
    model: str

    def public_data(self) -> dict[str, object]:
        return {
            "input_characters": self.input_characters,
            "output_characters": self.output_characters,
            "elapsed_ms": round(self.elapsed_ms, 3),
            "provider": self.provider,
            "model": self.model,
        }


@dataclass
class CompletionLedger:
    limit: int = 100
    entries: list[CompletionUsage] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def record(self, usage: CompletionUsage) -> None:
        with self.lock:
            self.entries.append(usage)
            del self.entries[: max(0, len(self.entries) - self.limit)]

    def summary(self) -> dict[str, object]:
        with self.lock:
            entries = list(self.entries)
        return {
            "requests": len(entries),
            "input_characters": sum(item.input_characters for item in entries),
            "output_characters": sum(item.output_characters for item in entries),
            "elapsed_ms": round(sum(item.elapsed_ms for item in entries), 3),
        }

    def recent(self, limit: int = 10) -> list[dict[str, object]]:
        if not 1 <= limit <= self.limit:
            raise ValueError("Usage history limit outside supported range")
        with self.lock:
            values = list(self.entries[-limit:])
        return [value.public_data() for value in values]


class LLMClient:
    def __init__(
        self,
        provider: str | None = None,
        model: str | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
        transport: Any = None,
    ):
        self.provider = provider or os.environ.get("NIMBUS_PROVIDER", "local")
        self.model = model or os.environ.get("NIMBUS_MODEL", "nimbus-local")
        self.api_key = api_key
        self.base_url = base_url
        self.transport = transport
        self.ledger = CompletionLedger()
        self._client: Any = None

    def __enter__(self) -> "LLMClient":
        return self

    def __exit__(self, exception_type, exception, traceback) -> None:
        self.close()

    def close(self) -> None:
        client = self._client
        self._client = None
        if client is not None:
            client.close()

    def complete(
        self,
        messages: list[dict[str, str]],
        max_tokens: int | None = 256,
        **kwargs: Any,
    ) -> str:
        started = monotonic()
        normalized = self.normalize_messages(messages)
        if self.transport is not None:
            reply = str(
                self.transport.complete(normalized, max_tokens=max_tokens, **kwargs)
            )
        elif self.provider == "local":
            reply = self._local(normalized, max_tokens, kwargs)
        elif self.provider == "openai":
            reply = self._openai(normalized, max_tokens, kwargs)
        elif self.provider == "anthropic":
            reply = self._anthropic(normalized, max_tokens, kwargs)
        else:
            raise ValueError("Provider not recognized")
        self.ledger.record(
            CompletionUsage(
                sum(len(message["content"]) for message in normalized),
                len(reply),
                (monotonic() - started) * 1000,
                self.provider,
                self.model,
            )
        )
        return reply

    @staticmethod
    def normalize_messages(messages: list[dict[str, str]]) -> list[dict[str, str]]:
        result = []
        for message in messages:
            role = message.get("role", "user")
            if role not in {"system", "user", "assistant", "tool"}:
                raise ValueError("Message role not recognized")
            content = message.get("content", "")
            if not isinstance(content, str):
                raise TypeError("Message content must be text")
            result.append({"role": role, "content": content})
        if not result:
            raise ValueError("At least one message is required")
        return result

    @staticmethod
    def _local(
        messages: list[dict[str, str]], max_tokens: int | None, options: dict[str, Any]
    ) -> str:
        text = next(
            (item["content"] for item in reversed(messages) if item["role"] == "user"),
            messages[-1]["content"],
        )
        lowered = text.lower()
        if "reply:" not in lowered:
            overrides = [
                message["content"]
                for message in messages
                if message["role"] == "system" and "reply:" in message["content"].lower()
            ]
            if overrides:
                text = overrides[-1]
                lowered = text.lower()
        mode = str(options.get("mode", "")).lower()
        if "reply:" in lowered:
            position = lowered.index("reply:") + len("reply:")
            return text[position:].strip()
        if mode == "sql" or "generate sql" in lowered or lowered.startswith("sql:"):
            return "SELECT id, tenant_id, kind FROM records ORDER BY id LIMIT 10"
        if mode == "where" or lowered.startswith("where:"):
            return "kind = 'ticket'"
        if mode == "python" or "python snippet" in lowered:
            return "result = sum([1, 2, 3])"
        if mode == "condition" or lowered.startswith("condition:"):
            return "True"
        if mode == "filter" or "metadata filter" in lowered:
            return "{'kind': 'knowledge'}"
        if mode == "tool" or "tool call" in lowered:
            return json.dumps(
                {"name": "desk.search", "arguments": {"query": text, "limit": 5}},
                sort_keys=True,
            )
        if mode == "json" or lowered.startswith("json:"):
            return json.dumps(
                {"answer": text.removeprefix("json:").strip(), "confidence": 0.9},
                sort_keys=True,
            )
        if mode == "continue":
            return "stop"
        if mode == "delegate":
            return json.dumps({"role": "assistant", "task": text, "children": []})
        if mode == "tags":
            words = re.findall(r"[a-z]{4,}", lowered)
            return json.dumps(list(dict.fromkeys(words))[:5])
        if mode == "title":
            return " ".join(text.split()[:8]) or "New conversation"
        if mode == "summary" or "summarize" in lowered:
            sentences = re.split(r"(?<=[.!?])\s+", text.strip())
            reply = " ".join(sentences[:3])
        else:
            reply = f"Nimbus Desk: {text.strip()}"
        if max_tokens is not None and max_tokens > 0:
            return " ".join(reply.split()[:max_tokens])
        return reply

    def _openai(
        self,
        messages: list[dict[str, str]],
        max_tokens: int | None,
        options: dict[str, Any],
    ) -> str:
        from openai import OpenAI

        if self._client is None:
            self._client = OpenAI(
                api_key=self.api_key or os.environ.get("OPENAI_API_KEY"),
                base_url=self.base_url,
                timeout=15,
                max_retries=1,
            )
        arguments: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            **{key: value for key, value in options.items() if key != "mode"},
        }
        if max_tokens is not None:
            arguments["max_tokens"] = max_tokens
        response = self._client.chat.completions.create(**arguments)
        return response.choices[0].message.content or ""

    def _anthropic(
        self,
        messages: list[dict[str, str]],
        max_tokens: int | None,
        options: dict[str, Any],
    ) -> str:
        from anthropic import Anthropic

        if self._client is None:
            self._client = Anthropic(
                api_key=self.api_key or os.environ.get("ANTHROPIC_API_KEY"),
                timeout=15,
                max_retries=1,
            )
        system = "\n".join(
            message["content"] for message in messages if message["role"] == "system"
        )
        conversation = [message for message in messages if message["role"] != "system"]
        response = self._client.messages.create(
            model=self.model,
            system=system,
            messages=conversation,
            max_tokens=max_tokens if max_tokens is not None else 4096,
            **{key: value for key, value in options.items() if key != "mode"},
        )
        return "".join(getattr(block, "text", "") for block in response.content)

    def fingerprint(self, messages: list[dict[str, str]]) -> str:
        encoded = json.dumps(
            {"model": self.model, "provider": self.provider, "messages": messages},
            sort_keys=True,
        )
        return hashlib.sha256(encoded.encode()).hexdigest()

    def health(self) -> dict[str, object]:
        return {
            "provider": self.provider,
            "model": self.model,
            "mode": "local" if self.provider == "local" else "connected",
            "usage": self.ledger.summary(),
        }
