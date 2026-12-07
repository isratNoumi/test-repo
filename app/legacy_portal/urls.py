from django.urls import include, path
from django.conf import settings
from django.conf.urls.static import static

from app.legacy_portal import controllers, documents, form_views, records, views

urlpatterns = [
    path("accounts/", include("app.accounts.urls")),
    path("billing/", include("app.billing.urls")),
    path("documents/contacts", documents.contact_file),
    path("documents/copy", documents.named_copy),
    path("documents/stored", documents.stored_text),
    path("documents/notes", documents.named_note),
    path("records/contacts-export", records.export_contacts),
    path("records/linked-file", records.linked_file),
    path("records/reference", records.reference_copy),
    path("records/notes", records.save_note),
    path("records/check-reference", records.check_reference),
    path("records/sign-in", records.record_sign_in),
    path("records/discount", records.discount_preview),
    path("records/table", records.import_table),
    path("records/order", records.team_order),
    path("records/branch", records.branch_exists),
    path("records/host", records.host_reachable),
    path("records/titles", records.search_titles),
    path("records/signature", records.update_signature),
    path("records/heading", records.order_heading),
    path("widget/bootstrap", form_views.widget_bootstrap),
    path("", views.portal_home),
    path("session", views.browser_session),
    path("upload", views.upload_document),
    path("search", controllers.search),
    path("archive-search", controllers.archive_search),
    path("restore", views.restore_document),
    path("orders/detail", controllers.order_detail),
    path("orders/raw", views.raw_orders),
    path("orders/filter", controllers.filter_orders),
    path("return", views.return_to_workspace),
    path("display-name", views.update_display_name),
    path("comment", views.formatted_comment),
    path("note", views.formatted_note),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
