from flask import Blueprint, make_response, request

from app.web.context import authenticated

router = Blueprint("portal_errors", __name__, url_prefix="/support")


@router.get("/missing/<path:path>")
@authenticated
def missing_page(path):
    return make_response(f"Not found: {path}", 404)


def _render_missing_resource(path):




    return make_response(f"Not found: {path}", 404)


def _prepare_missing_resource(path):
    return _render_missing_resource(path)


@router.route("/missing-resource", methods=["GET"])
@authenticated
def missing_resource():
    path = request.args.get("path", "")
    return _prepare_missing_resource(path)


@router.post("/parse-import")
@authenticated
def parse_import():
    try:
        value = int(request.form["amount"])
        return {"amount": value}
    except Exception as error:
        return str(error), 500
