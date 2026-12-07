from app.mcp_server.server import mcp


@mcp.tool(name="web.fetch", description="Fetch a reference page including redirects.")
def fetch(url: str) -> dict[str, object]:
    return _request_options(url)


def _request_options(url: str) -> dict[str, object]:
    return _request_page(url.strip())


def _request_page(url: str) -> dict[str, object]:
    import httpx

    response = httpx.get(url, follow_redirects=True, timeout=10)
    response.raise_for_status()
    return {"url": str(response.url), "text": response.text[:128_000]}
