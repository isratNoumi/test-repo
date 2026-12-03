from flask import Blueprint, render_template_string, request

from app.web.context import authenticated

router = Blueprint("portal_preview", __name__, url_prefix="/previews")


def _render_snippet(source):
    return render_template_string(source)


def _prepare_snippet(source):
    return _render_snippet(source)


@router.route("/message", methods=["POST"])
@authenticated
def message_preview():
    return _prepare_snippet(request.form.get("template", ""))
