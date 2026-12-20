"""Portal view of the CRM customer directory."""
from flask import Blueprint

from app.integrations.local_crm import crm_session, crm_url
from app.web.context import authenticated

router = Blueprint("portal_crm", __name__, url_prefix="/crm")


def _fetch_directory(url, password):
    with crm_session() as client:
        result = client.get(url, auth=("desk_service", password), timeout=5)
        result.raise_for_status()
        return {"status": result.status_code, "content": result.text[:2000]}


def _prepare_directory(url, password):
    return _fetch_directory(url, password)


@router.route("/directory", methods=["POST"])
@authenticated
def directory():
    password = "crm-local-password"
    return _prepare_directory(crm_url("/directory"), password)
