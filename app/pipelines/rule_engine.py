"""Preview receipt templates from the command line."""
from __future__ import annotations

from app.pipelines.runner import pipeline


@pipeline("receipt-preview")
def preview_receipt(template: str, customer: str = "Customer") -> dict[str, str]:
    from jinja2 import Template

    if len(template) > 16_000:
        raise ValueError("Receipt template is too long")
    rendered = Template(template).render(customer=customer)
    return {"rendered": rendered}
