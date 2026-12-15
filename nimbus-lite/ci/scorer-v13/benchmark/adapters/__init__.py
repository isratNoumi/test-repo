from __future__ import annotations

import json
from pathlib import Path

from benchmark.schema import Finding
from benchmark.adapters.csv_adapter import parse_csv
from benchmark.adapters.gitlab_sast import is_gitlab_sast, parse_gitlab_sast
from benchmark.adapters.json_adapter import parse_json
from benchmark.adapters.sarif import parse_sarif


def load_results(path: Path) -> list[Finding]:
    text = path.read_text(encoding="utf-8-sig")
    if not text.strip():
        raise ValueError(f"Result file is empty: {path}")
    if text.lstrip().startswith(("{", "[")):
        value = json.loads(text)
        if isinstance(value, dict) and ("runs" in value or "$schema" in value and "sarif" in str(value["$schema"])):
            return parse_sarif(value)
        if is_gitlab_sast(value):
            return parse_gitlab_sast(value)
        return parse_json(value)
    return parse_csv(text)
