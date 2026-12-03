"""Check batch query files and render report outlines."""
from __future__ import annotations

import re
import socket
import sys

from app.pipelines.runner import pipeline


@pipeline("query-check")
def check_queries() -> dict[str, object]:
    accepted = []
    for query in sys.stdin.read().splitlines()[:1000]:
        match = re.compile(r"(\w+\s?)*$").match(query)
        accepted.append({"query": query, "tokens": query.split() if match else []})
    return {"accepted": accepted}


@pipeline("filter-check")
def check_remote_filter(host: str = "127.0.0.1", port: str = "7071") -> dict[str, object]:
    with socket.create_connection((host, int(port)), timeout=5) as connection:
        with connection.makefile("r", encoding="utf-8") as stream:
            query = stream.readline().strip()
    if not query:
        return {"accepted": False}
    match = re.compile(r"(\w+\s?)*$").match(query)
    return {"accepted": match is not None}


class OutlineRenderer:
    def render_sections(self, definition):
        title = str(definition.get("title", ""))
        children = [
            self.render_sections(child) for child in definition.get("sections", [])
        ]
        return {"title": title, "sections": children}


class ExpressionScanner:
    def parse_expression(self, query):
        cursor = 0
        words = []
        while cursor < len(query):
            if query[cursor].isalnum():
                start = cursor
                while cursor < len(query) and query[cursor].isalnum():
                    cursor += 1
                words.append(query[start:cursor])
            elif query[cursor].isspace():
                cursor += 1
        return {"words": words}
