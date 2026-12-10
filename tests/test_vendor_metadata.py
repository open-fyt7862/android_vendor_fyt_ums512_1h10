#!/usr/bin/env python3
"""Host checks for the minimal LineageOS 22.2 vendor branch: the tracked unit metadata, the
machine-readable verifier contract, and how the real manifest behaves under verify-files.py.

The tracked manifest may hold UNSET or real pinned hashes. The checks below hold for both: a pinned
hash is accepted as metadata, and verification still fails closed for every UNSET record and for every
pinned record whose bytes are absent. No proprietary byte is read; the real manifest is verified in a
temporary copy of the layout with an empty proprietary/ folder.
"""
import sys

# The vendor checkout must stay clean for candidate/release builds (the device tree's
# release-manifest.py check-tree): no __pycache__ from loading verify-files.py.
sys.dont_write_bytecode = True

import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
UNIT = "joying-jy-tq160n4g-1"
STOCK_BUILD = "35420"
# Must match FYT_STOCK_FILES_ALWAYS / FYT_STOCK_FILES_BLUETOOTH_PATH_A in the device tree's
# fyt-stock-files.mk (paths there are relative to vendor/).
WIFI = {"vendor/etc/wifi_board_config.ini", "vendor/etc/wifi_board_config_aa.ini"}
BT = {"vendor/etc/bluetooth/bt_configure_pskey.ini", "vendor/etc/bluetooth/bt_configure_pskey_aa.ini",
      "vendor/etc/bluetooth/bt_configure_rf.ini", "vendor/etc/bluetooth/bt_configure_rf_aa.ini"}
SHA256_RE = re.compile(r"[0-9a-f]{64}")


