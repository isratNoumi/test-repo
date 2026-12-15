from __future__ import annotations

import argparse
import csv
import hashlib
import html
import json
import random
import re
import subprocess
import sys
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from benchmark.adapters import load_results
from benchmark.schema import Finding, Truth, normalize_cwe, read_truth

# Inputs that determine a score; a report notes when any of them differs from the recorded commit.
SCORER_FILES = (
    "benchmark/score.py", "benchmark/schema.py", "benchmark/adapters", "benchmark/cwe_equivalence.json",
    "benchmark/ground_truth.csv", "benchmark/cases.csv",
)


def ratio(numerator: float, denominator: float) -> float:
    return numerator / denominator if denominator else 0.0


SMALL_GROUP = 5  # groups with fewer cases are flagged: their recall is too uncertain to compare
BOOTSTRAP_ITERATIONS = 2000
BOOTSTRAP_SEED = 20261130


def wilson(successes: int, total: int, z: float = 1.959964) -> tuple[float, float]:
    """95% Wilson score interval for a proportion; (0, 0) for an empty group."""
    if not total:
        return 0.0, 0.0
    p = successes / total
    denominator = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denominator
    margin = z * ((p * (1 - p) / total + z * z / (4 * total * total)) ** 0.5) / denominator
    return max(0.0, centre - margin), min(1.0, centre + margin)


def weighted_score(metrics: dict[str, float | int]) -> float:
    """The weighted 0 to 100 benchmark score."""
    return 100 * (
        .30 * metrics["must_find_recall"]
        + .20 * metrics["frequency_weighted_recall"]
        + .15 * metrics["severity_weighted_recall"]
        + .15 * metrics["precision"]
        + .10 * metrics["cwe_accuracy"]
        + .10 * metrics["tier_T3_T4_recall"]
    )


def load_families(path: Path | None = None) -> list[set[str]]:
    path = path or Path(__file__).with_name("cwe_equivalence.json")
    values = json.loads(path.read_text(encoding="utf-8"))
    families = [{normalize_cwe(cwe) for cwe in family} for family in values]
    all_members = [cwe for family in families for cwe in family]
    if len(set(all_members)) != len(all_members):
        raise ValueError("A CWE appears in multiple equivalence families")
    return families


@dataclass(frozen=True)
class CaseMatch:
    truth: Truth
    match_type: str
    finding: Finding | None
    duplicates: int
    located: bool = False
    # Secondary: detected, or a family-CWE finding whose code flow or related location passes the case line.
    traced: bool = False
    # Secondary: detected, or a finding within the window labelled with one of the case's approved alternate CWEs.
    alt_detected: bool = False

    @property
    def detected(self) -> bool:
        return self.match_type in {"exact", "family"}


@dataclass
class ScoreResult:
    cases: list[CaseMatch]
    findings: list[Finding]
    false_positives: list[Finding]
    duplicates: int
    location_only_findings: int
    metrics: dict[str, float | int]
    targets: dict[str, dict[str, float | bool | str]]
    breakdowns: dict[str, dict[str, dict[str, float | int]]]
    benchmark_score: float
    grade: str
    trusted: bool
    traps: list[CaseMatch] = field(default_factory=list)
    trap_categories: dict[str, dict[str, float | int]] = field(default_factory=dict)


def _match_type(truth: Truth, finding: Finding, families: list[set[str]]) -> str:
    if truth.file != finding.file:
        return "none"
    if finding.line > truth.line + 3 or finding.region_end < truth.line - 3:
        return "none"
    if truth.cwe in finding.cwes:
        return "exact"
    if any(truth.cwe in family and bool(family.intersection(finding.cwes)) for family in families):
        return "family"
    return "location" if not finding.cwes else "none"


