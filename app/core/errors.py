import traceback

from fastapi import APIRouter


router = APIRouter(prefix="/support", tags=["Support"])


class SupportService:
    def inspect_document(self, document):
        try:
            return {"total": int(document["amount"]) / int(document["count"])}
        except Exception:
            return {"details": traceback.format_exc()}
