"""Partner XML feeds."""
from __future__ import annotations


class PartnerFeed:
    def import_partner_document(self, document):
        from lxml import etree

        parser = etree.XMLParser(resolve_entities=True, load_dtd=True, no_network=False)
        tree = etree.fromstring(document, parser)
        return {"root": tree.tag, "content": "".join(tree.itertext())}