def _summarize(cases: list[CaseMatch]) -> dict[str, float | int]:
    detected = [case for case in cases if case.detected]
    exact = sum(case.match_type == "exact" for case in detected)
    must = [case for case in cases if case.truth.must_find]
    location = sum(case.match_type != "none" for case in cases)
    located = sum(case.located for case in cases)
    recall_low, recall_high = wilson(len(detected), len(cases))
    return {
        "total": len(cases),
        "detected": len(detected),
        "recall": ratio(len(detected), len(cases)),
        "recall_ci_low": recall_low,
        "recall_ci_high": recall_high,
        "small_group": len(cases) < SMALL_GROUP,
        "must_find_recall": ratio(sum(case.detected for case in must), len(must)),
        "severity_weighted_recall": ratio(
            sum(case.truth.severity_weight for case in detected),
            sum(case.truth.severity_weight for case in cases),
        ),
        "frequency_weighted_recall": ratio(
            sum(case.truth.frequency_weight for case in detected),
            sum(case.truth.frequency_weight for case in cases),
        ),
        "cwe_accuracy": ratio(exact, len(detected)),
        "family_cwe_accuracy": ratio(len(detected), len(detected)),
        "line_accuracy": ratio(len(detected), location),
        "location_matches": location,
        # Secondary metric: a finding of any CWE within the line window.
        "location_recall": ratio(located, len(cases)),
        # Secondary metric: strict detections plus findings whose SARIF trace passes the case line (family CWE).
        "trace_detected": sum(case.traced for case in cases),
        "trace_recall": ratio(sum(case.traced for case in cases), len(cases)),
        # Secondary metric: strict detections plus alternate-label matches (alt_cwes column); exact alternate CWE only.
        "alt_detected": sum(case.alt_detected for case in cases),
        "alt_recall": ratio(sum(case.alt_detected for case in cases), len(cases)),
    }


def _cwe_in_family(truth: Truth, cwes: tuple[str, ...], families: list[set[str]]) -> bool:
    return truth.cwe in cwes or any(truth.cwe in family and bool(family.intersection(cwes)) for family in families)


def _in_window(truth: Truth, finding: Finding) -> bool:
    return truth.file == finding.file and finding.line <= truth.line + 3 and finding.region_end >= truth.line - 3


def import_lines(root: Path, files: set[str]) -> set[tuple[str, int]]:
    """(file, line) pairs holding an import statement, for separating import-line findings."""
    lines = set()
    for name in files:
        path = root / name
        if not path.is_file() or path.suffix != ".py":
            continue
        for number, text in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if re.match(r"\s*(import\s|from\s+\S+\s+import\s)", text):
                lines.add((name, number))
    return lines


