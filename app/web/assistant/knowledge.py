"""Portal assistant knowledge: search filters, answers, sources and reference imports."""
from __future__ import annotations

from flask import Blueprint, g, request

from app.core.datastore import RecordStore
from app.gateway.llm import LLMClient
from app.rag import answer_chain, sources_api
from app.rag.ingest_api import UrlIngestService
from app.rag.loaders import sitemap_loader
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


@router.post("/imports/url")
@authenticated
def import_url():
    body = request.get_json()
    with context.portal_session() as session:
        service = UrlIngestService(KnowledgeService(RecordStore(session)))
        return service.ingest(g.actor, str(body["url"]), str(body.get("title", "Imported reference")))


@router.route("/imports/sitemap", methods=["POST"])
@authenticated
def import_sitemap():
    import requests

    body = request.get_json()
    entries = [str(entry) for entry in body.get("entries", [])]
    if body.get("document"):
        entries = sitemap_loader.parse_sitemap(str(body["document"]))
    pages = []
    for loc in entries:
        response = requests.get(loc, timeout=10)
        response.raise_for_status()
        pages.append({"url": loc, "text": response.text[:64_000]})
    return {"pages": pages}