def load_json(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as source:
        return json.load(source)


def load_manifest():
    return load_json("units", UNIT, "private-inputs.json")


def load_verifier():
    spec = importlib.util.spec_from_file_location("fyt_verify_files", os.path.join(ROOT, "verify-files.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Layout:
    """verify-files.py and a manifest in a temporary vendor layout with an empty proprietary/."""

    def __init__(self, tmp, manifest):
        self.root = os.path.join(tmp, "vendor")
        self.unit = os.path.join(self.root, "units", UNIT)
        self.private = os.path.join(self.unit, "proprietary")
        os.makedirs(self.private)
        shutil.copy2(os.path.join(ROOT, "verify-files.py"), os.path.join(self.root, "verify-files.py"))
        with open(os.path.join(self.unit, "private-inputs.json"), "w", encoding="utf-8") as out:
            json.dump(manifest, out, indent=2)

    def put(self, relative, data):
        path = os.path.join(self.private, *relative.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as out:
            out.write(data)

    def run(self, *args):
        return subprocess.run([sys.executable, os.path.join(self.root, "verify-files.py")] + list(args),
                              cwd=self.root, capture_output=True, text=True, timeout=60)


def failed_files(result):
    return {line.split(": ")[1] for line in result.stderr.splitlines() if line.startswith("FAIL: ")}


class VendorMetadataTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)

    def layout(self, manifest=None):
        return Layout(self._tmp.name, load_manifest() if manifest is None else manifest)

    def test_manifest_is_unit_scoped_and_every_hash_is_unset_or_pinned(self):
        manifest = load_manifest()
        self.assertEqual(set(manifest), {"schemaVersion", "unit", "stockBuild", "files"})
        self.assertEqual(manifest["schemaVersion"], 1)
        self.assertEqual(manifest["unit"], UNIT)
        self.assertEqual(manifest["stockBuild"], STOCK_BUILD)
        for relative, record in manifest["files"].items():
            with self.subTest(file=relative):
                self.assertEqual(set(record), {"requiredWhen", "sha256"})
                self.assertTrue(record["sha256"] == "UNSET" or SHA256_RE.fullmatch(record["sha256"]),
                                record["sha256"])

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
        for tracked in ("units/%s/proprietary/.gitkeep" % UNIT, "verifier-contract.json"):
            keep = subprocess.run(["git", "check-ignore", "-q", "--no-index", tracked], cwd=ROOT)
            self.assertEqual(keep.returncode, 1, tracked)

    def expected_failures(self, manifest, path_a):
        """{file: message} the real manifest must produce with no private bytes present."""
        out = {}
        for relative, record in manifest["files"].items():
            if record["requiredWhen"] == "bluetooth-path-a" and not path_a:
                continue
            out[relative] = "sha256 is not pinned (UNSET)" if record["sha256"] == "UNSET" else "missing"
        return out

    def check_real_manifest(self, path_a):
        manifest = load_manifest()
        layout = self.layout(manifest)
        args = ["--unit", UNIT] + (["--bluetooth-path-a"] if path_a else []) + ["--stock-build", STOCK_BUILD]
        result = layout.run(*args)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertNotIn("private inputs verified", result.stdout)
        expected = self.expected_failures(manifest, path_a)
        self.assertEqual(failed_files(result), set(expected))
        lines = [line for line in result.stderr.splitlines() if line.startswith("FAIL: ")]
        for relative, message in expected.items():
            # Absent bytes are reported as "<file>: missing" or "<file>: directory <dir>: missing".
            mine = [line for line in lines if line.startswith("FAIL: %s: " % relative)]
            self.assertEqual(len(mine), 1, mine)
            self.assertTrue(mine[0].endswith(": " + message), mine[0])

    def test_path_b_real_manifest_fails_closed_without_bytes(self):
        self.check_real_manifest(path_a=False)

    def test_path_a_real_manifest_fails_closed_without_bytes(self):
        self.check_real_manifest(path_a=True)

    def test_real_shape_with_pinned_hashes_is_accepted(self):
        # The real unit, stock build and file set with pinned hashes passes once the bytes match.
        manifest = load_manifest()
        for relative, record in manifest["files"].items():
            data = ("pinned test bytes for %s\n" % relative).encode("ascii")
            record["sha256"] = hashlib.sha256(data).hexdigest()
        layout = self.layout(manifest)
        for relative in manifest["files"]:
            layout.put(relative, ("pinned test bytes for %s\n" % relative).encode("ascii"))
        result = layout.run("--unit", UNIT, "--bluetooth-path-a", "--stock-build", STOCK_BUILD)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("private inputs verified: %d" % len(WIFI | BT), result.stdout)
        result = layout.run("--unit", UNIT, "--stock-build", STOCK_BUILD)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("private inputs verified: %d" % len(WIFI), result.stdout)

    def test_one_unset_record_fails_even_when_all_bytes_are_present(self):
        manifest = load_manifest()
        for relative, record in manifest["files"].items():
            record["sha256"] = hashlib.sha256(relative.encode("ascii")).hexdigest()
        unset = sorted(WIFI)[0]
        manifest["files"][unset]["sha256"] = "UNSET"
        layout = self.layout(manifest)
        for relative in manifest["files"]:
            layout.put(relative, relative.encode("ascii"))
        for args in (("--unit", UNIT, "--stock-build", STOCK_BUILD),
                     ("--unit", UNIT, "--bluetooth-path-a", "--stock-build", STOCK_BUILD)):
            result = layout.run(*args)
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertEqual(failed_files(result), {unset})
            self.assertIn("%s: sha256 is not pinned (UNSET)" % unset, result.stderr)

    def test_real_manifest_rejects_other_stock_build(self):
        result = self.layout().run("--unit", UNIT, "--stock-build", "35421")
        self.assertEqual(result.returncode, 1)
        self.assertIn("does not match --stock-build", result.stderr)

    def test_real_manifest_requires_stock_build(self):
        self.assertEqual(self.layout().run("--unit", UNIT).returncode, 2)


class VerifierContractTest(unittest.TestCase):
    """verifier-contract.json is what the device tree's release-manifest.py and check-stock-files.py
    read (by git show of the pinned vendor commit). It must describe verify-files.py exactly."""

    def setUp(self):
        self.contract = load_json("verifier-contract.json")
        self.verifier = load_verifier()

    def test_contract_keys_and_paths(self):
        self.assertEqual(set(self.contract), {"schemaVersion", "verifier", "arguments", "manifest",
                                              "manifestSchemaVersion", "privateRoot", "unset", "requiredWhen"})
        self.assertEqual(self.contract["schemaVersion"], 1)
        self.assertEqual(self.contract["verifier"], "verify-files.py")
        self.assertEqual(self.contract["manifest"], "units/<unit>/private-inputs.json")
        self.assertEqual(self.contract["privateRoot"], "units/<unit>/proprietary")

    def test_contract_matches_the_verifier(self):
        v = self.verifier
        self.assertEqual(self.contract["manifestSchemaVersion"], v.SCHEMA_VERSION)
        self.assertEqual(self.contract["unset"], v.UNSET)
        self.assertEqual(self.contract["requiredWhen"],
                         {name: {"bluetoothPathA": path_a, "bluetoothPathB": path_b}
                          for name, (path_b, path_a) in v.REQUIRED_WHEN.items()})
        usage = "--unit <unit> [--bluetooth-path-a] --stock-build <value>"
        self.assertEqual(" ".join(self.contract["arguments"]), usage)
        with open(os.path.join(ROOT, "verify-files.py"), encoding="utf-8") as source:
            self.assertIn("Usage: verify-files.py " + usage, source.read())

    def test_contract_carries_no_private_data(self):
        with open(os.path.join(ROOT, "verifier-contract.json"), encoding="utf-8") as source:
            text = source.read()
        self.assertNotRegex(text, SHA256_RE)
        self.assertNotIn(STOCK_BUILD, text)

    def test_every_manifest_uses_contract_values(self):
        units = os.path.join(ROOT, "units")
        for unit in sorted(os.listdir(units)):
            manifest = load_json("units", unit, "private-inputs.json")
            with self.subTest(unit=unit):
                self.assertEqual(manifest["schemaVersion"], self.contract["manifestSchemaVersion"])
                for record in manifest["files"].values():
                    self.assertIn(record["requiredWhen"], self.contract["requiredWhen"])


class CleanCheckoutContractTest(unittest.TestCase):
    """A candidate or release build (device tools/release-manifest.py check-tree) accepts the vendor
    checkout only at the pinned commit with nothing modified, staged, untracked or ignored except under
    the contract's privateRoot for the unit. .gitignore must therefore hide exactly that root, so that
    `git status` shows anything else that would stop the build."""

    def test_gitignore_hides_only_the_private_root(self):
        with open(os.path.join(ROOT, ".gitignore"), encoding="utf-8") as source:
            rules = [line for line in source.read().splitlines() if line and not line.startswith("#")]
        root = load_json("verifier-contract.json")["privateRoot"].replace("<unit>", "*")
        self.assertEqual(rules, [root + "/**", "!" + root + "/.gitkeep"])

    def test_only_private_bytes_are_ignored(self):
        env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        with tempfile.TemporaryDirectory(prefix="vendor-clean-") as tmp:
            subprocess.run(["git", "init", "-q", tmp], check=True, capture_output=True, env=env)
            shutil.copyfile(os.path.join(ROOT, ".gitignore"), os.path.join(tmp, ".gitignore"))
            for rel in ("units/%s/proprietary/vendor/etc/x.ini" % UNIT, "__pycache__/verify-files.cpython-312.pyc",
                        "units/%s/notes.txt" % UNIT):
                path = os.path.join(tmp, rel)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w", encoding="utf-8") as out:
                    out.write("x\n")
            status = subprocess.run(["git", "-C", tmp, "status", "--porcelain", "--untracked-files=all"],
                                    check=True, capture_output=True, text=True, env=env).stdout.splitlines()
        self.assertEqual(sorted(status), ["?? .gitignore", "?? __pycache__/verify-files.cpython-312.pyc",
                                          "?? units/%s/notes.txt" % UNIT])

    def test_tests_write_no_bytecode_into_the_checkout(self):
        self.assertTrue(sys.dont_write_bytecode)
        for name in os.listdir(os.path.join(ROOT, "tests")):
            if name.endswith(".py"):
                with open(os.path.join(ROOT, "tests", name), encoding="utf-8") as source:
                    self.assertIn("sys.dont_write_bytecode = True", source.read(), name)


if __name__ == "__main__":
    unittest.main()
