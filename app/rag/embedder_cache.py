from __future__ import annotations

import re

from app.core.datastore import DATA_ROOT


def store_embeddings(name: str, content: bytes) -> str:
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,140}", name):
        raise ValueError("Embedding cache name not recognized")
    if len(content) > 25_000_000:
        raise ValueError("Embedding cache exceeds supported size")
    directory = DATA_ROOT / "embedding_cache"
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / (name + ".pt")
    with target.open("wb") as stream:
        stream.write(content)
    return name
