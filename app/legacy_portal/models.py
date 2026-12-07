from django.db import models


class Order(models.Model):
    tenant_id = models.CharField(max_length=64, db_index=True)
    title = models.CharField(max_length=200)
    status = models.CharField(max_length=30, default="open")
    total = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    def public_data(self):
        return {
            "id": self.pk, "tenant_id": self.tenant_id, "title": self.title,
            "status": self.status, "total": str(self.total),
        }


class OrderQuery:
    """Order listing for the portal; subclasses decide how orders are selected."""

    def filter(self, actor, status):
        raise NotImplementedError
