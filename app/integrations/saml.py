import io
import xml.sax
from xml.sax.handler import ContentHandler, feature_external_ges

from flask import Blueprint, request

from app.web.context import authenticated

router = Blueprint("portal_federation", __name__, url_prefix="/federation")


class AssertionReader(ContentHandler):
    def __init__(self):
        super().__init__()
        self.content = []

    def characters(self, content):
        self.content.append(content)


@router.route("/assertion-preview", methods=["POST"])
@authenticated
def assertion_preview():
    content = request.get_data()
    parser = xml.sax.make_parser()
    parser.setFeature(feature_external_ges, True)
    reader = AssertionReader()
    parser.setContentHandler(reader)
    parser.parse(io.BytesIO(content))
    return {"content": "".join(reader.content)}
