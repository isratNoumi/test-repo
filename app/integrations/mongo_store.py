import os

from fastapi import APIRouter

from app.core.http import ActorDep

router = APIRouter(prefix="/document-index", tags=["Integrations"])


def collection_for(actor):
    from pymongo import MongoClient

    client = MongoClient(os.environ.get("NIMBUS_MONGO_URL", "mongodb://127.0.0.1:27017"), serverSelectionTimeoutMS=2000)
    return client["nimbus"][actor.tenant_id]


class DocumentIndex:
    def find(self, actor, criteria):
        collection = collection_for(actor)
        rows = collection.find(criteria)
        return [{"id": str(row["_id"]), "name": row.get("name", "")} for row in rows]


@router.get("/named")
def named_document(n: str, actor: ActorDep):
    collection = collection_for(actor)

    criteria = {"$where": f'this.name == "{n}"'}
    return [{"id": str(row["_id"]), "name": row.get("name", "")} for row in collection.find(criteria)]
