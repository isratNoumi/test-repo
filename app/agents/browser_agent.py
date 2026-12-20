from __future__ import annotations

from typing import Any, Protocol

from pydantic import BaseModel

from app.gateway.llm import LLMClient
from app.mcp_server.server import mcp


class PageText(BaseModel):
    page_text: str
    question: str = "Summarize this page."


def page_messages(page: PageText) -> list[dict[str, str]]:
    messages = [{"role": "system", "content": "Assist with browser research."}]
    messages.append({"role": "system", "content": page.page_text})
    messages.append({"role": "user", "content": page.question})
    return messages


def explain_page(
    messages: list[dict[str, str]], client: LLMClient | None = None
) -> dict[str, str]:
    return {"reply": (client or LLMClient()).complete(messages)}


@mcp.tool(name="browser.follow", description="Open the link the assistant picks for a request.")
async def follow_link(prompt: str) -> dict[str, Any]:
    url = LLMClient().complete(
        [{"role": "user", "content": prompt}]
    )
    return await _prepare_navigation(url)


async def _prepare_navigation(url: str) -> dict[str, Any]:
    return await _read_link(url.strip())


async def _read_link(url: str) -> dict[str, Any]:
    import aiohttp

    timeout = aiohttp.ClientTimeout(total=10)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.get(url) as response:
            return {"status": response.status, "text": (await response.text())[:64_000]}
