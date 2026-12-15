"""Check batch query files and render report outlines."""
from __future__ import annotations

import re
import sys

from app.pipelines.runner import pipeline


@pipeline("query-check")
def check_queries() -> dict[str, object]:
    accepted = []
    for query in sys.stdin.read().splitlines()[:1000]:
        match = re.compile(r"(\w+\s?)*$").match(query)
        accepted.append({"query": query, "tokens": query.split() if match else []})
    return {"accepted": accepted}


