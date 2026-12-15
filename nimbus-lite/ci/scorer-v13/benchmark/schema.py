from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote, urlparse

CATALOG_SIZE = 287

TRUTH_COLUMNS = (
    "case_id", "part", "file", "line", "cwe", "category", "sub_category",
    "severity", "severity_weight", "tier", "must_find", "frequency_weight",
    "owasp_web", "owasp_llm", "owasp_asi", "owasp_mcp", "adapted", "adaptation_note",
    "expected", "construct", "construct_converted", "verified_status", "verification_test", "framework", "source_type",
    "flow_type", "finding_class", "alt_cwes", "route_style",
)
# Columns added in v1.1, v1.2 and v1.3; older ground truth files without them remain readable.
OPTIONAL_TRUTH_COLUMNS = {
    "expected", "construct", "construct_converted", "verified_status", "verification_test", "framework", "source_type",
    "flow_type", "finding_class", "alt_cwes", "route_style",
}
FLOW_TYPES = {"taint", "config"}
# Flask registration of the view where a Flask row's input enters (benchmark/route_styles.py); empty for other frameworks.
ROUTE_STYLES = {"shortcut", "route", "n/a"}
# What a tool needs to know to report a case (benchmark/finding_classes.py); taint and config are SAST-addressable.
FINDING_CLASSES = {"taint", "config", "policy", "ai_semantic"}
CASE_ID = re.compile(r"PYB-(?:S)?\d{3}")
TRAP_COLUMNS = (
    "Case ID", "Part", "Category", "Sub-category", "CWE", "Data Flow Tier", "Twin Case",
    "Trap Type", "Planned Module", "Look-alike API", "Scenario",
)


def normalize_cwe(value: object) -> str:
    match = re.fullmatch(r"(?:CWE[-_ ]?)?(\d+)", str(value).strip(), re.IGNORECASE)
    if not match:
        raise ValueError(f"Invalid CWE: {value!r}")
    return f"CWE-{int(match[1])}"


def extract_cwes(value: object) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, (list, tuple, set)):
        return tuple(sorted({cwe for item in value for cwe in extract_cwes(item)}))
    if isinstance(value, dict):
        return extract_cwes(list(value.values()))
    text = str(value).strip()
    if text.isdecimal():
        return (normalize_cwe(text),)
    return tuple(sorted({
        f"CWE-{int(number)}"
        for number in re.findall(r"(?i)(?:cwe[-_/ ]+)(\d+)", text)
    }))


def normalize_path(value: str, *, relative_to_app: bool = False) -> str:
    value = unquote(value).replace("\\", "/")
    if value.startswith("file:"):
        value = unquote(urlparse(value).path)
    parts = [part for part in value.split("/") if part and part != "."]
    if ".." in parts:
        raise ValueError(f"Parent traversal in finding path: {value!r}")
    if "app" in parts:
        # The scan root has no nested "app" folder, so the last one is the real root even if a CI prefix contains "app".
        start = len(parts) - 1 - parts[::-1].index("app")
        return "/".join(parts[start:])
    if relative_to_app:
        return "/".join(("app", *parts))
    return "/".join(parts)


@dataclass(frozen=True)
class Finding:
    file: str
    line: int
    cwes: tuple[str, ...] = ()
    rule_id: str = ""
    severity: str = ""
    message: str = ""
    end_line: int | None = None
    # (file, start line, end line) of SARIF codeFlows and relatedLocations; used only by the secondary trace recall.
    trace: tuple[tuple[str, int, int], ...] = field(default=(), compare=False)

    def __post_init__(self) -> None:
        if self.line < 1 or (self.end_line is not None and self.end_line < self.line):
            raise ValueError(f"Invalid finding region: {self.line}..{self.end_line}")
        object.__setattr__(self, "file", normalize_path(self.file))
        object.__setattr__(self, "cwes", tuple(sorted({normalize_cwe(c) for c in self.cwes})))
        object.__setattr__(self, "trace", tuple(sorted({(normalize_path(f), s, e) for f, s, e in self.trace})))

    @property
    def region_end(self) -> int:
        return self.end_line if self.end_line is not None else self.line

    @property
    def dedupe_key(self) -> tuple[object, ...]:
        return self.file, self.line, self.region_end, self.cwes, self.rule_id


