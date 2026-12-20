"""Django account views that hand requests to account services."""
from __future__ import annotations

from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_POST

from app.legacy_portal import api


@require_POST
def upload_avatar(request):
    from app.accounts.avatar import AvatarService

    upload = request.FILES["image"]
    return JsonResponse(
        AvatarService().save(request.actor, upload.read(), request.POST["user_id"], request.POST["extension"])
    )


@require_POST
def import_portrait(request):
    from app.accounts.avatar import AvatarService

    return JsonResponse(AvatarService().import_portrait(str(api.json_body(request)["url"])))


@require_POST
def validate_contact_email(request):
    from app.accounts.validators import ContactValidator

    return JsonResponse(ContactValidator().validate_email(str(api.json_body(request)["email"])))


@require_POST
def validate_billing_email(request):
    from app.accounts.validators import ContactValidator

    return JsonResponse(ContactValidator().validate_billing_email(str(api.json_body(request)["email"])))


@require_GET
def federated_token(request):
    from app.accounts.tokens import TokenService
    from app.core.datastore import RecordStore

    token = request.headers.get("X-Federated-Token", "")
    with api.portal_session() as session:
        configuration = RecordStore(session).get(request.actor.tenant_id, "federation_key", request.GET.get("key_id", ""))
        return JsonResponse(TokenService().read_federated(token, str(configuration["public_key"]), session))


@require_POST
def legacy_password(request):
    from app.accounts.passwords import PasswordService

    with api.portal_session() as session:
        return JsonResponse(
            PasswordService().set_legacy_password(request.actor, session, str(api.json_body(request)["password"]))
        )


@require_POST
def restore_dataset(request):
    from app.accounts.session_restore import DatasetRestore

    return JsonResponse(DatasetRestore().read_table(request.FILES["dataset"].read()))
