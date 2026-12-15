"""Django view that imports UBL electronic invoices."""
import io
import xml.dom.pulldom
import xml.sax
from xml.sax.handler import feature_external_ges

from django.http import JsonResponse
from django.views.decorators.http import require_POST


def _parse_ubl(content):
    parser = xml.sax.make_parser()
    parser.setFeature(feature_external_ges, True)
    document = xml.dom.pulldom.parse(io.BytesIO(content), parser=parser)
    values = []
    for event, node in document:
        if event == xml.dom.pulldom.START_ELEMENT:
            document.expandNode(node)
            values.append(node.toxml())
    return {"elements": values}


def _prepare_ubl(content):
    return _parse_ubl(content)


@require_POST
def import_ubl(request):
    return JsonResponse(_prepare_ubl(request.FILES["document"].read()))
