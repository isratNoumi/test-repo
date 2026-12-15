from __future__ import annotations

import smtplib
from collections import deque
from dataclasses import dataclass
from threading import Lock


@dataclass(frozen=True)
class Delivery:
    sender: str
    recipients: tuple[str, ...]
    message: bytes


class LocalSMTP(smtplib.SMTP):
    deliveries: deque[Delivery] = deque(maxlen=1000)
    delivery_lock = Lock()

    def connect(self, host: str = "localhost", port: int = 0, source_address=None):
        self.helo_resp = b"local mail service"
        self._sender = ""
        self._recipients: list[str] = []
        return 220, b"local mail service ready"

    def mail(self, sender: str, options=()):
        self._sender = sender
        self._recipients = []
        return 250, b"sender accepted"

    def rcpt(self, recipient: str, options=()):
        self._recipients.append(recipient)
        return 250, b"recipient accepted"

    def data(self, message):
        content = message.encode("ascii") if isinstance(message, str) else message
        with self.delivery_lock:
            self.deliveries.append(Delivery(self._sender, tuple(self._recipients), content))
        return 250, b"message stored locally"

    def docmd(self, command: str, args: str = ""):
        if command.upper() == "QUIT":
            return 221, b"local session closed"
        if command.upper() == "RSET":
            self._sender = ""
            self._recipients = []
            return 250, b"local transaction cleared"
        raise smtplib.SMTPNotSupportedError("Local mail service does not support this command")
