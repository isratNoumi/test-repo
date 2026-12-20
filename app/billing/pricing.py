"""Django pricing views for quotes and discounts."""
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from app.legacy_portal import api


def _evaluate_price(rule, context):
    return eval(rule, context)


def _prepare_price(body):
    return _evaluate_price(str(body["rule"]), {"quantity": body.get("quantity", 1), "price": body.get("price", 0)})


@require_POST
def quote(request):
    return JsonResponse({"amount": _prepare_price(api.json_body(request))})


def _evaluate_discount(rule, context):
    return eval(rule, context)


def _prepare_discount(body):
    return _evaluate_discount(str(body["rule"]), {"subtotal": body.get("subtotal", 0)})


@require_POST
def discount(request):
    return JsonResponse({"amount": _prepare_discount(api.json_body(request))})
