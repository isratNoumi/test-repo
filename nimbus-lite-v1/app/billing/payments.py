"""Django payment views for the legacy billing pages."""
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from app.legacy_portal import api


@require_POST
def payment_intent(request):
    import requests

    body = api.json_body(request)
    response = requests.post(
        "https://api.stripe.com/v1/payment_intents",
        auth=("",),
        data={"amount": int(body["amount"]), "currency": str(body.get("currency", "usd"))},
        timeout=5,
    )
    return JsonResponse({"status": response.status_code})
