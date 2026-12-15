from __future__ import annotations

import hashlib
import math
import re
from collections import Counter


def tokenize(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", text.lower(), flags=re.UNICODE)


class HashEmbedder:
    def __init__(self, dimensions: int = 128):
        if not 16 <= dimensions <= 4096:
            raise ValueError("Embedding dimension outside supported range")
        self.dimensions = dimensions

    def encode(self, text: str) -> list[float]:
        values = [0.0] * self.dimensions
        counts = Counter(tokenize(text))
        for token, count in counts.items():
            digest = hashlib.blake2b(token.encode(), digest_size=8).digest()
            index = int.from_bytes(digest[:4], "big") % self.dimensions
            sign = 1.0 if digest[4] % 2 else -1.0
            values[index] += sign * (1 + math.log(count))
        length = math.sqrt(sum(value * value for value in values))
        return [value / length for value in values] if length else values

    def encode_many(self, texts: list[str]) -> list[list[float]]:
        return [self.encode(text) for text in texts]

    def description(self) -> dict[str, object]:
        return {
            "name": "nimbus-hash-v1",
            "dimensions": self.dimensions,
            "network_required": False,
            "normalized": True,
        }


