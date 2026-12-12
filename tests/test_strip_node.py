import glob
import os
import shutil
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@unittest.skipUnless(shutil.which("node"), "node not on PATH")
class StripNodeTests(unittest.TestCase):
    def test_node_tests_pass(self):
        r = subprocess.run(["node", "--test", *sorted(glob.glob(os.path.join(ROOT, "strip", "test", "*.test.mjs")))], cwd=ROOT,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