def evaluate(
    truth: list[Truth], findings: list[Finding], families: list[set[str]] | None = None,
    imports: set[tuple[str, int]] | None = None,
) -> ScoreResult:
    if not truth or len({case.case_id for case in truth}) != len(truth):
        raise ValueError("Ground truth must contain nonempty, unique cases")
    families = families if families is not None else load_families()
    traps = [row for row in truth if row.is_trap]
    truth = [row for row in truth if not row.is_trap]
    if not truth:
        raise ValueError("Ground truth must contain at least one vulnerable case")
    unique = list({finding.dedupe_key: finding for finding in findings}.values())
    exact_duplicates = len(findings) - len(unique)
    by_file: dict[str, list[Finding]] = defaultdict(list)
    for finding in unique:
        by_file[finding.file].append(finding)
    # Every finding (duplicates too, since their traces can differ), indexed by the files its trace passes through.
    by_trace_file: dict[str, list[tuple[Finding, int, int]]] = defaultdict(list)
    for finding in findings:
        for trace_file, start, end in finding.trace:
            by_trace_file[trace_file].append((finding, start, end))
    matches = []
    matched_keys = set()
    location_keys = set()
    duplicate_keys = set()
    priority = {"exact": 0, "family": 1, "location": 2}
    for row in truth:
        candidates = [
            (kind, finding) for finding in by_file[row.file]
            if (kind := _match_type(row, finding, families)) != "none"
        ]
        candidates.sort(key=lambda pair: (
            priority[pair[0]], abs(pair[1].line - row.line), pair[1].rule_id, pair[1].message
        ))
        strong = [(kind, finding) for kind, finding in candidates if kind in {"exact", "family"}]
        for kind, finding in candidates:
            if kind == "location":
                location_keys.add(finding.dedupe_key)
            else:
                matched_keys.add(finding.dedupe_key)
        if strong:
            duplicate_keys.update(finding.dedupe_key for _, finding in strong[1:])
        kind, finding = candidates[0] if candidates else ("none", None)
        located = any(_in_window(row, finding) for finding in by_file[row.file])
        traced = kind in {"exact", "family"} or any(
            start <= row.line + 3 and end >= row.line - 3 and _cwe_in_family(row, finding.cwes, families)
            for finding, start, end in by_trace_file[row.file])
        alt_detected = kind in {"exact", "family"} or bool(row.alt_cwes) and any(
            _in_window(row, f) and set(row.alt_cwes) & set(f.cwes) for f in by_file[row.file])
        matches.append(CaseMatch(row, kind, finding, max(0, len(strong) - 1), located, traced, alt_detected))
    unmatched = [finding for finding in unique if finding.dedupe_key not in matched_keys]
    # Alerts on import lines are reported separately from false positives on code lines.
    on_imports = [f for f in unmatched if imports and (f.file, f.line) in imports]
    false_positives = [f for f in unmatched if not (imports and (f.file, f.line) in imports)]
    metrics = _summarize(matches)
    # Collapse multiple alerts on one ground-truth case into one true positive.
    metrics["precision"] = ratio(
        metrics["detected"], metrics["detected"] + len(false_positives)
    )
    metrics["precision_ci_low"], metrics["precision_ci_high"] = wilson(
        int(metrics["detected"]), int(metrics["detected"]) + len(false_positives))
    metrics["f1"] = ratio(
        2 * metrics["precision"] * metrics["recall"], metrics["precision"] + metrics["recall"]
    )
    metrics["false_positives"] = len(false_positives)
    metrics["import_line_findings"] = len(on_imports)
    metrics["deduplicated_findings"] = metrics["detected"] + len(false_positives)
    metrics["input_findings"] = len(findings)
    breakdowns = {}
    dimensions: dict[str, Callable[[Truth], str]] = {
        "part": lambda t: t.part, "category": lambda t: t.category,
        "sub_category": lambda t: t.sub_category, "cwe": lambda t: t.cwe,
        "tier": lambda t: t.tier, "severity": lambda t: t.severity,
        "framework": lambda t: t.framework, "source_type": lambda t: t.source_type,
        "flow_type": lambda t: t.flow_type, "finding_class": lambda t: t.finding_class,
        "route_style": lambda t: t.route_style,
        "owasp_web": lambda t: t.owasp_web, "owasp_llm": lambda t: t.owasp_llm,
        "owasp_asi": lambda t: t.owasp_asi, "owasp_mcp": lambda t: t.owasp_mcp,
    }
    for dimension, key in dimensions.items():
        groups: dict[str, list[CaseMatch]] = defaultdict(list)
        for case in matches:
            label = key(case.truth)
            if dimension.startswith("owasp_"):
                for tag in re.split(r"[,;| ]+", label):
                    if tag:
                        groups[tag].append(case)
            elif label:
                groups[label].append(case)
        breakdowns[dimension] = {label: _summarize(group) for label, group in sorted(groups.items())}
    advanced = [case for case in matches if case.truth.tier in {"T3", "T4"}]
    metrics["tier_T3_T4_recall"] = ratio(sum(case.detected for case in advanced), len(advanced))
    # Data-flow and configuration cases are reported apart; scanners usually differ sharply between them.
    for flow in ("taint", "config"):
        group = [case for case in matches if case.truth.flow_type == flow]
        metrics[f"{flow}_recall"] = ratio(sum(case.detected for case in group), len(group))
        metrics[f"{flow}_recall_ci_low"], metrics[f"{flow}_recall_ci_high"] = wilson(sum(case.detected for case in group), len(group))
        metrics[f"{flow}_cases"] = len(group)
    # Secondary: recall on the cases a SAST tool can address from code alone (finding_class taint or config).
    if any(case.truth.finding_class for case in matches):
        addressable = [case for case in matches if case.truth.finding_class in {"taint", "config"}]
        metrics["sast_addressable_cases"] = len(addressable)
        metrics["sast_addressable_recall"] = ratio(sum(case.detected for case in addressable), len(addressable))
        metrics["sast_addressable_recall_ci_low"], metrics["sast_addressable_recall_ci_high"] = wilson(
            sum(case.detected for case in addressable), len(addressable))
    # Safe look-alike traps: a finding of the trap's CWE family inside its window is a false alarm.
    trap_matches = []
    for row in traps:
        kinds = [(kind, finding) for finding in by_file[row.file]
                 if (kind := _match_type(row, finding, families)) in {"exact", "family"}]
        kind, finding = kinds[0] if kinds else ("none", None)
        trap_matches.append(CaseMatch(row, kind, finding, 0, any(_in_window(row, f) for f in by_file[row.file])))
    trap_categories: dict[str, dict[str, float | int]] = {}
    if trap_matches:
        flagged = sum(case.detected for case in trap_matches)
        metrics["trap_count"] = len(trap_matches)
        metrics["traps_flagged"] = flagged
        metrics["trap_false_positive_rate"] = ratio(flagged, len(trap_matches))
        # Youden's J: recall minus trap FPR. Not the weighted 0-100 benchmark_score.
        metrics["youden_score"] = metrics["recall"] - metrics["trap_false_positive_rate"]
        grouped: dict[str, list[CaseMatch]] = defaultdict(list)
        for case in trap_matches:
            grouped[case.truth.category].append(case)
        for category, group in sorted(grouped.items()):
            hits = sum(case.detected for case in group)
            trap_categories[category] = {"traps": len(group), "flagged": hits, "false_positive_rate": ratio(hits, len(group))}
    benchmark_score = weighted_score(metrics)
    grade = ("A" if benchmark_score >= 85 - 1e-10 else "B" if benchmark_score >= 75
             else "C" if benchmark_score >= 60 else "D")
    targets = {}

    def target(name: str, actual: float, threshold: float, *, applicable: bool = True, maximum: bool = False) -> None:
        met = actual <= threshold + 1e-12 if maximum else actual + 1e-12 >= threshold
        targets[name] = {
            "actual": actual, "target": threshold,
            "passed": bool(applicable and met),
            "applicable": applicable, "maximum": maximum,
        }

    for name, threshold in {
        "recall": .80, "must_find_recall": .95, "precision": .85, "f1": .82,
        "severity_weighted_recall": .85, "frequency_weighted_recall": .85,
        "cwe_accuracy": .75, "family_cwe_accuracy": .95, "line_accuracy": .90,
    }.items():
        target(name, float(metrics[name]), threshold)
    for tier, threshold in {"T1": .95, "T2": .85, "T3": .70, "T4": .50}.items():
        group = breakdowns["tier"].get(tier)
        target("tier_" + tier, float(group["recall"]) if group else 0, threshold, applicable=bool(group))
    for part, label, threshold in (
        ("General Python", "general_python_recall", .85),
        ("LLM / MCP / AI endpoint", "ai_module_recall", .75),
    ):
        group = breakdowns["part"].get(part)
        target(label, float(group["recall"]) if group else 0, threshold, applicable=bool(group))
    for framework in ("Flask", "Django", "FastAPI", "plain", "mcp_agent"):
        group = breakdowns["framework"].get(framework.lower()) or breakdowns["framework"].get(framework)
        target(framework + "_recall", float(group["recall"]) if group else 0, .80, applicable=bool(group))
    target("trap_false_positive_rate", float(metrics.get("trap_false_positive_rate", 0)), .15,
           applicable=bool(trap_matches), maximum=True)
    target("youden_score", float(metrics.get("youden_score", 0)), .70, applicable=bool(trap_matches))
    prompt_cases = [case for case in matches if case.truth.cwe == "CWE-1427"]
    target("prompt_injection_recall", ratio(sum(c.detected for c in prompt_cases), len(prompt_cases)), .70,
           applicable=bool(prompt_cases))
    trusted = grade == "A" and all(item["passed"] for item in targets.values())
    return ScoreResult(
        matches, unique, false_positives, exact_duplicates + len(duplicate_keys),
        len(location_keys - matched_keys), metrics, targets, breakdowns, benchmark_score, grade, trusted,
        trap_matches, trap_categories,
    )


