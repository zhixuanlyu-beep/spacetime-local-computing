"""M50 must reproduce the dynamic and the independent accounting paths."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT / "independent" / "m50"


class TestOnlineResidency(unittest.TestCase):
    def test_rebuild_bills(self):
        subprocess.run([sys.executable, str(LAB / "audit.py")], cwd=ROOT, check=True, timeout=900)

    @unittest.skipUnless(shutil.which("node"), "Node.js 18+ required for resident graph replay")
    def test_service(self):
        for script in ("runs", "analysis", "frontier"):
            with self.subTest(script=script):
                subprocess.run(["node", str(LAB / (script + ".cjs"))],
                               cwd=ROOT, check=True, timeout=1200)

    @unittest.skipUnless(shutil.which("node"), "Node.js 18+ required for individual replay")
    def test_trace(self):
        command = ["node", str(LAB / "runs.cjs"), "formula", "change",
                   "groups/learned", "62", "lease"]
        actual = json.loads(subprocess.check_output(command, cwd=ROOT))
        row = actual["row"]
        self.assertEqual(actual["close"]["resident"], [])
        self.assertEqual(len(actual["outputs"]), 320)
        self.assertEqual(len(actual["trace"]), row["calls"]+1)
        self.assertEqual(sum(b-a for a, b, _ in actual["intervals"]), row["rent"])
        self.assertEqual(sum(int(t["hit"]) for t in actual["trace"][:-1]), row["hits"])
        self.assertLessEqual(max(t["sites"] for t in actual["trace"]), 62)
        self.assertEqual(actual["trace"][-1]["sites"], 0)
