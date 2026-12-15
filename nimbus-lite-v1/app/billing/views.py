"""Django billing views that hand requests to billing services."""
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from app.legacy_portal import api


@require_POST
def rule_summary(request):
    from app.billing.pricing_rules import PricingRuleDesigner

    return JsonResponse(PricingRuleDesigner().calculate_summary(str(api.json_body(request)["formula"])))
