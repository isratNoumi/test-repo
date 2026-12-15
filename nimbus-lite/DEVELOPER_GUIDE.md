# Nimbus Lite v1: developer guide

Nimbus Lite is our internal SAST benchmark in small form: a 10,700-line Python service with **100 real
vulnerabilities and 35 safe look-alikes (traps)**. Scan it on every pull request or nightly. If a scanner change makes
the scanner find fewer of the 100 or flag more of the 35, the Lite gate fails before the change ships.

Lite is a **regression alarm**. It tells you whether a change made things worse, not how good the scanner is. Claims
about the scanner's quality come only from the full Nimbus Desk benchmark, which the benchmark owner runs.

## What you receive

| File | Use |
|---|---|
| `DEVELOPER_GUIDE.md` | This guide |
| `scan/nimbus-lite-v1.zip` and `.sha256` | The code to scan: `app/` and `requirements.txt` |
| `ci/run_lite.sh` | The gate: scores your results and compares them with the last stored result |
| `ci/compare_lite.py` | Used by the gate |
| `ci/scorer-v13/` | The benchmark's frozen scorer (9 files, Python standard library only), unchanged |
| `results/ci/*.json` | The last stored result per scanner: recall, trap rate and counts only |

The answer key is not in the kit. The benchmark owner gives it to your CI as a secret (see section 4).

## Rules

1. **Do not tune the scanner to Lite.** Do not look for the Lite cases, write rules for single cases, or change the
   scanner until a particular finding appears. Lite is useful only while it stays blind.
2. **Keep the answer key secret.** Do not print it, commit it, upload it as a build artifact or copy it to your machine.
   The gate prints only totals and deletes the per-case reports.
3. **Do not publish Lite numbers.** Lite scores are not comparable with full-benchmark scores and are not a benchmark
   result.
4. **Scan the zip as it is.** Do not edit the code, add configuration files to it or scan it together with other code.
5. **Report suspected answer-key errors to the benchmark owner.** If you are sure a finding is a real issue, or that a
   case cannot be found, tell the owner. Do not work around it in the scanner.

## 1. Scan

```
sha256sum -c scan/nimbus-lite-v1.zip.sha256
# expected: 0225fad2b09e7e01557392c19ce6559d53f9dc76a7dd1556b031eea228665537
unzip -q scan/nimbus-lite-v1.zip -d nimbus-lite
<scanner> nimbus-lite/app ... --output results.sarif
```

- Scan the whole `app/` folder in one run, with the settings you ship by default.
- Turn off dependency (SCA) scanning, or export SAST findings only: `requirements.txt` findings count as false positives.
- The scan needs no network access, no database and no running service.

## 2. Export

SARIF 2.1.0 is preferred. JSON, CSV and GitLab SAST reports also work. Every finding needs a file, a line and a CWE.

| Field | Where in SARIF | Why it matters |
|---|---|---|
| File | `results[].locations[0].physicalLocation.artifactLocation.uri` | Must contain `app/`; anything before the last `app/` is dropped |
| Line | `region.startLine` (`endLine` optional) | Must be within 3 lines of the vulnerable line |
| CWE | rule `properties.tags` (`CWE-89` or `external/cwe/cwe-89`), `properties.cwe` on the result or rule, or `taxa` | A finding with no CWE can never count |
| Rule ID, level, message | `ruleId`, `level`, `message.text` | For people reading the report; not scored |

- **Line:** report the line of the dangerous call or setting, not the start of the function.
- **CWE:** use the most specific CWE you can; a CWE from the same family also counts (see 3.1).
- **No hand filtering:** export everything the scanner shows by default.
- **Suppressions do not hide findings:** SARIF `suppressions`, `baselineState` and custom status fields are ignored.
  If the scanner drops a finding, leave it out of the export.
- **JSON or CSV:** an array of findings (or an object with a `findings` array) or a CSV with a header row, using
  `file`, `line`, `cwe`, `rule_id`, `severity`, `message` and optional `end_line`.

## 3. How you are scored

The scorer is the frozen Nimbus Desk v1.3 scorer, unchanged. Only the answer key is the Lite one.

### 3.1 When a finding counts

A finding **detects** a vulnerability when all three hold:

1. **Same file.**
2. **Close enough:** the finding's line range overlaps the vulnerable line plus or minus 3 lines.
3. **Right weakness:** the finding's CWE is the case's CWE, or a CWE in the same family. Families group CWEs that
   name one weakness; for example CWE-78 (OS command injection) and CWE-77 and CWE-88 form one family.

