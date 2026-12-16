"""Exercise the report using the archived paired observations."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAIRED = ROOT / "measurements/paired"


def report(directory: Path) -> str:
    return subprocess.check_output(
        [sys.executable, str(ROOT / "benchmarks/compare.py"), str(directory)],
        text=True,
    )


class ComparisonTests(unittest.TestCase):
    def test_archived_medians(self) -> None:
        table = report(PAIRED)
        self.assertIn("| Cold s | 11.209 | 9.904 | −11.6% |", table)
        self.assertIn("| Test EXEs | 11 | 7 | −4 |", table)

    def test_order_and_moving_refs(self) -> None:
        for before, after in [("z-before", "a-after"), ("HEAD", "HEAD")]:
            with self.subTest(before=before), tempfile.TemporaryDirectory() as temp:
                for index, source in enumerate(sorted(PAIRED.glob("*/result.json"))):
                    sample = json.loads(source.read_text())
                    sample["sample_index"] = index
                    sample["ref"] = before if sample["ref"] == "00-baseline" else after
                    # Directory order deliberately contradicts measurement order.
                    destination = Path(temp) / str(10 - index)
                    destination.mkdir()
                    (destination / "result.json").write_text(json.dumps(sample))
                table = report(Path(temp))
                self.assertIn("| Cold s | 11.209 | 9.904 | −11.6% |", table)
                self.assertEqual(table.count("n=3"), 2)
