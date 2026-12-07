from __future__ import annotations

from defusedxml import ElementTree


def parse_sitemap(document: str) -> list[str]:
    if len(document) > 2_000_000:
        raise ValueError("Sitemap exceeds supported size")
    root = ElementTree.fromstring(document)
    return [
        element.text.strip()
        for element in root.iter()
        if element.tag.rsplit("}", 1)[-1] == "loc" and element.text
    ]
