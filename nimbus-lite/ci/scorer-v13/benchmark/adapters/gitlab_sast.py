from __future__ import annotations

from benchmark.schema import Finding, extract_cwes

# Path for vulnerabilities without a usable file and line. It contains no "app/" folder, so it never matches a case
# and the finding counts as a false positive instead of being dropped.
UNLOCATED = "unlocated"
# Identifier types that classify a weakness rather than name the rule that fired.
TAXONOMY_TYPES = {"cwe", "owasp", "cve"}


def is_gitlab_sast(value: object) -> bool:
    return isinstance(value, dict) and isinstance(value.get("vulnerabilities"), list) and (
        "scan" in value or "version" in value
    )


def _line(value: object) -> int | None:
    """Schema 15.x types start_line and end_line as numbers, so accept 12, 12.0 and "12"."""
    try:
        number = int(float(value))
    except (TypeError, ValueError):
        return None
    return number if number >= 1 else None


def _location(item: dict) -> tuple[str, int, int | None] | None:
    """File and lines from ``location``, else from the first complete ``tracking`` item (both optional in 15.x)."""
    location = item.get("location") or {}
    candidates = [location, *((item.get("tracking") or {}).get("items") or [])]
    for candidate in candidates:
        if isinstance(candidate, dict) and candidate.get("file") and _line(candidate.get("start_line")):
            start = _line(candidate["start_line"])
            end = _line(candidate.get("end_line"))
            return str(candidate["file"]), start, end if end and end >= start else None
    return None


def parse_gitlab_sast(value: dict) -> list[Finding]:
    """Parse a GitLab SAST report (gl-sast-report.json, schema 14.x/15.x)."""
    vulnerabilities = value.get("vulnerabilities")
    if not isinstance(vulnerabilities, list):
        raise ValueError("GitLab SAST report requires a vulnerabilities array")
    findings = []
    for number, item in enumerate(vulnerabilities, 1):
        if not isinstance(item, dict):
            raise ValueError(f"GitLab vulnerability {number} must be an object")
        cwes: set[str] = set()
        rule_ids: list[str] = []
        for identifier in item.get("identifiers") or []:
            if not isinstance(identifier, dict):
                continue
            kind = str(identifier.get("type", "")).lower()
            if kind == "cwe":
                cwes.update(extract_cwes(f"CWE-{identifier.get('value', '')}"))
                cwes.update(extract_cwes(identifier.get("name", "")))
            elif kind not in TAXONOMY_TYPES:
                rule_ids.append(str(identifier.get("value") or identifier.get("name") or ""))
        if not cwes:
            cwes.update(extract_cwes(item.get("name", "")))
        message = str(item.get("name") or item.get("message") or item.get("description") or "")
        located = _location(item)
        if located is None:
            reported = (item.get("location") or {}).get("file") or "no file"
            filename, start, end = UNLOCATED, 1, None
            message = f"[no file and line in report: {reported}] {message}".strip()
        else:
            filename, start, end = located
        findings.append(Finding(
            file=filename, line=start, cwes=tuple(cwes),
            rule_id=next((rule for rule in rule_ids if rule), "") or str(item.get("id", "")),
            severity=str(item.get("severity", "")), message=message, end_line=end,
        ))
    return findings
