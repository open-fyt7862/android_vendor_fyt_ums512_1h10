#!/usr/bin/env python3
"""Positive and negative tests for verify-files.py.

Every fixture is built in a temporary copy of the repository layout from synthetic bytes. No
proprietary file is read, copied or needed.
"""
import sys

# The vendor checkout must stay clean for candidate/release builds (the device tree's
# release-manifest.py check-tree): no __pycache__ from loading verify-files.py.
sys.dont_write_bytecode = True

import copy
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
UNIT = "test-unit"
BUILD = "35420"
WIFI = ["vendor/etc/wifi_board_config.ini", "vendor/etc/wifi_board_config_aa.ini"]
BT = ["vendor/etc/bluetooth/bt_configure_pskey.ini", "vendor/etc/bluetooth/bt_configure_pskey_aa.ini",
      "vendor/etc/bluetooth/bt_configure_rf.ini", "vendor/etc/bluetooth/bt_configure_rf_aa.ini"]


def synthetic(relative):
    return ("synthetic test bytes for %s\n" % relative).encode("ascii")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def pinned_manifest(unit=UNIT, build=BUILD):
    files = {}
    for relative in WIFI:
        files[relative] = {"requiredWhen": "always", "sha256": sha(synthetic(relative))}
    for relative in BT:
        files[relative] = {"requiredWhen": "bluetooth-path-a", "sha256": sha(synthetic(relative))}
    return {"schemaVersion": 1, "unit": unit, "stockBuild": build, "files": files}


