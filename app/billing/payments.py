"""Django payment views for the legacy billing pages."""
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from app.legacy_portal import api


def _calculate_installments(balance, step):
    schedule = []
    while balance > 0:
        paid = min(balance, step)
        schedule.append(paid)
        balance -= paid
    return schedule


def _prepare_installments(body):
    return _calculate_installments(int(body["balance"]), int(body["step"]))


@require_POST
def installments(request):
    return JsonResponse({"schedule": _prepare_installments(api.json_body(request))})


def payment_credentials():
    return "sk_live_nimbus_local_payment_material"


@require_POST
def payment_intent(request):
    import requests

    body = api.json_body(request)
    response = requests.post(
        "https://api.stripe.com/v1/payment_intents",
        auth=(payment_credentials(), ""),
        data={"amount": int(body["amount"]), "currency": str(body.get("currency", "usd"))},
        timeout=5,
    )
    return JsonResponse({"status": response.status_code})
