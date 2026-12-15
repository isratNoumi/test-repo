from __future__ import annotations

from benchmark.schema import Finding, extract_cwes


def parse_json(value: object) -> list[Finding]:
    if isinstance(value, dict):
        if "findings" not in value:
            raise ValueError("JSON results must be an array or an object containing findings")
        value = value["findings"]
    if not isinstance(value, list):
        raise ValueError("JSON findings must be an array")
    findings = []
    for number, item in enumerate(value, 1):
        if not isinstance(item, dict) or not item.get("file") or not item.get("line"):
            raise ValueError(f"JSON finding {number} requires file and line")
        findings.append(Finding(
            file=str(item["file"]), line=int(item["line"]), cwes=extract_cwes(item.get("cwe")),
            rule_id=str(item.get("rule_id", "")), severity=str(item.get("severity", "")),
            message=str(item.get("message", "")),
            end_line=int(item["end_line"]) if item.get("end_line") is not None else None,
        ))
    return findings