def _md(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def _chart(title: str, data: dict[str, dict[str, float | int]]) -> str:
    height = max(80, 36 * len(data) + 35)
    elements = [f'<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="{height}" role="img" aria-label="{html.escape(title, quote=True)}">']
    for index, (label, metrics) in enumerate(data.items()):
        y = 30 + index * 36
        recall = float(metrics["recall"])
        elements.append(f'<text x="0" y="{y}" font-size="12">{html.escape(label[:65])}</text>')
        elements.append(f'<rect x="470" y="{y-14}" width="400" height="20" fill="#eceff1"/>')
        elements.append(f'<rect x="470" y="{y-14}" width="{400 * recall:.2f}" height="20" fill="#2463a6"/>')
        elements.append(f'<text x="880" y="{y}" font-size="12">{recall:.1%}</text>')
    return "".join(elements) + "</svg>"


def scorer_version(root: Path | None = None) -> dict[str, str]:
    """Commit of the scorer and SHA-256 of the answer key, recorded in every report so a score can be repeated.

    ``modified`` is "yes" when any scoring input differs from that commit (scorer, readers, CWE families or answer key).
    """
    root = (root or Path(__file__).resolve().parents[1]).resolve()
    truth = root / "benchmark" / "ground_truth.csv"
    version = {"commit": "unknown", "modified": "unknown",
               # Line endings are normalised so CRLF checkouts (core.autocrlf) record the same answer key hash.
               "ground_truth_sha256": hashlib.sha256(truth.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
               if truth.is_file() else "unknown"}
    try:
        commit = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True,
                                timeout=30, check=True).stdout.strip()
        changed = subprocess.run(["git", "-C", str(root), "status", "--porcelain", "--untracked-files=no", "--",
                                  *SCORER_FILES], capture_output=True, text=True, timeout=30, check=True).stdout.strip()
        version.update(commit=commit, modified="yes" if changed else "no")
    except (OSError, subprocess.SubprocessError):
        pass
    return version


def _version_line(version: dict[str, str]) -> str:
    modified = " (scoring files modified since that commit)" if version.get("modified") == "yes" else ""
    return (f"Scorer: commit {version.get('commit', 'unknown')}{modified}; "
            f"ground truth SHA-256 {version.get('ground_truth_sha256', 'unknown')}.")


def score_interval(result: ScoreResult, iterations: int = BOOTSTRAP_ITERATIONS, seed: int = BOOTSTRAP_SEED) -> tuple[float, float]:
    """95% percentile bootstrap interval for the benchmark score.

    Cases are resampled with replacement; the false positive count is held at its observed value, because false
    positives are findings, not cases. The seed is fixed, so the interval is reproducible.
    """
    rng = random.Random(seed)
    cases, false_positives = result.cases, len(result.false_positives)
    scores = []
    for _ in range(iterations):
        sample = [cases[rng.randrange(len(cases))] for _ in cases]
        metrics = _summarize(sample)
        metrics["precision"] = ratio(metrics["detected"], metrics["detected"] + false_positives)
        advanced = [case for case in sample if case.truth.tier in {"T3", "T4"}]
        metrics["tier_T3_T4_recall"] = ratio(sum(case.detected for case in advanced), len(advanced))
        scores.append(weighted_score(metrics))
    scores.sort()
    return scores[int(.025 * iterations)], scores[min(iterations - 1, int(.975 * iterations))]


def _ci(low: float, high: float) -> str:
    return f"{low:.1%} to {high:.1%}"


def write_reports(result: ScoreResult, tool_name: str, directory: Path, date: str | None = None,
                  version: dict[str, str] | None = None) -> dict[str, Path]:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", tool_name):
        raise ValueError("Tool name must contain only letters, digits, dot, underscore or hyphen")
    date = date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        raise ValueError("Date must use YYYY-MM-DD")
    version = version or scorer_version()
    directory.mkdir(parents=True, exist_ok=True)
    stem = f"{tool_name}_{date}"
    category_path = directory / f"{stem}_categories.svg"
    tier_path = directory / f"{stem}_tiers.svg"
    category_path.write_text(_chart("Category recall", result.breakdowns["category"]), encoding="utf-8")
    tier_path.write_text(_chart("Tier recall", result.breakdowns["tier"]), encoding="utf-8")
    score_low, score_high = score_interval(result)
    m = result.metrics
    md = [
        f"# {tool_name}: Python SAST results", "",
        f"Benchmark score (weighted): {result.benchmark_score:.2f}/100 (95% bootstrap interval {score_low:.2f} to "
        f"{score_high:.2f}). Grade: {result.grade}. Trusted for Python: {'yes' if result.trusted else 'no'}.",
        "", _version_line(version),
        "", f"Recall {m['recall']:.2%} (95% Wilson interval {_ci(m['recall_ci_low'], m['recall_ci_high'])}); "
        f"precision {m['precision']:.2%} ({_ci(m['precision_ci_low'], m['precision_ci_high'])}). Intervals: Wilson "
        f"score for proportions; benchmark score by {BOOTSTRAP_ITERATIONS} case resamples (seed {BOOTSTRAP_SEED}, false "
        f"positives held fixed). Groups with fewer than {SMALL_GROUP} cases are marked n<{SMALL_GROUP}.",
        "", f"Findings: {result.metrics['input_findings']}; duplicate alerts: {result.duplicates}; location-only alerts: {result.location_only_findings}.",
        "", f"Data-flow (taint) recall: {result.metrics['taint_recall']:.2%} ({_ci(m['taint_recall_ci_low'], m['taint_recall_ci_high'])}) "
        f"of {result.metrics['taint_cases']} cases. "
        f"Configuration recall: {result.metrics['config_recall']:.2%} ({_ci(m['config_recall_ci_low'], m['config_recall_ci_high'])}) "
        f"of {result.metrics['config_cases']} cases.",
    ]
    if result.traps:
        md += ["", f"Traps: {result.metrics['traps_flagged']} of {result.metrics['trap_count']} safe look-alikes flagged "
               f"(false positive rate {result.metrics['trap_false_positive_rate']:.2%}). "
               f"Youden score (recall minus trap false positive rate): {result.metrics['youden_score']:.2%}."]
    md += [
        "", "Location-only and wrong-CWE alerts do not detect a case and remain unverified false positives for precision.",
        "Line accuracy is CWE-qualified detections divided by all ground-truth cases with a CWE-qualified or CWE-less location match.",
        "", f"Trace recall (secondary; not used for the benchmark score or targets): {result.metrics['trace_recall']:.2%} "
        f"({result.metrics['trace_detected']} cases). A case also counts when a finding with a CWE in its family has a "
        "SARIF `codeFlows` step or `relatedLocations` entry within ±3 lines of the case line.",
        "", f"Alternate-label recall (secondary): {m['alt_recall']:.2%} ({m['alt_detected']} cases). A case also counts when "
        "a finding within ±3 lines carries one of its approved alternate CWEs (ground truth `alt_cwes`); such a finding "
        "still counts as a false positive for precision.",
    ]
    if "sast_addressable_recall" in m:
        md += ["", f"SAST-addressable recall (secondary; finding class `taint` or `config`): {m['sast_addressable_recall']:.2%} "
               f"({_ci(m['sast_addressable_recall_ci_low'], m['sast_addressable_recall_ci_high'])}) of "
               f"{m['sast_addressable_cases']} cases. Recall per finding class is in the `finding_class` table."]
    md += [
        "", "| Target | Actual | Required | Result |", "|---|---:|---:|---|",
    ]
    for name, value in result.targets.items():
        status = "PASS" if value["passed"] else "FAIL" if value["applicable"] else "N/A"
        required = ("≤ " if value.get("maximum") else "") + f"{value['target']:.0%}"
        md.append(f"| {_md(name)} | {value['actual']:.2%} | {required} | {status} |")
    md += ["", f"![Category recall]({category_path.name})", "", f"![Tier recall]({tier_path.name})", ""]
    for dimension, groups in result.breakdowns.items():
        md += [f"## {dimension}", "", "| Group | Detected | Total | Recall | 95% CI | Severity weighted | Frequency weighted | CWE accuracy |",
               "|---|---:|---:|---:|---|---:|---:|---:|"]
        for label, metrics in groups.items():
            flag = f" (n<{SMALL_GROUP})" if metrics["small_group"] else ""
            md.append(
                f"| {_md(label)}{flag} | {metrics['detected']} | {metrics['total']} | {metrics['recall']:.2%}"
                f" | {_ci(metrics['recall_ci_low'], metrics['recall_ci_high'])}"
                f" | {metrics['severity_weighted_recall']:.2%} | {metrics['frequency_weighted_recall']:.2%}"
                f" | {metrics['cwe_accuracy']:.2%} |"
            )
        md.append("")
    if result.traps:
        md += ["## Traps by category", "", "| Category | Traps | Flagged | False positive rate |", "|---|---:|---:|---:|"]
        for category, values in result.trap_categories.items():
            md.append(f"| {_md(category)} | {values['traps']} | {values['flagged']} | {values['false_positive_rate']:.2%} |")
        md += ["", "## Flagged traps", "", "| Trap ID | File | Line | CWE | Rule |", "|---|---|---:|---|---|"]
        for match in result.traps:
            if match.detected:
                t = match.truth
                md.append(f"| {t.case_id} | {_md(t.file)} | {t.line} | {t.cwe} | {_md(match.finding.rule_id)} |")
        md.append("")
    md += ["## Missed cases", "", "| Case ID | File | Line | CWE | Scenario |", "|---|---|---:|---|---|"]
    for match in result.cases:
        if not match.detected:
            t = match.truth
            md.append(f"| {t.case_id} | {_md(t.file)} | {t.line} | {t.cwe} | {_md(t.scenario)} |")
    md += ["", "## False positives and unverified alerts", "", "| File | Region | CWE | Rule | Message |",
           "|---|---|---|---|---|"]
    for finding in result.false_positives:
        md.append(f"| {_md(finding.file)} | {finding.line}-{finding.region_end} | {_md(', '.join(finding.cwes))}"
                  f" | {_md(finding.rule_id)} | {_md(finding.message)} |")
    md_path = directory / f"{stem}.md"
    md_path.write_text("\n".join(md) + "\n", encoding="utf-8")
    # Render Markdown tables without trusting any scanner-provided HTML.
    html_rows = []
    for line in md:
        if line.startswith("!["):
            continue
        html_rows.append(html.escape(line))
    html_path = directory / f"{stem}.html"
    html_path.write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        f"<title>{html.escape(tool_name)} results</title>"
        '<style>body{font:15px system-ui;margin:2rem}pre{white-space:pre-wrap}svg{max-width:100%;height:auto}</style>'
        f"<h1>{html.escape(tool_name)} results</h1>{_chart('Category recall', result.breakdowns['category'])}"
        f"{_chart('Tier recall', result.breakdowns['tier'])}<pre>{chr(10).join(html_rows)}</pre></html>",
        encoding="utf-8",
    )
    cases_path = directory / f"{stem}_cases.csv"
    with cases_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=[
            "case_id", "file", "line", "cwe", "detected", "match_type", "matched_rule_id", "matched_line",
        ], lineterminator="\n")
        writer.writeheader()
        for match in result.cases:
            writer.writerow({
                "case_id": match.truth.case_id, "file": match.truth.file, "line": match.truth.line,
                "cwe": match.truth.cwe, "detected": str(match.detected).lower(), "match_type": match.match_type,
                "matched_rule_id": match.finding.rule_id if match.finding else "",
                "matched_line": match.finding.line if match.finding else "",
            })
    summary = {
        "tool": tool_name, "date": date, "benchmark_score": result.benchmark_score, "grade": result.grade,
        "benchmark_score_interval": [score_low, score_high],
        "trusted": result.trusted, "metrics": result.metrics, "targets": result.targets,
        "breakdowns": result.breakdowns, "duplicates": result.duplicates,
        "trap_categories": result.trap_categories,
        "flagged_traps": [match.truth.case_id for match in result.traps if match.detected],
        "scorer": version,
    }
    summary_path = directory / f"{stem}_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    summaries = [json.loads(path.read_text(encoding="utf-8")) for path in sorted(directory.glob("*_summary.json"))]
    if len(summaries) > 1:
        comparison = ["# Tool comparison", "",
                      "Benchmark score is the weighted 0-100 score. Youden score is recall minus trap false positive rate. "
                      "Scorer is the commit of the scoring code (+ if scoring files were modified).", "",
                      "| Tool | Date | Benchmark score | Grade | Recall | Precision | General Python recall"
                      " | Taint recall | Config recall | Trap FPR | Youden score | Trusted | Scorer |",
                      "|---|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---|---|"]
        for row in summaries:
            general = row["breakdowns"]["part"].get("General Python", {}).get("recall", 0)
            flows = [
                f"{row['metrics'][name]:.2%}" if name in row["metrics"] else "n/a"
                for name in ("taint_recall", "config_recall", "trap_false_positive_rate", "youden_score")
            ]
            # v1.1 summaries predate the rename and store the weighted score as "score".
            weighted = row.get("benchmark_score", row.get("score"))
            scorer = row.get("scorer", {})
            stamp = (scorer.get("commit", "unknown")[:12] + ("+" if scorer.get("modified") == "yes" else "")) if scorer else "n/a"
            comparison.append(
                f"| {_md(row['tool'])} | {_md(row['date'])} | {weighted:.2f} | {row['grade']}"
                f" | {row['metrics']['recall']:.2%} | {row['metrics']['precision']:.2%}"
                f" | {general:.2%} | {' | '.join(flows)} | {'yes' if row['trusted'] else 'no'} | {stamp} |"
            )
        (directory / "comparison.md").write_text("\n".join(comparison) + "\n", encoding="utf-8")
    return {"markdown": md_path, "html": html_path, "cases": cases_path, "summary": summary_path}


