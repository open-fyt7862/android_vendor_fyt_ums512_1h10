#!/usr/bin/env python3
"""Host checks for the minimal LineageOS 22.2 vendor branch."""
import json
import os
import subprocess
import sys
import unittest

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
UNIT = "joying-jy-tq160n4g-1"
STOCK_BUILD = "35420"
# Must match FYT_STOCK_FILES in the device tree's fyt-vendor-files.mk (under vendor/).
WIFI = {"vendor/etc/wifi_board_config.ini", "vendor/etc/wifi_board_config_aa.ini"}
BT = {"vendor/etc/bluetooth/bt_configure_pskey.ini", "vendor/etc/bluetooth/bt_configure_pskey_aa.ini",
      "vendor/etc/bluetooth/bt_configure_rf.ini", "vendor/etc/bluetooth/bt_configure_rf_aa.ini"}


def load_manifest():
    with open(os.path.join(ROOT, "units", UNIT, "private-inputs.json"), encoding="utf-8") as source:
        return json.load(source)


def verify(*args):
    return subprocess.run([sys.executable, os.path.join(ROOT, "verify-files.py")] + list(args),
                          cwd=ROOT, capture_output=True, text=True, timeout=60)


class VendorMetadataTest(unittest.TestCase):
    def test_manifest_is_unit_scoped_and_fail_closed(self):
        manifest = load_manifest()
        self.assertEqual(set(manifest), {"schemaVersion", "unit", "stockBuild", "files"})
        self.assertEqual(manifest["schemaVersion"], 1)
        self.assertEqual(manifest["unit"], UNIT)
        self.assertEqual(manifest["stockBuild"], STOCK_BUILD)
        self.assertTrue(all(record["sha256"] == "UNSET" for record in manifest["files"].values()))

    def test_requirements_match_bluetooth_paths(self):
        files = load_manifest()["files"]
        self.assertEqual(set(files), WIFI | BT)
        self.assertEqual({path for path, record in files.items() if record["requiredWhen"] == "always"}, WIFI)
        self.assertEqual({path for path, record in files.items() if record["requiredWhen"] == "bluetooth-path-a"},
                         BT)

    def test_private_bytes_are_not_tracked(self):
        result = subprocess.run(["git", "ls-files", "units/*/proprietary/**"], cwd=ROOT,
                                capture_output=True, text=True, check=True)
        self.assertEqual(result.stdout.splitlines(), ["units/%s/proprietary/.gitkeep" % UNIT])

    def test_proprietary_layout_is_ignored(self):
        for relative in sorted(WIFI | BT) + ["vendor/etc/anything.bin"]:
            path = "units/%s/proprietary/%s" % (UNIT, relative)
            with self.subTest(path=path):
                result = subprocess.run(["git", "check-ignore", "-q", "--no-index", path], cwd=ROOT)
                self.assertEqual(result.returncode, 0, "%s is not ignored" % path)
        keep = subprocess.run(["git", "check-ignore", "-q", "--no-index", "units/%s/proprietary/.gitkeep" % UNIT],
                              cwd=ROOT)
        self.assertEqual(keep.returncode, 1)

    def test_path_b_rejects_only_unpinned_wifi_inputs(self):
        result = verify("--unit", UNIT, "--stock-build", STOCK_BUILD)
        self.assertEqual(result.returncode, 1)
        failed = {line.split(": ")[1] for line in result.stderr.splitlines() if line.startswith("FAIL: ")}
        self.assertEqual(failed, WIFI)
        self.assertIn("sha256 is not pinned (UNSET)", result.stderr)

    def test_path_a_rejects_all_unpinned_inputs(self):
        result = verify("--unit", UNIT, "--bluetooth-path-a", "--stock-build", STOCK_BUILD)
        self.assertEqual(result.returncode, 1)
        failed = {line.split(": ")[1] for line in result.stderr.splitlines() if line.startswith("FAIL: ")}
        self.assertEqual(failed, WIFI | BT)

    def test_real_manifest_rejects_other_stock_build(self):
        result = verify("--unit", UNIT, "--stock-build", "35421")
        self.assertEqual(result.returncode, 1)
        self.assertIn("does not match --stock-build", result.stderr)

    def test_real_manifest_requires_stock_build(self):
        self.assertEqual(verify("--unit", UNIT).returncode, 2)


if __name__ == "__main__":
    unittest.main()
