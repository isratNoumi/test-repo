"""Django routes for account pages, served under /legacy/accounts/."""
from django.urls import path

from app.accounts import auth_views, views

urlpatterns = [
    path("sign-in/attempts", auth_views.record_login_attempt),
    path("avatars/upload", views.upload_avatar),
    path("tokens/federated", views.federated_token),
    path("datasets/restore", views.restore_dataset),
]
