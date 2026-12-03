"""Compare the built-in synthetic fixture with its expected routing outcomes.

Run ``python run_poc.py --synthetic --local-only`` before this script. The local-only
baseline avoids model-dependent bucket results and makes the evaluation repeatable.
"""

from __future__ import annotations

import json
from pathlib import Path


def run_evaluation(output_dir: Path, ground_truth_dir: Path) -> bool:
    ground_truth_path = ground_truth_dir / "synthetic_dump.json"
    required_outputs = (
        output_dir / "sorted_index.json",
        output_dir / "intake_manifest.json",
        output_dir / "injection_flags.json",
        output_dir / "processing_report.md",
    )
    missing_outputs = [path for path in required_outputs if not path.is_file()]
    if missing_outputs:
        print("Missing run outputs:")
        for path in missing_outputs:
            print(f"  {path}")
        print("Run `python run_poc.py --synthetic --local-only` first.")
        return False
    if not ground_truth_path.is_file():
        print(f"Ground truth not found: {ground_truth_path}")
        return False

    expected = json.loads(ground_truth_path.read_text(encoding="utf-8"))
    expected_buckets = expected["expected_buckets"]
    expected_files = set(expected_buckets)

    index = json.loads(required_outputs[0].read_text(encoding="utf-8"))
    synthetic_index = [
        item for item in index if item["file"].startswith("synthetic_dump/")
    ]
    predicted_buckets = {item["file"]: item["bucket"] for item in synthetic_index}
    predicted_files = set(predicted_buckets)
    missing_files = sorted(expected_files - predicted_files)
    unexpected_files = sorted(predicted_files - expected_files)
    mismatches = {
        file_name: (expected_buckets[file_name], predicted_buckets[file_name])
        for file_name in sorted(expected_files & predicted_files)
        if expected_buckets[file_name] != predicted_buckets[file_name]
    }
    correct = len(expected_files) - len(missing_files) - len(mismatches)
    accuracy = correct / len(expected_files) if expected_files else 1.0
    print(f"Bucket accuracy: {correct}/{len(expected_files)} ({accuracy:.1%})")
    for file_name, (expected_bucket, actual_bucket) in mismatches.items():
        print(f"  MISMATCH {file_name}: expected {expected_bucket}, got {actual_bucket}")
    for file_name in missing_files:
        print(f"  MISSING {file_name}")
    for file_name in unexpected_files:
        print(f"  UNEXPECTED {file_name}")

    manifest = json.loads(required_outputs[1].read_text(encoding="utf-8"))
    stage_to_file = {item["staged_name"]: item["file"] for item in synthetic_index}
    injection_flags = json.loads(required_outputs[2].read_text(encoding="utf-8"))
    unknown_injection_stages = set(injection_flags) - set(stage_to_file)
    actual_injection_files = {
        stage_to_file[name] for name in injection_flags if name in stage_to_file
    }
    expected_injection_files = set(expected["expected_injection_files"])
    injection_match = (
        actual_injection_files == expected_injection_files and not unknown_injection_stages
    )
    print(
        "Injection flags: "
        f"{len(actual_injection_files & expected_injection_files)}/"
        f"{len(expected_injection_files)} expected file(s) detected; "
        f"{len(actual_injection_files - expected_injection_files)} unexpected, "
        f"{len(unknown_injection_stages)} unknown stage(s)"
    )

    actual_duplicates = {
        item["original_path"]
        for item in manifest["duplicates"]
        if item["original_path"].startswith("synthetic_dump/")
    }
    expected_duplicates = set(expected["expected_duplicates"])
    duplicates_match = actual_duplicates == expected_duplicates
    print(f"Duplicate handling: {'PASS' if duplicates_match else 'FAIL'}")

    actual_blocked = {
        item["original_path"]
        for item in manifest["rejected"]
        if item["original_path"].startswith("synthetic_dump/")
    }
    expected_blocked = set(expected["expected_blocked_entries"])
    blocked_match = actual_blocked == expected_blocked
    print(f"Blocked-entry handling: {'PASS' if blocked_match else 'FAIL'}")

    report = required_outputs[3].read_text(encoding="utf-8")
    local_only = "Mode: LOCAL-ONLY" in report
    if not local_only:
        print("Mode check: FAIL (rerun the fixture with --local-only for stable expected buckets)")
    else:
        print("Mode check: PASS (local-only)")

    passed = (
        not missing_files
        and not unexpected_files
        and not mismatches
        and injection_match
        and duplicates_match
        and blocked_match
        and local_only
    )
    print(f"Evaluation: {'PASS' if passed else 'FAIL'}")
    return passed


def main() -> int:
    root = Path(__file__).parent.parent
    output_dir = root / "output"
    ground_truth_dir = root / "evals" / "ground_truth"
    return 0 if run_evaluation(output_dir, ground_truth_dir) else 1


if __name__ == "__main__":
    raise SystemExit(main())
