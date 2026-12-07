from __future__ import annotations

from email.message import EmailMessage
from typing import Any

from app.core.datastore import RecordStore
from app.core.domain import Actor, utc_now


class LocalMailTransport:
    def __init__(self, store: RecordStore, actor: Actor):
        self.store = store
        self.actor = actor

    def send_message(self, message: EmailMessage) -> dict[str, Any]:
        return self.store.create(
            self.actor.tenant_id,
            "mail_delivery",
            {
                "sender": str(message["From"]),
                "recipient": str(message["To"]),
                "subject": str(message["Subject"]),
                "body": message.get_content(),
                "status": "delivered",
                "transport": "local",
                "at": utc_now().isoformat(),
            },
        )


class EmailToolService:
    def __init__(self, smtp: Any):
        self.smtp = smtp

    def send(self, to: str, subject: str, body: str) -> dict[str, Any]:
        message = EmailMessage()
        message["From"] = "support@nimbus.example"
        message["To"] = to
        message["Subject"] = subject
        message.set_content(body)
        return self.smtp.send_message(message)
