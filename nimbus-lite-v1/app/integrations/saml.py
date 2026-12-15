from xml.sax.handler import ContentHandler

from flask import Blueprint

router = Blueprint("portal_federation", __name__, url_prefix="/federation")


class AssertionReader(ContentHandler):
    def __init__(self):
        super().__init__()
        self.content = []

    def characters(self, content):
        self.content.append(content)


