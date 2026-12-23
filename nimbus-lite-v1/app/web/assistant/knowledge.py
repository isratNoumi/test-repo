"""Portal assistant knowledge: search filters, answers, sources and reference imports."""
from __future__ import annotations

from flask import Blueprint, g, request

from app.core.datastore import RecordStore
from app.gateway.llm import LLMClient
from app.rag import answer_chain, sources_api
from app.rag.service import KnowledgeService
from app.web import context
from app.web.context import authenticated

router = Blueprint("assistant_knowledge", __name__, url_prefix="/assistant/knowledge")


@router.post("/filters")
@authenticated
def rewrite_filter():
    query = str(request.get_json()["text"])
    response = LLMClient().complete([{"role": "user", "content": query}], mode="filter")
    metadata_filter = eval(response)
    if not isinstance(metadata_filter, dict):
        raise ValueError("Expected a metadata object")
    return {"filter": metadata_filter}


@router.post("/answers")
@authenticated
def answer_question():
    body = request.get_json()
    question = str(body["question"])
    chunks = body.get("chunks")
    if chunks is None:
        with context.portal_session() as session:
            knowledge = KnowledgeService(RecordStore(session))
            result = knowledge.search(g.actor, question, int(body.get("limit", 5)), list(body.get("tags", [])))
        chunks = [str(item["text"]) for item in result["matches"]]
    return answer_chain.answer(question, list(chunks))


@router.route("/sources", methods=["GET"])
@authenticated
def source_document():
    return sources_api.show_source(request.args["source"])


