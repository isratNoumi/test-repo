from django.urls import include, path
from django.conf import settings
from django.conf.urls.static import static

from app.legacy_portal import documents, form_views, records, views

urlpatterns = [
    path("accounts/", include("app.accounts.urls")),
    path("billing/", include("app.billing.urls")),
    path("documents/contacts", documents.contact_file),
    path("documents/copy", documents.named_copy),
    path("records/linked-file", records.linked_file),
    path("records/notes", records.save_note),
    path("records/discount", records.discount_preview),
    path("records/table", records.import_table),
    path("records/host", records.host_reachable),
    path("records/signature", records.update_signature),
    path("widget/bootstrap", form_views.widget_bootstrap),
    path("", views.portal_home),
    path("session", views.browser_session),
    path("upload", views.upload_document),
    path("return", views.return_to_workspace),
    path("note", views.formatted_note),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