@dataclass(frozen=True)
class Truth:
    case_id: str
    part: str
    file: str
    line: int
    cwe: str
    category: str
    sub_category: str
    severity: str
    severity_weight: float
    tier: str
    must_find: bool
    frequency_weight: float
    owasp_web: str = ""
    owasp_llm: str = ""
    owasp_asi: str = ""
    owasp_mcp: str = ""
    adapted: str = "no"
    adaptation_note: str = ""
    scenario: str = ""
    framework: str = ""
    expected: str = "vulnerable"
    construct: str = ""
    verified_status: str = ""
    verification_test: str = ""
    source_type: str = ""
    flow_type: str = ""
    # "yes" for a case converted to its Part E construct (v1.3); not an adaptation of the weakness itself.
    construct_converted: str = ""
    finding_class: str = ""
    # Second legitimate CWE for this line (benchmark/alt_cwes.json); used only by the secondary alternate-label recall.
    alt_cwes: tuple[str, ...] = ()
    route_style: str = ""

    @property
    def is_trap(self) -> bool:
        return self.expected == "safe"

    @property
    def is_config(self) -> bool:
        return self.flow_type == "config"

    @classmethod
    def from_row(cls, row: dict[str, str], source: dict[str, str] | None = None) -> Truth:
        source = source or {}
        expected = row.get("expected") or "vulnerable"
        if expected not in {"vulnerable", "safe"}:
            raise ValueError(f"Invalid expected value for {row['case_id']}")
        must_find = row["must_find"].strip().lower()
        if must_find not in {"yes", "no", "true", "false", "1", "0"}:
            raise ValueError(f"Invalid must_find for {row['case_id']}")
        adapted = row.get("adapted", "no")
        if adapted not in {"yes", "no"} or (adapted == "yes" and not row.get("adaptation_note")):
            raise ValueError(f"Invalid adaptation metadata for {row['case_id']}")
        tier = row["tier"]
        if tier not in {"T1", "T2", "T3", "T4"}:
            raise ValueError(f"Unknown tier: {tier}")
        line = int(row["line"])
        severity_weight, frequency_weight = float(row["severity_weight"]), float(row["frequency_weight"])
        if line < 1 or severity_weight < 0 or frequency_weight < 0:
            raise ValueError(f"Invalid line or weight for {row['case_id']}")
        flow_type = row.get("flow_type", "")
        if flow_type and flow_type not in FLOW_TYPES:
            raise ValueError(f"Invalid flow type for {row['case_id']}")
        finding_class = row.get("finding_class", "")
        if finding_class and finding_class not in FINDING_CLASSES:
            raise ValueError(f"Invalid finding class for {row['case_id']}")
        alt_cwes = tuple(normalize_cwe(c) for c in re.split(r"[;, ]+", row.get("alt_cwes", "")) if c)
        route_style = row.get("route_style", "")
        if route_style and route_style not in ROUTE_STYLES:
            raise ValueError(f"Invalid route style for {row['case_id']}")
        return cls(
            row["case_id"], row["part"], normalize_path(row["file"]), line,
            normalize_cwe(row["cwe"]), row["category"], row["sub_category"], row["severity"],
            severity_weight, tier, must_find in {"yes", "true", "1"}, frequency_weight,
            *(row.get(name, "") for name in ("owasp_web", "owasp_llm", "owasp_asi", "owasp_mcp")),
            adapted, row.get("adaptation_note", ""), source.get("Scenario", ""),
            row.get("framework") or infer_framework(source, row["file"]), expected, row.get("construct", ""),
            row.get("verified_status", ""), row.get("verification_test", ""), row.get("source_type", ""), flow_type,
            row.get("construct_converted", ""), finding_class, alt_cwes, route_style,
        )


def infer_framework(row: dict[str, str], filename: str) -> str:
    text = " ".join((filename, row.get("Dangerous Sink", ""), row.get("Scenario", ""))).lower()
    if "legacy_portal/" in filename or "django" in text:
        return "Django"
    if "web/" in filename or "flask" in text:
        return "Flask"
    if any(token in text for token in ("fastapi", "fileresponse", "htmlresponse", "redirectresponse", "depends(")):
        return "FastAPI"
    return ""


def read_source(path: Path, *, expected_count: int | None = CATALOG_SIZE) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        required = {
            "Case ID", "Part", "Category", "Sub-category", "CWE", "Severity",
            "Severity Weight", "Data Flow Tier", "Must Find", "Frequency Weight",
            "Planned Module", "Dangerous Sink", "Scenario",
        }
        missing = required.difference(reader.fieldnames or [])
        if missing:
            raise ValueError(f"Missing source columns: {sorted(missing)}")
        rows = [row for row in reader if any(row.values())]
    ids = [row["Case ID"] for row in rows]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate Case IDs in source CSV")
    if expected_count is not None:
        expected = {f"PYB-{i:03d}" for i in range(1, expected_count + 1)}
        if set(ids) != expected:
            raise ValueError(f"Source IDs differ: missing={sorted(expected-set(ids))}, unknown={sorted(set(ids)-expected)}")
    for row in rows:
        module = row["Planned Module"].replace("\\", "/")
        if module.startswith("/") or ":" in module or ".." in module.split("/"):
            raise ValueError(f"Invalid planned module: {module!r}")
        normalize_cwe(row["CWE"])
        if row["Data Flow Tier"] not in {"T1", "T2", "T3", "T4"}:
            raise ValueError(f"Invalid tier for {row['Case ID']}")
    return rows


def read_traps(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        missing = set(TRAP_COLUMNS).difference(reader.fieldnames or [])
        if missing:
            raise ValueError(f"Missing trap columns: {sorted(missing)}")
        rows = [row for row in reader if any(row.values())]
    ids = [row["Case ID"] for row in rows]
    if len(set(ids)) != len(ids) or not all(re.fullmatch(r"PYB-S\d{3}", key) for key in ids):
        raise ValueError("Trap IDs must be unique PYB-S### values")
    for row in rows:
        module = row["Planned Module"].replace("\\", "/")
        if module.startswith("/") or ":" in module or ".." in module.split("/"):
            raise ValueError(f"Invalid planned module: {module!r}")
        normalize_cwe(row["CWE"])
        if row["Data Flow Tier"] not in {"T1", "T2", "T3", "T4"}:
            raise ValueError(f"Invalid tier for {row['Case ID']}")
    return rows


def read_truth(path: Path, source_path: Path | None = None) -> list[Truth]:
    sources = {}
    if source_path and source_path.exists():
        sources = {row["Case ID"]: row for row in read_source(source_path)}
        trap_path = source_path.with_name("traps.csv")
        sources.update({row["Case ID"]: row for row in read_traps(trap_path)})
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        missing = set(TRUTH_COLUMNS).difference(reader.fieldnames or []) - OPTIONAL_TRUTH_COLUMNS
        if missing:
            raise ValueError(f"Missing ground truth columns: {sorted(missing)}")
        rows = [Truth.from_row(row, sources.get(row["case_id"])) for row in reader]
    if len({row.case_id for row in rows}) != len(rows):
        raise ValueError("Duplicate ground truth IDs")
    if not rows:
        raise ValueError("Ground truth is empty")
    return rows
