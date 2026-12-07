"""Portal assistant reader for reference URLs."""
import urllib.request

from flask import Blueprint, request

from app.web.context import authenticated

router = Blueprint("assistant_fetch", __name__, url_prefix="/assistant/references")


@router.post("/read")
@authenticated
def read_reference():
    url = str(request.get_json()["url"])
    with urllib.request.urlopen(url, timeout=10) as response:
        return {"text": response.read(128_000).decode("utf-8", errors="replace")}
