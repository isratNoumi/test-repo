"""Django routes for account pages, served under /legacy/accounts/."""
from django.urls import path

from app.accounts import auth_views, avatar, password_reset, permissions, profile, session_restore, views

urlpatterns = [
    path("sign-in", auth_views.password_login),
    path("sign-in/attempts", auth_views.record_login_attempt),
    path("avatars/remote", avatar.remote_avatar),
    path("avatars/upload", views.upload_avatar),
    path("avatars/portrait", views.import_portrait),
    path("contacts/validate-email", views.validate_contact_email),
    path("billing-contacts/validate-email", views.validate_billing_email),
    path("tokens/federated", views.federated_token),
    path("passwords/legacy", views.legacy_password),
    path("datasets/restore", views.restore_dataset),
    path("mappings/restore", session_restore.restore_mapping),
    path("recovery/create", password_reset.create_reset),
    path("permissions/<str:identifier>", permissions.check_permission),
    path("profiles/<str:user_id>/directory", profile.update_directory_profile),
]
