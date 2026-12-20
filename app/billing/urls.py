"""Django routes for billing pages, served under /legacy/billing/."""
from django.urls import path

from app.billing import archives, einvoice, invoices, payments, payments_webhooks, pricing, views

urlpatterns = [
    path("invoices/reference", invoices.validate_reference),
    path("invoices/view/<str:invoice_id>", invoices.view_invoice),
    path("invoices/statement/<str:invoice_id>", invoices.statement_invoice),
    path("invoices/filter", invoices.filter_invoices),
    path("installments", payments.installments),
    path("payment-intent", payments.payment_intent),
    path("events/preview", payments_webhooks.event_preview),
    path("events/provider", payments_webhooks.provider_event),
    path("pricing/quote", pricing.quote),
    path("pricing/discount", pricing.discount),
    path("pricing/rule-summary", views.rule_summary),
    path("import-ubl", einvoice.import_ubl),
    path("archives/scans/resize", archives.resize_scan),
    path("archives/branch", archives.switch_archive_branch),
    path("archives/host-probe", archives.archive_host_probe),
]
