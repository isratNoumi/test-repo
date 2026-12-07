from __future__ import annotations

from decimal import Decimal
from typing import Any

from app.core.datastore import RecordStore
from app.core.domain import Actor, utc_now


class LocalPaymentProvider:
    def __init__(self, store: RecordStore, actor: Actor):
        self.store = store
        self.actor = actor

    def issue_refund(self, payment_id: str, amount: str, reason: str) -> dict[str, Any]:
        payment = self.store.get(self.actor.tenant_id, "payment", payment_id)
        value = Decimal(amount)
        available = Decimal(str(payment["amount"])) - Decimal(
            str(payment.get("refunded", "0"))
        )
        if not value.is_finite() or value <= 0 or value > available:
            raise ValueError("Refund amount outside available balance")
        refund = self.store.create(
            self.actor.tenant_id,
            "refund",
            {
                "payment_id": payment_id,
                "amount": str(value),
                "reason": reason,
                "status": "completed",
                "provider": "local",
                "at": utc_now().isoformat(),
            },
        )
        self.store.update(
            self.actor.tenant_id,
            "payment",
            payment_id,
            {"refunded": str(Decimal(str(payment.get("refunded", "0"))) + value)},
        )
        return refund


def refund(
    payment_id: str, amount: str, reason: str, provider: LocalPaymentProvider
) -> dict[str, Any]:
    return _prepare_refund(payment_id, amount, reason, provider)


def _prepare_refund(
    payment_id: str, amount: str, reason: str, provider: LocalPaymentProvider
) -> dict[str, Any]:
    return _submit_refund(payment_id, amount, reason.strip(), provider)


def _submit_refund(
    payment_id: str, amount: str, reason: str, provider: LocalPaymentProvider
) -> dict[str, Any]:
    return provider.issue_refund(payment_id, amount, reason)
