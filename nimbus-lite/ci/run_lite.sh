#!/usr/bin/env bash
# Nimbus Lite regression gate: score one scanner's results on the Lite scan zip and compare them with the last stored
# result for that scanner. Prints aggregate numbers only; no per-case result is printed or kept.
#
#   ci/run_lite.sh <scanner-name> <results.sarif|.json|.csv> [--recall-drop 3] [--fpr-rise 3] [--update]
#
# Fails (exit 1) if strict recall drops more than --recall-drop percentage points below the stored result, or the
# trap false positive rate rises more than --fpr-rise points (defaults 3 and 3; the benchmark owner sets them).
# The stored result is results/ci/<scanner-name>.json; the first run records it; --update replaces it after a pass.
# Exit 2 means the gate could not run (missing or wrong answer key, changed scorer, bad arguments).
#
# Environment:
#   LITE_ANSWER_KEY  path to the Lite answer key (in CI: decoded from a secret into a temporary file)
#   PYTHON           Python 3.11 or later (default: python3); the scorer needs only the standard library
#   SCORER_DIR       another checkout of the frozen v1.3 scorer (default: the bundled ci/scorer-v13)
set -euo pipefail

KEY_SHA256=14fe09b527e94280dc685b7882358f2dc1aa653dd6979c9b3ffbb717ede94ee4
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
lite="$(cd "$here/.." && pwd)"
python="${PYTHON:-python3}"
export PYTHONDONTWRITEBYTECODE=1

if [ "$#" -lt 2 ]; then
    sed -n '2,16p' "$0"
    exit 2
fi
tool="$1"
results="$(cd "$(dirname "$2")" && pwd)/$(basename "$2")"
shift 2

key="${LITE_ANSWER_KEY:-$lite/benchmark/ground_truth.csv}"
if [ ! -f "$key" ]; then
    echo "Lite answer key not found. Set LITE_ANSWER_KEY to the decoded key file." >&2
    exit 2
fi
actual="$("$python" -c "import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],'rb').read().replace(b'\r\n', b'\n')).hexdigest())" "$key")"
if [ "$actual" != "$KEY_SHA256" ]; then
    echo "Wrong Lite answer key: expected SHA-256 $KEY_SHA256, got $actual" >&2
    exit 2
fi

scorer="${SCORER_DIR:-$here/scorer-v13}"
if [ -z "${SCORER_DIR:-}" ]; then
    "$python" - "$scorer" <<'PY' || exit 2
import hashlib, pathlib, sys
root = pathlib.Path(sys.argv[1])
for line in (root / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
    digest, name = line.split(maxsplit=1)
    if hashlib.sha256((root / name).read_bytes()).hexdigest() != digest:
        sys.exit(f"Bundled scorer file changed: {name}")
PY
fi

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
# Score exactly as the owner does: the key in <root>/benchmark and the scanned app/ next to it.
mkdir -p "$work/benchmark"
cp "$key" "$work/benchmark/ground_truth.csv"
"$python" -c "import sys, zipfile; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])" "$lite/scan/nimbus-lite-v1.zip" "$work"
"$python" "$scorer/benchmark/score.py" --ground-truth "$work/benchmark/ground_truth.csv" \
    --results "$results" --tool-name "lite-$tool" --reports-dir "$work/reports" > "$work/score.json"

summary="$("$python" -c "import json,sys; print(json.load(open(sys.argv[1]))['reports']['summary'])" "$work/score.json")"
"$python" - "$summary" <<'PY'
import json, sys
data = json.load(open(sys.argv[1], encoding="utf-8"))
m = data["metrics"]
print(f"Nimbus Lite: detected {m['detected']}/{m['total']} (strict recall {m['recall']:.1%}), traps flagged "
      f"{m['traps_flagged']}/{m['trap_count']} (trap FPR {m['trap_false_positive_rate']:.1%}), precision {m['precision']:.1%}, "
      f"false positives {m['false_positives']}, benchmark score {data['benchmark_score']:.2f}")
PY
"$python" "$here/compare_lite.py" --summary "$summary" --stored "$lite/results/ci/$tool.json" "$@"
