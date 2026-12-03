from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from evals.run_basic_eval import run_evaluation


class EvaluationTests(unittest.TestCase):
    def _write_fixture_outputs(self, output_dir: Path, wrong_bucket: bool = False) -> None:
        ground_truth_path = Path(__file__).parent.parent / "evals" / "ground_truth" / "synthetic_dump.json"
        ground_truth = json.loads(ground_truth_path.read_text(encoding="utf-8"))
        index = []
        injection_flags = {}
        for index_number, (file_name, bucket) in enumerate(ground_truth["expected_buckets"].items()):
            if wrong_bucket and index_number == 0:
                bucket = "trash" if bucket != "trash" else "arguable"
            staged_name = f"stage-{index_number}"
            index.append({
                "file": file_name,
                "staged_name": staged_name,
                "bucket": bucket,
            })
            if file_name in ground_truth["expected_injection_files"]:
                injection_flags[staged_name] = ["instruction-like text"]

        manifest = {
            "duplicates": [
                {"original_path": path} for path in ground_truth["expected_duplicates"]
            ],
            "rejected": [
                {"original_path": path} for path in ground_truth["expected_blocked_entries"]
            ],
        }
        (output_dir / "sorted_index.json").write_text(json.dumps(index), encoding="utf-8")
        (output_dir / "intake_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        (output_dir / "injection_flags.json").write_text(json.dumps(injection_flags), encoding="utf-8")
        (output_dir / "processing_report.md").write_text(
            "Mode: LOCAL-ONLY (no external AI)\n", encoding="utf-8"
        )

    def test_synthetic_ground_truth_passes(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir)
            self._write_fixture_outputs(output_dir)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertTrue(run_evaluation(
                    output_dir,
                    Path(__file__).parent.parent / "evals" / "ground_truth",
                ))

    def test_bucket_mismatch_fails_evaluation(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir)
            self._write_fixture_outputs(output_dir, wrong_bucket=True)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertFalse(run_evaluation(
                    output_dir,
                    Path(__file__).parent.parent / "evals" / "ground_truth",
                ))


if __name__ == "__main__":
    unittest.main()
