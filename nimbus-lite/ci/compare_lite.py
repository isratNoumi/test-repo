"""Compare a Lite score with the last stored result for the same tool; used by run_lite.sh (step 6).

    python ci/compare_lite.py --summary <new _summary.json> --stored <stored .json> [--recall-drop 3] [--fpr-rise 3] [--update]

Exit 0 when strict recall has not dropped more than ``--recall-drop`` percentage points below the stored result and
the trap false positive rate has not risen more than ``--fpr-rise`` points; exit 1 otherwise. With no stored result
the run is recorded as the first one and passes. ``--update`` stores the new result after a passing run.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--summary", type=Path, required=True)
    parser.add_argument("--stored", type=Path, required=True)
    parser.add_argument("--recall-drop", type=float, default=3.0, help="allowed drop in strict recall, percentage points")
    parser.add_argument("--fpr-rise", type=float, default=3.0, help="allowed rise in trap false positive rate, percentage points")
    parser.add_argument("--update", action="store_true")
    args = parser.parse_args()

    metrics = json.loads(args.summary.read_text(encoding="utf-8"))["metrics"]
    new = {"recall": metrics["recall"], "trap_false_positive_rate": metrics["trap_false_positive_rate"],
           "detected": metrics["detected"], "traps_flagged": metrics["traps_flagged"]}
    if not args.stored.exists():
        print(f"No stored result at {args.stored}; recording this run: recall {new['recall']:.1%}, trap FPR {new['trap_false_positive_rate']:.1%}")
        args.stored.parent.mkdir(parents=True, exist_ok=True)
        args.stored.write_text(json.dumps(new, indent=1) + "\n", encoding="utf-8")
        return
    old = json.loads(args.stored.read_text(encoding="utf-8"))
    recall_drop = (old["recall"] - new["recall"]) * 100
    fpr_rise = (new["trap_false_positive_rate"] - old["trap_false_positive_rate"]) * 100
    print(f"strict recall {old['recall']:.1%} -> {new['recall']:.1%} ({-recall_drop:+.1f} pts, {old['detected']} -> {new['detected']} cases); "
          f"trap FPR {old['trap_false_positive_rate']:.1%} -> {new['trap_false_positive_rate']:.1%} ({fpr_rise:+.1f} pts)")
    failures = []
    if recall_drop > args.recall_drop + 1e-9:
        failures.append(f"strict recall dropped {recall_drop:.1f} pts (allowed {args.recall_drop:g})")
    if fpr_rise > args.fpr_rise + 1e-9:
        failures.append(f"trap false positive rate rose {fpr_rise:.1f} pts (allowed {args.fpr_rise:g})")
    if failures:
        print("FAIL: " + "; ".join(failures))
        sys.exit(1)
    print("PASS")
    if args.update:
        args.stored.write_text(json.dumps(new, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
