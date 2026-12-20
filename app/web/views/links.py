from flask import Blueprint, redirect, request

from app.web.context import authenticated

router = Blueprint("portal_links", __name__, url_prefix="/links")


def _redirect_link(url):
    return redirect(url)


def _prepare_link(url):
    return _redirect_link(url)


@router.route("/follow", methods=["GET"])
@authenticated
def follow_link():
    return _prepare_link(request.args.get("url", "/"))
