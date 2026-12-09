#!/usr/bin/env python3
"""Verify one unit's untracked private inputs without following symlinks."""
import argparse
import hashlib
import json
import os
import re
import stat
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))


def digest(path):
    value = hashlib.sha256()
    with open(path, "rb") as source:
        for chunk in iter(lambda: source.read(1 << 20), b""):
            value.update(chunk)
    return value.hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--unit", required=True)
    parser.add_argument("--bluetooth-path-a", action="store_true")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{1,61}[a-z0-9])?", args.unit):
        sys.exit("invalid unit name")
    unit = os.path.join(ROOT, "units", args.unit)
    manifest_path = os.path.join(unit, "private-inputs.json")
    with open(manifest_path, encoding="utf-8") as source:
        manifest = json.load(source)
    if manifest.get("unit") != args.unit:
        sys.exit("manifest unit does not match --unit")
    private_root = os.path.realpath(os.path.join(unit, "proprietary"))
    failures = []
    checked = 0
    for relative, record in manifest.get("files", {}).items():
        required = record.get("requiredWhen") == "always" or args.bluetooth_path_a
        expected = record.get("sha256", "")
        if not required:
            continue
        if not re.fullmatch(r"[0-9a-f]{64}", expected):
            failures.append("%s: sha256 is not pinned" % relative)
            continue
        path = os.path.join(private_root, relative)
        resolved = os.path.realpath(path)
        if not (resolved == private_root or resolved.startswith(private_root + os.sep)):
            failures.append("%s: path escapes proprietary root" % relative)
            continue
        try:
            mode = os.lstat(path).st_mode
        except FileNotFoundError:
            failures.append("%s: missing" % relative)
            continue
        if not stat.S_ISREG(mode) or os.path.islink(path):
            failures.append("%s: must be a regular non-symlink file" % relative)
            continue
        actual = digest(path)
        if actual != expected:
            failures.append("%s: sha256 %s, want %s" % (relative, actual, expected))
            continue
        checked += 1
        print("ok:", relative)
    for failure in failures:
        print("FAIL:", failure, file=sys.stderr)
    if failures or checked == 0:
        return 1
    print("private inputs verified:", checked)
    return 0


if __name__ == "__main__":
    sys.exit(main())
