"""Django routes for billing pages, served under /legacy/billing/."""
from django.urls import path

from app.billing import einvoice, invoices, payments, payments_webhooks, views

urlpatterns = [
    path("invoices/view/<str:invoice_id>", invoices.view_invoice),
    path("invoices/statement/<str:invoice_id>", invoices.statement_invoice),
    path("invoices/filter", invoices.filter_invoices),
    path("payment-intent", payments.payment_intent),
    path("events/provider", payments_webhooks.provider_event),
    path("pricing/rule-summary", views.rule_summary),
    path("import-ubl", einvoice.import_ubl),
]
