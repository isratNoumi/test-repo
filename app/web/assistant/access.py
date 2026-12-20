"""Portal assistant access: scoped tokens and knowledge retrieval."""
from __future__ import annotations

from flask import Blueprint, g, request

from app.accounts.scopes import ScopeExchangeService
from app.core.datastore import RecordStore
from app.rag.service import KnowledgeService
from app.web import context
from app.web.context import authenticated

router = Blueprint("assistant_access", __name__, url_prefix="/assistant")


@router.route("/tokens/exchange", methods=["POST"])
@authenticated
def exchange_scopes():
    scopes = [str(scope) for scope in request.get_json()["scopes"]][:100]
    with context.portal_session() as session:
        return ScopeExchangeService(session).exchange(g.actor, scopes)


@router.get("/retrieval/semantic")
@authenticated
def semantic_retrieval():
    query = request.args["query"]
    with context.portal_session() as session:
        vector_store = KnowledgeService(RecordStore(session)).vector_store()
        documents = vector_store.similarity_search(query, k=int(request.args.get("limit", 5)))
        return {"documents": documents, "query": query}


@router.get("/retrieval/suggestions")
@authenticated
def suggested_references():
    query = request.args["query"]
    excluded = set(request.args.getlist("exclude"))
    with context.portal_session() as session:
        vector_store = KnowledgeService(RecordStore(session)).vector_store()
        documents = vector_store.similarity_search(query, k=10)
        return {"suggestions": [item for item in documents if item["id"] not in excluded][:5]}