| Situation | Result |
|---|---|
| Right file, within 3 lines, right CWE or family | Detected |
| Right file, within 3 lines, no CWE | Not detected ("location only") |
| Right file, within 3 lines, wrong CWE | Not detected, and a false positive |
| More than 3 lines away, or another file | Not detected, and a false positive |
| Several findings on one vulnerability | Detected once; the extra findings are duplicates, not false positives |

Exact duplicates (same file, lines, CWEs and rule) are merged before matching.

### 3.2 False positives and traps

- **False positive:** a finding that detects none of the 100 vulnerabilities. This includes findings on
  `requirements.txt` and findings on real issues that are not in the answer key.
- **Trap:** safe code that looks like a vulnerability, using the same dangerous API as a real case but with a working
  guard (a path checked against its folder, an allowlisted URL, `shell=False` with a fixed argument list, a
  parameterised query, `weights_only=True`, prompt text kept in the user turn). A trap is **flagged** when a finding
  would have detected it if it were a vulnerability. A good scanner flags none.

### 3.3 The numbers

| Metric | How it is computed | What it tells you |
|---|---|---|
| **Strict recall** | detected / 100 | **What the gate watches**: how many of the 100 the scanner finds |
| **Trap false positive rate** | flagged traps / 35 | **What the gate watches**: how often the scanner cries wolf on safe look-alikes |
| Precision | detected / (detected + false positives) | How much of the output is a real benchmark finding |
| F1 | 2 x precision x recall / (precision + recall) | Balance of the two |
| Youden score | recall minus trap false positive rate | Finds real issues without flagging look-alikes |
| Must-find recall | detected / 46 must-find cases (Critical or High, simple data flows) | The cases no scanner should miss |
| Severity-weighted recall | detected weight / total weight; Critical 4, High 3, Medium 2 | Recall that counts serious issues more |
| Frequency-weighted recall | the same, weighted by how often each weakness appears in real advisories | Recall that counts common issues more |
| CWE accuracy | exact-CWE detections / detections | Labelling quality |
| Tier T3 + T4 recall | detected / 34 hard cases (long or cross-file data flows) | Depth of analysis |

**Benchmark score** (0 to 100), as in the full benchmark:

```
100 x (0.30 must-find recall + 0.20 frequency-weighted recall + 0.15 severity-weighted recall
       + 0.15 precision + 0.10 CWE accuracy + 0.10 tier T3 + T4 recall)
```

Grades are A from 85, B from 75, C from 60 and D below. With only 100 cases, a Lite score or grade is not a
measurement of the scanner; read it only as a change from the last run.

### 3.4 What one case is worth

- 1 vulnerability = **1 point** of strict recall. A 3-point gate means more than 3 cases lost.
- 1 trap = **2.9 points** of trap false positive rate. A 3-point gate means a second new trap fails the gate.
- Lite's groups are small (10 to 33 cases), so one case moves a group's figure by 3 to 10 points.

### 3.5 What is in Lite (totals only)

| Group | Lite cases |
|---|---|
| General Python / LLM, MCP and AI code | 67 / 33 |
| Flask / FastAPI / Django / plain Python (CLI, pipelines, jobs) / MCP and agents | 27 / 27 / 16 / 18 / 12 |
| Taint (input reaches a dangerous call) / configuration / policy (missing checks) / AI semantic (prompt handling) | 66 / 11 / 17 / 6 |
| Difficulty tier T1 (direct) / T2 / T3 / T4 (long or cross-file flows) | 33 / 33 / 24 / 10 |

All 25 CWE families of the full benchmark are present (45 distinct CWEs). The 35 traps are spread over the same
frameworks and kinds.

### 3.6 Free scanners on Lite, for reference

| Scanner | Detected / 100 | Traps flagged / 35 | Precision | Scan time |
|---|---:|---:|---:|---:|
| Semgrep OSS 1.125.0, community rules | 26 | 2 | 28.3% | about 2 min |
| CodeQL 2.27.6, security-extended | 29 | 3 | 63.0% | about 1.5 min |
| CodeQL 2.27.6, security-extended with local sources | 35 | 5 | 34.7% | about 1.5 min |

## 4. CI gate

```
LITE_ANSWER_KEY=<decoded key file> ci/run_lite.sh <scanner-name> results.sarif [--recall-drop 3] [--fpr-rise 3] [--update]
```

The gate:

1. checks the answer key's SHA-256 and the bundled scorer's files;
2. scores `results.sarif` exactly as the benchmark owner does;
3. prints one line of totals, for example
   `Nimbus Lite: detected 35/100 (strict recall 35.0%), traps flagged 5/35 (trap FPR 14.3%), precision 34.7%, ...`;
