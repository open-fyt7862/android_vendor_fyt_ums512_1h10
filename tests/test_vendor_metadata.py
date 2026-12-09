#!/usr/bin/env python3
"""Host checks for the minimal LineageOS 22.2 vendor branch."""
import json
import os
import subprocess
import sys
import unittest

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
UNIT = "joying-jy-tq160n4g-1"


class VendorMetadataTest(unittest.TestCase):
    def test_manifest_is_unit_scoped_and_fail_closed(self):
        path = os.path.join(ROOT, "units", UNIT, "private-inputs.json")
        with open(path, encoding="utf-8") as source:
            manifest = json.load(source)
        self.assertEqual(manifest["unit"], UNIT)
        self.assertEqual(manifest["stockBuild"], "35420")
        self.assertEqual(len(manifest["files"]), 6)
        self.assertEqual(
            sorted(record["requiredWhen"] for record in manifest["files"].values()).count("always"), 2)
        self.assertTrue(all(record["sha256"] == "UNSET" for record in manifest["files"].values()))

    def test_private_bytes_are_not_tracked(self):
        result = subprocess.run(["git", "ls-files", "units/*/proprietary/**"], cwd=ROOT,
                                capture_output=True, text=True, check=True)
        self.assertEqual(result.stdout.splitlines(),
                         ["units/joying-jy-tq160n4g-1/proprietary/.gitkeep"])

    def test_verifier_rejects_unpinned_required_files(self):
        result = subprocess.run([sys.executable, os.path.join(ROOT, "verify-files.py"), "--unit", UNIT],
                                cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("sha256 is not pinned", result.stderr)


if __name__ == "__main__":
    unittest.main()
