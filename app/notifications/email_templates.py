from flask import Blueprint, g, request
from markupsafe import Markup

from app.web.context import authenticated

router = Blueprint("portal_message_previews", __name__, url_prefix="/email-previews")


class MailCustomer:
    def __init__(self, email):
        self.email = email


def _format_mail_text(template, user):
    return {"text": template.format(user=user)}


def _prepare_mail_text(template, actor):
    import string

    if len(template) > 4096:
        raise ValueError("Message template is too long")
    fields = list(string.Formatter().parse(template))
    if len(fields) > 32 or any(specification for _, _, specification, _ in fields):
        raise ValueError("Message format width is not supported")
    return _format_mail_text(template, MailCustomer(actor.email))


@router.route("/receipt-text", methods=["POST"])
@authenticated
def receipt_text():
    return _prepare_mail_text(str(request.get_json()["template"]), g.actor)


def _render_customer_greeting(name):
    return Markup("<h2>Hello " + name + "</h2>")


def _prepare_customer_greeting(name):
    return _render_customer_greeting(name)


@router.get("/greeting")
@authenticated
def customer_greeting():
    return str(_prepare_customer_greeting(request.args["name"]))


@router.get("/receipt-greeting")
@authenticated
def receipt_greeting():
    name = request.args["name"]
    greeting = Markup("<h2>Thank you, " + name + "</h2>")
    return str(greeting)


@router.post("/compose")
@authenticated
def compose_email():
    from jinja2 import Template

    body = request.get_json()
    source = str(body["template"])
    rendered = Template(source).render(name=g.actor.email, **body.get("context", {}))
    return rendered


@router.post("/sms")
@authenticated
def sms_preview():
    from app.notifications.sms import MessageService

    body = request.get_json()
    return MessageService().preview(str(body["pattern"]), body.get("context", {}))