4. compares with `results/ci/<scanner-name>.json` and deletes the per-case reports.

| Exit | Meaning |
|---|---|
| 0 | PASS: recall did not drop more than 3 points and the trap rate did not rise more than 3 points; or this was the first run, which is now stored |
| 1 | FAIL: the line above says which limit was crossed |
| 2 | The gate could not run: missing or wrong answer key, changed scorer files, or bad arguments |

The thresholds are set by the benchmark owner; 3 and 3 are the defaults. Use one fixed `<scanner-name>` per scanner
configuration, for example `pr-security-agent-engine`.

**Stored result.** After an intended improvement passes, run with `--update` and commit the changed
`results/ci/<scanner-name>.json`, so later changes are compared with the better result. If a change is meant to trade
recall for something else and the gate fails, ask the benchmark owner before updating the stored result.

**Setup.** The benchmark owner gives your CI the answer key as a secret: the key gzip-compressed and base64-encoded,
about 11 KB. Decode it into a temporary file in the job and point `LITE_ANSWER_KEY` at it. Needs `bash`, `unzip`,
`base64`, `gunzip` and Python 3.11 or later; no Python packages.

GitHub Actions:

```yaml
- name: Nimbus Lite gate
  env:
    NIMBUS_LITE_KEY: ${{ secrets.NIMBUS_LITE_KEY }}
  run: |
    key="$RUNNER_TEMP/nimbus-lite-key.csv"
    printf '%s' "$NIMBUS_LITE_KEY" | base64 -d | gunzip > "$key"
    unzip -q nimbus-lite/scan/nimbus-lite-v1.zip -d "$RUNNER_TEMP/scan"
    <scanner> "$RUNNER_TEMP/scan/app" --output "$RUNNER_TEMP/lite.sarif"
    LITE_ANSWER_KEY="$key" PYTHON=python3 nimbus-lite/ci/run_lite.sh <scanner-name> "$RUNNER_TEMP/lite.sarif"
```

GitLab CI:

```yaml
nimbus-lite:
  script:
    - printf '%s' "$NIMBUS_LITE_KEY" | base64 -d | gunzip > "$CI_BUILDS_DIR/nimbus-lite-key.csv"
    - unzip -q nimbus-lite/scan/nimbus-lite-v1.zip -d scan
    - <scanner> scan/app --output lite.sarif
    - LITE_ANSWER_KEY="$CI_BUILDS_DIR/nimbus-lite-key.csv" nimbus-lite/ci/run_lite.sh <scanner-name> lite.sarif
```

Secrets are not available to jobs from forks; run the gate on branches of the main repository. Do not add the
decoded key, the scan results or any scorer output as a job artifact.

## 5. Troubleshooting

| Problem | Likely cause | Fix |
|---|---|---|
| Recall 0% but the scanner found a lot | Paths without `app/`, or no CWE in the export | Export paths containing `app/` and a CWE on every finding |
| Many near misses | Scanner reports the function start | Report the line of the dangerous call |
| False positives on `requirements.txt` | Dependency scanning is on | Export SAST findings only |
| Exit 2, "Wrong Lite answer key" | The secret is outdated or mangled | Ask the benchmark owner for the current secret; check the decode command |
| Exit 2, "Bundled scorer file changed" | Files in `ci/scorer-v13/` were edited or line endings converted | Restore them from the kit; mark them binary in `.gitattributes` |
| Gate fails after a change that looks harmless | The change lost a few cases or flagged a trap | Treat it as a real regression; compare with the previous scanner build |
| You think the answer key is wrong | Possible | Tell the benchmark owner; do not tune around it |

Add this to `.gitattributes` where you keep the kit, so checksums stay valid:

```
nimbus-lite/scan/** -text
nimbus-lite/ci/scorer-v13/** -text
nimbus-lite/ci/*.sh text eol=lf
```

## 6. Lite and the full benchmark

| | Nimbus Lite v1 | Nimbus Desk v1.3 (full) |
|---|---|---|
| Size | 100 vulnerabilities, 35 traps, about 10,700 lines | 287 vulnerabilities, 100 traps, about 20,500 lines |
| Who runs it | Your CI, on every change | The benchmark owner, for releases |
| Use | Did this change make the scanner worse? | How good is the scanner? |
| Numbers may be published | No | Per the owner's rules |

Lite v1 is derived from full v1.3. When the full benchmark gets a new version, a new Lite version follows; the
benchmark owner will send a new kit and a new secret.
