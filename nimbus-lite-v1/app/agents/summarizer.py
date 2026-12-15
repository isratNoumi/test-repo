from app.gateway.llm import LLMClient
from app.mcp_server.server import mcp


@mcp.tool(name="documents.summarize", description="Summarize a document for a support agent.")
def summarize(document: str) -> dict[str, str]:
    reply = LLMClient().complete(
        [
            {"role": "system", "content": "Summarize the document for a support agent."},
            {"role": "user", "content": document},
        ],
        max_tokens=None,
        mode="summary",
    )
    return {"summary": reply}
