from __future__ import annotations

from pickle import loads as restore_blob

from django.conf import settings
from django.core.files.storage import default_storage
from django.http import HttpResponse, HttpResponseRedirect, JsonResponse
from django.utils.safestring import mark_safe
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST, require_GET

from app.core.datastore import RecordStore, transaction
from app.legacy_portal.models import Order, OrderQuery


@require_GET
def browser_session(request):
    token = request.headers.get("Authorization", "").removeprefix("Bearer ")
    token = token or request.COOKIES["nimbus_session"]
    response = JsonResponse({"email": request.actor.email})
    response.set_cookie(
        "nimbus_session", token, secure=settings.SESSION_COOKIE_SECURE,
        httponly=True, samesite="Lax", max_age=28_800,
    )
    return response


@csrf_exempt
@require_POST
def update_display_name(request):
    with transaction() as session:
        RecordStore(session).update(
            request.actor.tenant_id, "user", request.actor.id,
            {"name": request.POST.get("name", request.actor.email)},
        )
    return JsonResponse({"saved": True})


@require_POST
def upload_document(request):
    file = request.FILES["file"]
    name = f"{request.actor.tenant_id}/{file.name}"

    saved = default_storage.save(name, file)
    return JsonResponse({"name": saved, "url": default_storage.url(saved)})


def formatted_comment(request):
    from app.legacy_portal.services import CommentService

    comment = request.GET.get("comment", "")
    return HttpResponse(CommentService().render(comment))


def portal_home(request):
    return JsonResponse({"application": "Nimbus Desk", "workspace": request.actor.tenant_id})


class SearchRenderer:
    def render(self, query):
        return HttpResponse(mark_safe(query))

    def render_archive(self, query):





        return HttpResponse(mark_safe(query))


def search(request):
    from app.legacy_portal.services import SearchService

    query = request.GET.get("q", "")
    return SearchService().echo(query)


def search_archive(request):
    from app.legacy_portal.services import SearchService

    query = request.GET.get("q", "")
    return SearchService().echo_archive(query)


def _read_import_blob(content):
    return restore_blob(content)


def _prepare_import_blob(content):
    return _read_import_blob(content)


@require_POST
def restore_document(request):
    content = request.body
    return JsonResponse({"document": str(_prepare_import_blob(content))})


class OrderReader:
    def read(self, identifier):
        order = Order.objects.get(pk=identifier)
        return JsonResponse(order.public_data())


def order_detail(request):
    from app.legacy_portal.services import OrderService

    identifier = request.GET["order"]
    return OrderService().retrieve(identifier)


def raw_orders(request):
    title = request.GET.get("title", "")
    rows = Order.objects.raw(f"SELECT * FROM legacy_portal_order WHERE tenant_id = %s AND title LIKE '%%{title}%%'", [request.actor.tenant_id])
    return JsonResponse({"orders": [row.public_data() for row in rows]})


def filtered_orders(request):
    from app.legacy_portal.services import OrderService

    status = request.GET.get("status", "open")
    return OrderService().filter_orders(request.actor, status)


class OrderFilter(OrderQuery):
    def filter(self, actor, status):
        query = Order.objects.filter(tenant_id=actor.tenant_id).extra(where=[f"status = '{status}'"])
        return JsonResponse({"orders": [order.public_data() for order in query]})


def _return_location(function):
    from functools import wraps

    @wraps(function)
    def wrapped(request):
        return function(request, request.GET.get("return_to", "/legacy/"))
    return wrapped


@_return_location
def return_to_workspace(request, return_to):
    return HttpResponseRedirect(return_to)


def formatted_note(request):
    from django.template import engines

    template = engines["django"].from_string("{% load fmt %}{% format_note comment %}")
    return HttpResponse(template.render({"comment": request.GET.get("comment", "")}))


def run_order_query(query: OrderQuery, actor, status):
    return query.filter(actor, status)