class Fixture:
    def __init__(self, tmp):
        self.root = os.path.join(tmp, "vendor")
        self.unit = os.path.join(self.root, "units", UNIT)
        self.private = os.path.join(self.unit, "proprietary")
        os.makedirs(self.private)
        shutil.copy2(os.path.join(ROOT, "verify-files.py"), os.path.join(self.root, "verify-files.py"))

    def write_manifest(self, manifest):
        text = manifest if isinstance(manifest, str) else json.dumps(manifest, indent=2)
        with open(os.path.join(self.unit, "private-inputs.json"), "w", encoding="utf-8") as out:
            out.write(text)

    def put(self, relative, data=None):
        path = os.path.join(self.private, *relative.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as out:
            out.write(synthetic(relative) if data is None else data)
        return path

    def run(self, *args):
        return subprocess.run([sys.executable, os.path.join(self.root, "verify-files.py")] + list(args),
                              cwd=self.root, capture_output=True, text=True, timeout=60)


class VerifierTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.fx = Fixture(self._tmp.name)
        self.manifest = pinned_manifest()
        self.fx.write_manifest(self.manifest)

    def path_b(self, *extra):
        return self.fx.run("--unit", UNIT, "--stock-build", BUILD, *extra)

    def path_a(self, *extra):
        return self.fx.run("--unit", UNIT, "--bluetooth-path-a", "--stock-build", BUILD, *extra)

    def put_all(self):
        for relative in WIFI + BT:
            self.fx.put(relative)

    def assertPasses(self, result, count):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("private inputs verified: %d" % count, result.stdout)
        self.assertEqual(result.stderr, "")

    def assertFails(self, result, message, code=1):
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        self.assertIn(message, result.stderr)
        self.assertNotIn("private inputs verified", result.stdout)


class PositiveTest(VerifierTestCase):
    def test_path_b_needs_only_wifi_inis(self):
        for relative in WIFI:
            self.fx.put(relative)
        result = self.path_b()
        self.assertPasses(result, 2)
        self.assertIn("Bluetooth path B", result.stdout)
        for relative in BT:
            self.assertNotIn(relative, result.stdout)

    def test_path_b_ignores_unset_bluetooth_hashes(self):
        for relative in BT:
            self.manifest["files"][relative]["sha256"] = "UNSET"
        self.fx.write_manifest(self.manifest)
        for relative in WIFI:
            self.fx.put(relative)
        self.assertPasses(self.path_b(), 2)

    def test_path_b_does_not_read_wrong_bluetooth_bytes(self):
        for relative in WIFI:
            self.fx.put(relative)
        self.fx.put(BT[0], b"different\n")
        self.assertPasses(self.path_b(), 2)

    def test_path_a_needs_all_six(self):
        self.put_all()
        result = self.path_a()
        self.assertPasses(result, 6)
        self.assertIn("Bluetooth path A", result.stdout)
        for relative in WIFI + BT:
            self.assertIn("ok: %s" % relative, result.stdout)

    def test_option_order_does_not_matter(self):
        self.put_all()
        result = self.fx.run("--stock-build", BUILD, "--bluetooth-path-a", "--unit", UNIT)
        self.assertPasses(result, 6)
        result = self.fx.run("--stock-build=%s" % BUILD, "--unit=%s" % UNIT)
        self.assertPasses(result, 2)

    def test_unlisted_files_are_ignored(self):
        self.put_all()
        self.fx.put("vendor/etc/notes.txt", b"not an input\n")
        self.assertPasses(self.path_a(), 6)

    def test_alphanumeric_stock_build(self):
        manifest = pinned_manifest(build="QP1A.190711.020")
        self.fx.write_manifest(manifest)
        for relative in WIFI:
            self.fx.put(relative)
        self.assertPasses(self.fx.run("--unit", UNIT, "--stock-build", "QP1A.190711.020"), 2)


class InterfaceTest(VerifierTestCase):
    def setUp(self):
        super().setUp()
        self.put_all()

    def test_stock_build_is_required(self):
        self.assertFails(self.fx.run("--unit", UNIT), "--stock-build", code=2)
        self.assertFails(self.fx.run("--unit", UNIT, "--bluetooth-path-a"), "--stock-build", code=2)

    def test_unit_is_required(self):
        self.assertFails(self.fx.run("--stock-build", BUILD), "--unit", code=2)

    def test_abbreviations_are_rejected(self):
        self.assertFails(self.fx.run("--unit", UNIT, "--stock", BUILD), "--stock-build", code=2)
        self.assertFails(self.fx.run("--unit", UNIT, "--bluetooth", "--stock-build", BUILD),
                         "unrecognized arguments", code=2)
        self.assertFails(self.fx.run("--un", UNIT, "--stock-build", BUILD), "--unit", code=2)

    def test_unknown_arguments_are_rejected(self):
        self.assertFails(self.path_b("--bluetooth-path-b"), "unrecognized arguments", code=2)
        self.assertFails(self.path_b("extra"), "unrecognized arguments", code=2)

    def test_repeated_options_are_rejected(self):
        self.assertFails(self.fx.run("--unit", UNIT, "--unit", UNIT, "--stock-build", BUILD),
                         "more than once", code=2)
        self.assertFails(self.fx.run("--unit", UNIT, "--stock-build", BUILD, "--stock-build", BUILD),
                         "more than once", code=2)
        self.assertFails(self.path_a("--bluetooth-path-a"), "more than once", code=2)

    def test_invalid_unit_names_are_rejected(self):
        for unit in ["", "Test-Unit", "../test-unit", "test-unit/", "-test-unit", "test_unit", "a" * 64]:
            with self.subTest(unit=unit):
                self.assertFails(self.fx.run("--unit=" + unit, "--stock-build", BUILD), "invalid unit name", code=2)

    def test_invalid_stock_build_values_are_rejected(self):
        for build in ["", " ", "35420 ", "../35420", "35420/1", "-35420", "35420.", "a" * 65]:
            with self.subTest(build=build):
                self.assertFails(self.fx.run("--unit", UNIT, "--stock-build=" + build),
                                 "invalid --stock-build", code=2)


class StockBuildTest(VerifierTestCase):
    def setUp(self):
        super().setUp()
        self.put_all()

    def test_mismatched_stock_build_fails(self):
        result = self.fx.run("--unit", UNIT, "--stock-build", "35421")
        self.assertFails(result, "stockBuild '35420' does not match --stock-build '35421'")
        self.assertNotIn("ok:", result.stdout)

    def test_mismatched_stock_build_fails_on_path_a(self):
        self.assertFails(self.fx.run("--unit", UNIT, "--bluetooth-path-a", "--stock-build", "3542"),
                         "does not match --stock-build")

    def test_missing_stock_build_in_manifest_fails(self):
        del self.manifest["stockBuild"]
        self.fx.write_manifest(self.manifest)
        self.assertFails(self.path_b(), "missing ['stockBuild']")

    def test_non_string_or_empty_stock_build_fails(self):
        for value in [35420, None, "", "35420 ", ["35420"]]:
            with self.subTest(value=value):
                self.manifest["stockBuild"] = value
                self.fx.write_manifest(self.manifest)
                self.assertFails(self.path_b(), "stockBuild must be a non-empty build string")


class SchemaTest(VerifierTestCase):
    def setUp(self):
        super().setUp()
        self.put_all()

    def expect_schema_failure(self, manifest, message):
        self.fx.write_manifest(manifest)
        self.assertFails(self.path_b(), message)
        self.assertFails(self.path_a(), message)

    def test_unknown_required_when_fails_on_both_paths(self):
        for value in ["sometimes", "Always", "bluetooth-path-b", "bluetooth_path_a", "", None, True, 1, ["always"]]:
            with self.subTest(value=value):
                manifest = copy.deepcopy(self.manifest)
                manifest["files"][BT[0]]["requiredWhen"] = value
                self.expect_schema_failure(manifest, "unknown requiredWhen")

    def test_missing_required_when_fails(self):
        manifest = copy.deepcopy(self.manifest)
        del manifest["files"][WIFI[0]]["requiredWhen"]
        self.expect_schema_failure(manifest, "record keys must be exactly")

    def test_malformed_hashes_fail_even_when_not_required(self):
        good = sha(synthetic(BT[0]))
        for value in [good.upper(), good[:-1], good + "0", "sha256:" + good, "unset", "", None, 0, "z" * 64]:
            with self.subTest(value=value):
                manifest = copy.deepcopy(self.manifest)
                manifest["files"][BT[0]]["sha256"] = value
                self.expect_schema_failure(manifest, "sha256 must be UNSET or 64 lowercase hex digits")

    def test_missing_hash_fails(self):
        manifest = copy.deepcopy(self.manifest)
        del manifest["files"][WIFI[1]]["sha256"]
        self.expect_schema_failure(manifest, "record keys must be exactly")

    def test_extra_record_key_fails(self):
        manifest = copy.deepcopy(self.manifest)
        manifest["files"][WIFI[0]]["mode"] = "0644"
        self.expect_schema_failure(manifest, "record keys must be exactly")

    def test_record_must_be_an_object(self):
        manifest = copy.deepcopy(self.manifest)
        manifest["files"][WIFI[0]] = sha(synthetic(WIFI[0]))
        self.expect_schema_failure(manifest, "record keys must be exactly")

    def test_schema_version(self):
        for value in [2, 0, "1", 1.0, True, None]:
            with self.subTest(value=value):
                manifest = copy.deepcopy(self.manifest)
                manifest["schemaVersion"] = value
                self.expect_schema_failure(manifest, "schemaVersion must be the integer 1")

    def test_top_level_keys(self):
        for key in ["schemaVersion", "unit", "files"]:
            with self.subTest(missing=key):
                manifest = copy.deepcopy(self.manifest)
                del manifest[key]
                self.expect_schema_failure(manifest, "keys must be exactly")
        manifest = copy.deepcopy(self.manifest)
        manifest["comment"] = "x"
        self.expect_schema_failure(manifest, "unexpected ['comment']")

    def test_top_level_must_be_an_object(self):
        self.expect_schema_failure([self.manifest], "top level must be an object")

    def test_files_must_be_a_non_empty_object(self):
        for value in [{}, [], None, list(self.manifest["files"])]:
            with self.subTest(value=value):
                manifest = copy.deepcopy(self.manifest)
                manifest["files"] = value
                self.expect_schema_failure(manifest, "files must be a non-empty object")

    def test_unit_mismatch(self):
        manifest = copy.deepcopy(self.manifest)
        manifest["unit"] = "other-unit"
        self.expect_schema_failure(manifest, "does not match --unit")

    def test_invalid_json(self):
        self.expect_schema_failure("{", "invalid JSON")

    def test_non_standard_json_constants(self):
        text = json.dumps(self.manifest).replace('"schemaVersion": 1', '"schemaVersion": NaN')
        self.expect_schema_failure(text, "non-standard JSON constant NaN")

    def test_duplicate_json_keys(self):
        text = json.dumps(self.manifest)
        record = json.dumps(self.manifest["files"][WIFI[0]])
        duplicate = '"files": {"%s": %s, ' % (WIFI[0], record)
        self.expect_schema_failure(text.replace('"files": {', duplicate, 1), "duplicate JSON key")
        self.expect_schema_failure(text.replace('"unit":', '"unit": "x", "unit":', 1), "duplicate JSON key")

    def test_manifest_must_be_utf8(self):
        path = os.path.join(self.fx.unit, "private-inputs.json")
        with open(path, "wb") as out:
            out.write(b'{"unit": "\xff"}')
        self.assertFails(self.path_b(), "not UTF-8")

    def test_manifest_size_limit(self):
        self.expect_schema_failure(json.dumps(self.manifest) + " " * (64 * 1024), "larger than")

    def test_missing_manifest(self):
        os.unlink(os.path.join(self.fx.unit, "private-inputs.json"))
        self.assertFails(self.path_b(), "private-inputs.json: missing")

    def test_missing_unit(self):
        self.assertFails(self.fx.run("--unit", "other-unit", "--stock-build", BUILD), "units/other-unit: missing")


class PathSafetyTest(VerifierTestCase):
    def setUp(self):
        super().setUp()
        self.put_all()

    def with_path(self, relative, when="always"):
        manifest = copy.deepcopy(self.manifest)
        manifest["files"][relative] = {"requiredWhen": when, "sha256": "UNSET"}
        return manifest

    def test_unsafe_paths_fail_on_both_paths(self):
        unsafe = ["/etc/passwd", "../outside.ini", "vendor/../../outside.ini", "vendor/./etc/x.ini",
                  "vendor//etc/x.ini", "vendor/etc/", "vendor\\etc\\x.ini", "vendor/etc/.hidden",
                  ".gitkeep", "vendor/etc/x.ini\u0000", "vendor/etc/x y.ini", "vendor/etc/\u00e9.ini",
                  "~/x.ini", "-x.ini", "a/" * 128 + "x"]
        for relative in unsafe:
            for when in ["always", "bluetooth-path-a"]:
                with self.subTest(path=relative, requiredWhen=when):
                    self.fx.write_manifest(self.with_path(relative, when))
                    self.assertFails(self.path_b(), "unsafe path")
                    self.assertFails(self.path_a(), "unsafe path")

    def test_empty_path_fails(self):
        self.fx.write_manifest(self.with_path(""))
        self.assertFails(self.path_b(), "unsafe path")

    def test_case_folded_duplicate_paths_fail(self):
        relative = WIFI[0].replace("wifi", "WIFI")
        self.fx.write_manifest(self.with_path(relative, "bluetooth-path-a"))
        self.assertFails(self.path_b(), "same file on a case-insensitive filesystem")

    def test_file_that_is_also_a_parent_directory_fails(self):
        self.fx.write_manifest(self.with_path("vendor/etc/bluetooth", "bluetooth-path-a"))
        self.assertFails(self.path_b(), "is both a file and a parent directory")
        self.fx.write_manifest(self.with_path("Vendor/ETC", "bluetooth-path-a"))
        self.assertFails(self.path_b(), "is both a file and a parent directory")


class FileCheckTest(VerifierTestCase):
    def test_unset_required_hash_stays_fail_closed(self):
        self.put_all()
        manifest = copy.deepcopy(self.manifest)
        manifest["files"][WIFI[1]]["sha256"] = "UNSET"
        self.fx.write_manifest(manifest)
        result = self.path_b()
        self.assertFails(result, "%s: sha256 is not pinned (UNSET)" % WIFI[1])
        self.assertIn("ok: %s" % WIFI[0], result.stdout)

    def test_unset_bluetooth_hash_fails_on_path_a(self):
        self.put_all()
        manifest = copy.deepcopy(self.manifest)
        manifest["files"][BT[2]]["sha256"] = "UNSET"
        self.fx.write_manifest(manifest)
        self.assertFails(self.path_a(), "%s: sha256 is not pinned (UNSET)" % BT[2])

    def test_all_unset_fails_on_both_paths(self):
        self.put_all()
        manifest = copy.deepcopy(self.manifest)
        for record in manifest["files"].values():
            record["sha256"] = "UNSET"
        self.fx.write_manifest(manifest)
        self.assertFails(self.path_b(), "not pinned")
        result = self.path_a()
        self.assertFails(result, "not pinned")
        self.assertEqual(result.stderr.count("not pinned"), 6)

    def test_missing_wifi_file_fails(self):
        self.fx.put(WIFI[0])
        self.assertFails(self.path_b(), "%s: missing" % WIFI[1])

    def test_missing_bluetooth_file_fails_on_path_a(self):
        for relative in WIFI + BT[:3]:
            self.fx.put(relative)
        self.assertPasses(self.path_b(), 2)
        self.assertFails(self.path_a(), "%s: missing" % BT[3])

    def test_missing_proprietary_directory_fails(self):
        shutil.rmtree(self.fx.private)
        self.assertFails(self.path_b(), "proprietary: missing")

    def test_wrong_bytes_fail(self):
        self.put_all()
        for data in [b"", b"synthetic test bytes\n", synthetic(WIFI[0]) + b"\n", synthetic(WIFI[0])[:-1]]:
            with self.subTest(data=data):
                self.fx.put(WIFI[0], data)
                self.assertFails(self.path_b(), "%s: sha256 %s, want" % (WIFI[0], sha(data)))

    def test_swapped_files_fail(self):
        self.put_all()
        self.fx.put(BT[0], synthetic(BT[1]))
        self.assertPasses(self.path_b(), 2)
        self.assertFails(self.path_a(), "%s: sha256 %s, want" % (BT[0], sha(synthetic(BT[1]))))

    def test_all_failures_are_reported(self):
        self.fx.put(WIFI[0], b"wrong\n")
        result = self.path_a()
        self.assertFails(result, "sha256")
        self.assertEqual(result.stderr.count("FAIL:"), 6)

    def test_no_required_files_fails(self):
        manifest = copy.deepcopy(self.manifest)
        for relative in WIFI:
            del manifest["files"][relative]
        self.fx.write_manifest(manifest)
        self.put_all()
        self.assertFails(self.path_b(), "no private inputs are required")
        self.assertPasses(self.path_a(), 4)


@unittest.skipUnless(hasattr(os, "symlink"), "needs symlinks")
class SymlinkTest(VerifierTestCase):
    def setUp(self):
        super().setUp()
        self.put_all()
        self.outside = os.path.join(self._tmp.name, "outside")
        os.makedirs(self.outside)

    def test_file_symlink_with_correct_bytes_fails(self):
        target = os.path.join(self.outside, "wifi.ini")
        with open(target, "wb") as out:
            out.write(synthetic(WIFI[0]))
        link = os.path.join(self.fx.private, *WIFI[0].split("/"))
        os.unlink(link)
        os.symlink(target, link)
        self.assertFails(self.path_b(), "%s: must be a regular non-symlink file" % WIFI[0])

    def test_relative_file_symlink_inside_private_root_fails(self):
        link = os.path.join(self.fx.private, *WIFI[1].split("/"))
        os.unlink(link)
        os.symlink(os.path.basename(WIFI[0]), link)
        self.fx.put(WIFI[0])
        self.assertFails(self.path_b(), "%s: must be a regular non-symlink file" % WIFI[1])

    def test_dangling_symlink_fails(self):
        link = os.path.join(self.fx.private, *WIFI[0].split("/"))
        os.unlink(link)
        os.symlink(os.path.join(self.outside, "absent"), link)
        self.assertFails(self.path_b(), "must be a regular non-symlink file")

    def test_intermediate_directory_symlink_fails(self):
        bluetooth = os.path.join(self.fx.private, "vendor", "etc", "bluetooth")
        shutil.move(bluetooth, os.path.join(self.outside, "bluetooth"))
        os.symlink(os.path.join(self.outside, "bluetooth"), bluetooth)
        self.assertPasses(self.path_b(), 2)
        self.assertFails(self.path_a(), "directory vendor/etc/bluetooth: must be a real directory")

    def test_top_vendor_directory_symlink_fails(self):
        vendor = os.path.join(self.fx.private, "vendor")
        shutil.move(vendor, os.path.join(self.outside, "vendor"))
        os.symlink(os.path.join(self.outside, "vendor"), vendor)
        self.assertFails(self.path_b(), "directory vendor: must be a real directory")

    def test_proprietary_directory_symlink_fails(self):
        shutil.move(self.fx.private, os.path.join(self.outside, "proprietary"))
        os.symlink(os.path.join(self.outside, "proprietary"), self.fx.private)
        self.assertFails(self.path_b(), "proprietary: must be a real directory")

    def test_unit_directory_symlink_fails(self):
        shutil.move(self.fx.unit, os.path.join(self.outside, UNIT))
        os.symlink(os.path.join(self.outside, UNIT), self.fx.unit)
        self.assertFails(self.path_b(), "units/%s: must be a real directory" % UNIT)

    def test_manifest_symlink_fails(self):
        manifest = os.path.join(self.fx.unit, "private-inputs.json")
        shutil.move(manifest, os.path.join(self.outside, "private-inputs.json"))
        os.symlink(os.path.join(self.outside, "private-inputs.json"), manifest)
        self.assertFails(self.path_b(), "private-inputs.json: must be a regular non-symlink file")


class SpecialFileTest(VerifierTestCase):
    def test_directory_in_place_of_file_fails(self):
        self.fx.put(WIFI[0])
        os.makedirs(os.path.join(self.fx.private, *WIFI[1].split("/")))
        self.assertFails(self.path_b(), "%s: must be a regular non-symlink file" % WIFI[1])

    def test_file_in_place_of_directory_fails(self):
        self.put_all()
        bluetooth = os.path.join(self.fx.private, "vendor", "etc", "bluetooth")
        shutil.rmtree(bluetooth)
        with open(bluetooth, "wb") as out:
            out.write(b"not a directory\n")
        self.assertFails(self.path_a(), "directory vendor/etc/bluetooth: must be a real directory")

    @unittest.skipUnless(hasattr(os, "mkfifo"), "needs FIFOs")
    def test_fifo_fails_without_blocking(self):
        self.fx.put(WIFI[0])
        path = os.path.join(self.fx.private, *WIFI[1].split("/"))
        os.mkfifo(path)
        self.assertFails(self.path_b(), "%s: must be a regular non-symlink file" % WIFI[1])


if __name__ == "__main__":
    unittest.main()
