from __future__ import annotations

import csv
import io

from benchmark.schema import Finding, extract_cwes


def parse_csv(text: str) -> list[Finding]:
    reader = csv.DictReader(io.StringIO(text))
    if not {"file", "line"}.issubset(reader.fieldnames or []):
        raise ValueError("CSV results require file and line columns")
    findings = []
    for number, row in enumerate(reader, 2):
        if not row.get("file") or not row.get("line"):
            raise ValueError(f"Missing finding location at CSV row {number}")
        findings.append(Finding(
            file=row["file"], line=int(row["line"]), cwes=extract_cwes(row.get("cwe")),
            rule_id=row.get("rule_id", ""), severity=row.get("severity", ""),
            message=row.get("message", ""),
            end_line=int(row["end_line"]) if row.get("end_line") else None,
        ))
    return findings
