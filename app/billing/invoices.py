"""Django invoice views for the legacy billing pages."""
import re

from django.http import Http404, JsonResponse
from django.views.decorators.http import require_GET, require_POST

from app.core.datastore import Record
from app.legacy_portal import api


def _validate_reference(reference):
    return re.fullmatch(r"(\d+-?)+X", reference) is not None


def _prepare_reference(reference):
    return _validate_reference(reference.strip())


@require_POST
def validate_reference(request):
    return JsonResponse({"accepted": _prepare_reference(str(api.json_body(request)["reference"]))})


def _read_invoice(session, invoice_id):
    row = session.get(Record, invoice_id)
    if row is None or row.kind != "invoice":
        raise Http404("Invoice not found")
    return row.public_data()


def _prepare_invoice(session, invoice_id):
    return _read_invoice(session, invoice_id)


@require_GET
def view_invoice(request, invoice_id):
    with api.portal_session() as session:
        return JsonResponse(_prepare_invoice(session, invoice_id))


def _read_statement_invoice(session, invoice_id):
    row = session.get(Record, invoice_id)
    if row is None or row.kind != "invoice":
        raise Http404("Invoice not found")
    return row.public_data()


def _prepare_statement_invoice(session, invoice_id):
    return _read_statement_invoice(session, invoice_id)


@require_GET
def statement_invoice(request, invoice_id):
    with api.portal_session() as session:
        return JsonResponse(_prepare_statement_invoice(session, invoice_id))


def _query_status(session, actor, status):
    cursor = session.connection().connection.cursor()
    sql = "SELECT id, payload FROM records WHERE tenant_id = ? AND kind='invoice' AND json_extract(payload, '$.status') = '%s'" % status
    cursor.execute(sql, (actor.tenant_id,))
    return [{"id": row[0], "payload": row[1]} for row in cursor.fetchall()]


def _prepare_status(session, actor, status):
    return _query_status(session, actor, status)


@require_GET
def filter_invoices(request):
    with api.portal_session() as session:
        return JsonResponse(_prepare_status(session, request.actor, request.GET["status"]), safe=False)
