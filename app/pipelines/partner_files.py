"""Partner directory lookups configured by a settings file."""
from __future__ import annotations

import json
from pathlib import Path

from app.pipelines.ledger_import import PartnerDirectory
from app.pipelines.runner import pipeline


@pipeline("partner-lookup")
def partner_lookup(config: str) -> dict[str, object]:
    settings = json.loads(Path(config).read_text(encoding="utf-8"))
    document = (Path(config).parent / str(settings["document"])).read_text(encoding="utf-8")
    return PartnerDirectory().find_user(document, str(settings["contact"]))
