from __future__ import annotations

from urllib.parse import urljoin

from benchmark.schema import Finding, extract_cwes, normalize_path


def _message(value: object) -> str:
    if not isinstance(value, dict):
        return str(value or "")
    return str(value.get("text", value.get("markdown", "")))


def _trace_locations(result: dict, artifacts: list, bases: dict) -> tuple[tuple[str, int, int], ...]:
    """Every located step of the result's codeFlows plus its relatedLocations; unusable entries are skipped."""
    physical = [related.get("physicalLocation", {}) for related in result.get("relatedLocations", [])]
    for flow in result.get("codeFlows", []):
        for thread in flow.get("threadFlows", []):
            for step in thread.get("locations", []):
                physical.append(step.get("location", {}).get("physicalLocation", {}))
    found = []
    for location in physical:
        artifact = location.get("artifactLocation", {})
        uri = artifact.get("uri")
        if not uri and isinstance(artifact.get("index"), int) and 0 <= artifact["index"] < len(artifacts):
            artifact = {**artifacts[artifact["index"]].get("location", {}), **artifact}
            uri = artifact.get("uri")
        region = location.get("region", {})
        if not uri or not isinstance(region.get("startLine"), int):
            continue
        if artifact.get("uriBaseId") in bases:
            uri = urljoin(bases[artifact["uriBaseId"]]["uri"], uri)
        try:
            path = normalize_path(uri)
        except ValueError:
            continue
        start = region["startLine"]
        end = region["endLine"] if isinstance(region.get("endLine"), int) and region["endLine"] >= start else start
        found.append((path, start, end))
    return tuple(found)


def parse_sarif(value: dict) -> list[Finding]:
    if value.get("version") != "2.1.0":
        raise ValueError("Only SARIF 2.1.0 is supported")
    runs = value.get("runs")
    if not isinstance(runs, list):
        raise ValueError("SARIF runs must be an array")
    findings = []
    for run in runs:
        driver = run.get("tool", {}).get("driver", {})
        rules = driver.get("rules", [])
        rules_by_id = {rule.get("id"): rule for rule in rules}
        artifacts = run.get("artifacts", [])
        taxonomies = run.get("taxonomies", [])
        bases = run.get("originalUriBaseIds", {})
        for result in run.get("results", []):
            if result.get("kind") in {"pass", "notApplicable"}:
                continue
            rule_id = result.get("ruleId", "")
            rule = rules_by_id.get(rule_id, {})
            if not rule and isinstance(result.get("ruleIndex"), int):
                index = result["ruleIndex"]
                if not 0 <= index < len(rules):
                    raise ValueError(f"SARIF ruleIndex out of range: {index}")
                rule = rules[index]
                rule_id = rule.get("id", "")
            message = _message(result.get("message", {}))
            cwes = set(extract_cwes(result.get("properties", {}).get("cwe")))
            cwes.update(extract_cwes(rule.get("properties", {}).get("cwe")))
            cwes.update(extract_cwes(rule.get("properties", {}).get("tags")))
            for taxon in result.get("taxa", []):
                component = taxon.get("toolComponent", {})
                taxonomy = None
                if "index" in component:
                    index = component["index"]
                    if not isinstance(index, int) or not 0 <= index < len(taxonomies):
                        raise ValueError("SARIF taxonomy index out of range")
                    taxonomy = taxonomies[index]
                elif component.get("name"):
                    taxonomy = next((t for t in taxonomies if t.get("name") == component["name"]), None)
                taxonomy_name = component.get("name", "") or (taxonomy or {}).get("name", "")
                identifier = taxon.get("id", "")
                if not identifier and taxonomy is not None and "index" in taxon:
                    index = taxon["index"]
                    taxa = taxonomy.get("taxa", [])
                    if not isinstance(index, int) or not 0 <= index < len(taxa):
                        raise ValueError("SARIF taxon index out of range")
                    identifier = taxa[index].get("id", "")
                cwes.update(extract_cwes(identifier))
                if "cwe" in taxonomy_name.lower() and str(identifier).isdecimal():
                    cwes.update(extract_cwes(identifier))
            if not cwes:
                cwes.update(extract_cwes(message))
            locations = result.get("locations", [])
            trace = _trace_locations(result, artifacts, bases)
            if not locations:
                raise ValueError(f"SARIF result {rule_id!r} has no physical location")
            for location in locations:
                physical = location.get("physicalLocation", {})
                artifact = physical.get("artifactLocation", {})
                uri = artifact.get("uri")
                if not uri and "index" in artifact:
                    index = artifact["index"]
                    if not isinstance(index, int) or not 0 <= index < len(artifacts):
                        raise ValueError("SARIF artifact index out of range")
                    artifact = {**artifacts[index].get("location", {}), **artifact}
                    uri = artifact.get("uri")
                if not uri:
                    raise ValueError(f"SARIF result {rule_id!r} has no artifact URI")
                if artifact.get("uriBaseId") in bases:
                    uri = urljoin(bases[artifact["uriBaseId"]]["uri"], uri)
                region = physical.get("region", {})
                if "startLine" not in region:
                    raise ValueError(f"SARIF result {rule_id!r} has no startLine")
                findings.append(Finding(
                    file=uri, line=int(region["startLine"]), cwes=tuple(cwes),
                    rule_id=str(rule_id), severity=str(result.get("level", "")),
                    message=message,
                    end_line=int(region["endLine"]) if "endLine" in region else None,
                    trace=trace,
                ))
    return findings