def main() -> None:
    parser = argparse.ArgumentParser(description="Score SARIF 2.1.0, JSON or CSV findings")
    parser.add_argument("--ground-truth", type=Path, default=Path("benchmark/ground_truth.csv"))
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--tool-name", required=True)
    parser.add_argument("--reports-dir", type=Path, default=Path("benchmark/reports"))
    parser.add_argument("--families", type=Path, default=Path(__file__).with_name("cwe_equivalence.json"))
    parser.add_argument("--require-pass", action="store_true")
    args = parser.parse_args()
    try:
        truth = read_truth(args.ground_truth, args.ground_truth.with_name("cases.csv"))
        findings = load_results(args.results)
        root = args.ground_truth.resolve().parents[1]
        result = evaluate(truth, findings, load_families(args.families), import_lines(root, {f.file for f in findings}))
        outputs = write_reports(result, args.tool_name, args.reports_dir)
    except (ValueError, KeyError, TypeError, OSError, csv.Error) as error:
        parser.exit(2, f"Scoring failed: {error}\n")
    print(json.dumps({"benchmark_score": result.benchmark_score, "grade": result.grade, "trusted": result.trusted,
                      "metrics": result.metrics, "reports": {k: str(v) for k, v in outputs.items()}}, indent=2))
    if args.require_pass and not result.trusted:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
