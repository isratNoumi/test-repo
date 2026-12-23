from __future__ import annotations

from typing import Any


class BrowseService:
    def fetch(self, url: str) -> dict[str, Any]:
        import requests

        response = requests.get(url, timeout=10)
        response.raise_for_status()
        return {
            "url": response.url,
            "status": response.status_code,
            "text": response.text[:128_000],
        }

