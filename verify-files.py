#!/usr/bin/env python3
"""Verify one unit's untracked private inputs without following symlinks.

Usage: verify-files.py --unit <unit> [--bluetooth-path-a] --stock-build <value>

verifier-contract.json describes this interface, SCHEMA_VERSION, UNSET and REQUIRED_WHEN for the device
tree; tests/test_vendor_metadata.py keeps the two equal.

Exit status: 0 when every input required for the selected Bluetooth path is present, pinned and
byte-identical; 1 for any manifest, provenance or file failure; 2 for a usage error.
"""
import argparse
import errno
import hashlib
import json
import os
import re
import stat
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))

SCHEMA_VERSION = 1
TOP_LEVEL_KEYS = {"schemaVersion", "unit", "stockBuild", "files"}
RECORD_KEYS = {"requiredWhen", "sha256"}
# requiredWhen value -> required on path B (no flag), required on path A (--bluetooth-path-a).
REQUIRED_WHEN = {
    "always": (True, True),
    "bluetooth-path-a": (False, True),
}
UNSET = "UNSET"
UNIT_RE = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
STOCK_BUILD_RE = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._-]{0,62}[A-Za-z0-9])?")
SHA256_RE = re.compile(r"[0-9a-f]{64}")
SEGMENT_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]{0,127}")
MAX_PATH = 255
MAX_MANIFEST_BYTES = 64 * 1024

DIR_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_CLOEXEC", 0)
FILE_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0)


class Failure(Exception):
    pass


class Once(argparse.Action):
    """Store an option value and reject a second occurrence."""

    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest, None) is not None:
            parser.error("%s given more than once" % option_string)
        setattr(namespace, self.dest, values)


class OnceFlag(argparse.Action):
    def __init__(self, option_strings, dest, **kwargs):
        super().__init__(option_strings, dest, nargs=0, default=False, **kwargs)

    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest):
            parser.error("%s given more than once" % option_string)
        setattr(namespace, self.dest, True)


def parse_args(argv):
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        usage="%(prog)s --unit <unit> [--bluetooth-path-a] --stock-build <value>")
    parser.add_argument("--unit", required=True, action=Once)
    parser.add_argument("--bluetooth-path-a", action=OnceFlag)
    parser.add_argument("--stock-build", required=True, action=Once)
    args = parser.parse_args(argv)
    if not UNIT_RE.fullmatch(args.unit):
        parser.error("invalid unit name: %r" % args.unit)
    if not STOCK_BUILD_RE.fullmatch(args.stock_build):
        parser.error("invalid --stock-build value: %r" % args.stock_build)
    return args


def open_dir(name, dir_fd, what):
    """Open a directory entry below dir_fd, refusing symlinks and non-directories."""
    try:
        fd = os.open(name, DIR_FLAGS, dir_fd=dir_fd)
    except FileNotFoundError:
        raise Failure("%s: missing" % what)
    except OSError as error:
        if error.errno in (errno.ELOOP, errno.ENOTDIR, errno.EMLINK):
            raise Failure("%s: must be a real directory, not a symlink or file" % what)
        raise Failure("%s: %s" % (what, error.strerror))
    if not stat.S_ISDIR(os.fstat(fd).st_mode):
        os.close(fd)
        raise Failure("%s: must be a real directory" % what)
    return fd


def open_file(name, dir_fd, what):
    """Open a regular file below dir_fd, refusing symlinks, FIFOs, devices and directories."""
    try:
        fd = os.open(name, FILE_FLAGS, dir_fd=dir_fd)
    except FileNotFoundError:
        raise Failure("%s: missing" % what)
    except OSError as error:
        if error.errno in (errno.ELOOP, errno.EMLINK, errno.EISDIR, errno.ENXIO):
            raise Failure("%s: must be a regular non-symlink file" % what)
        raise Failure("%s: %s" % (what, error.strerror))
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise Failure("%s: must be a regular non-symlink file" % what)
    return fd


def reject_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise Failure("manifest: duplicate JSON key %r" % key)
        result[key] = value
    return result


def reject_constant(name):
    raise Failure("manifest: non-standard JSON constant %s" % name)


def load_manifest(unit_fd):
    fd = open_file("private-inputs.json", unit_fd, "private-inputs.json")
    with os.fdopen(fd, "rb") as source:
        data = source.read(MAX_MANIFEST_BYTES + 1)
    if len(data) > MAX_MANIFEST_BYTES:
        raise Failure("private-inputs.json: larger than %d bytes" % MAX_MANIFEST_BYTES)
    try:
        text = data.decode("utf-8")
        return json.loads(text, object_pairs_hook=reject_duplicate_keys, parse_constant=reject_constant)
    except UnicodeDecodeError:
        raise Failure("private-inputs.json: not UTF-8")
    except ValueError as error:
        raise Failure("private-inputs.json: invalid JSON: %s" % error)


def check_path(relative):
    """Return the path's segments, or raise for anything that is not a plain relative path."""
    if not isinstance(relative, str) or not relative or len(relative) > MAX_PATH:
        raise Failure("manifest: unsafe path %r" % (relative,))
    segments = relative.split("/")
    for segment in segments:
        if not SEGMENT_RE.fullmatch(segment):
            raise Failure("manifest: unsafe path %r" % relative)
    return segments


def validate_manifest(manifest, args):
    """Check the whole manifest against the schema; return {path: (segments, record)}."""
    if not isinstance(manifest, dict):
        raise Failure("manifest: top level must be an object")
    keys = set(manifest)
    if keys != TOP_LEVEL_KEYS:
        missing = sorted(TOP_LEVEL_KEYS - keys)
        extra = sorted(keys - TOP_LEVEL_KEYS)
        raise Failure("manifest: keys must be exactly %s (missing %s, unexpected %s)"
                      % (sorted(TOP_LEVEL_KEYS), missing, extra))
    version = manifest["schemaVersion"]
    if type(version) is not int or version != SCHEMA_VERSION:
        raise Failure("manifest: schemaVersion must be the integer %d" % SCHEMA_VERSION)
    if manifest["unit"] != args.unit:
        raise Failure("manifest: unit %r does not match --unit %r" % (manifest["unit"], args.unit))
    stock = manifest["stockBuild"]
    if not isinstance(stock, str) or not STOCK_BUILD_RE.fullmatch(stock):
        raise Failure("manifest: stockBuild must be a non-empty build string")
    if stock != args.stock_build:
        raise Failure("manifest: stockBuild %r does not match --stock-build %r" % (stock, args.stock_build))
    files = manifest["files"]
    if not isinstance(files, dict) or not files:
        raise Failure("manifest: files must be a non-empty object")

    entries = {}
    folded = {}
    for relative in sorted(files):
        segments = check_path(relative)
        key = relative.casefold()
        if key in folded:
            raise Failure("manifest: %r and %r name the same file on a case-insensitive filesystem"
                          % (folded[key], relative))
        folded[key] = relative
        record = files[relative]
        if not isinstance(record, dict) or set(record) != RECORD_KEYS:
            raise Failure("manifest: %s: record keys must be exactly %s" % (relative, sorted(RECORD_KEYS)))
        when = record["requiredWhen"]
        if not isinstance(when, str) or when not in REQUIRED_WHEN:
            raise Failure("manifest: %s: unknown requiredWhen %r (allowed: %s)"
                          % (relative, when, ", ".join(sorted(REQUIRED_WHEN))))
        digest = record["sha256"]
        if not isinstance(digest, str) or not (digest == UNSET or SHA256_RE.fullmatch(digest)):
            raise Failure("manifest: %s: sha256 must be %s or 64 lowercase hex digits" % (relative, UNSET))
        entries[relative] = (segments, record)

    for relative in entries:
        for other in folded:
            if other.startswith(relative.casefold() + "/"):
                raise Failure("manifest: %r is both a file and a parent directory of %r"
                              % (relative, folded[other]))
    return entries


def required(record, path_a):
    path_b_needs, path_a_needs = REQUIRED_WHEN[record["requiredWhen"]]
    return path_a_needs if path_a else path_b_needs


def file_digest(private_fd, segments, relative):
    opened = []
    try:
        parent = private_fd
        for depth, segment in enumerate(segments[:-1]):
            parent = open_dir(segment, parent, "%s: directory %s" % (relative, "/".join(segments[:depth + 1])))
            opened.append(parent)
        fd = open_file(segments[-1], parent, relative)
    finally:
        for directory in opened:
            os.close(directory)
    value = hashlib.sha256()
    with os.fdopen(fd, "rb") as source:
        for chunk in iter(lambda: source.read(1 << 20), b""):
            value.update(chunk)
    return value.hexdigest()


def verify(args):
    failures = []
    checked = 0
    fds = []
    try:
        root_fd = os.open(ROOT, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        fds.append(root_fd)
        units_fd = open_dir("units", root_fd, "units")
        fds.append(units_fd)
        unit_fd = open_dir(args.unit, units_fd, "units/%s" % args.unit)
        fds.append(unit_fd)
        entries = validate_manifest(load_manifest(unit_fd), args)
        private_fd = open_dir("proprietary", unit_fd, "units/%s/proprietary" % args.unit)
        fds.append(private_fd)
        for relative in sorted(entries):
            segments, record = entries[relative]
            if not required(record, args.bluetooth_path_a):
                continue
            expected = record["sha256"]
            if expected == UNSET:
                failures.append("%s: sha256 is not pinned (UNSET)" % relative)
                continue
            try:
                actual = file_digest(private_fd, segments, relative)
            except Failure as failure:
                failures.append(str(failure))
                continue
            if actual != expected:
                failures.append("%s: sha256 %s, want %s" % (relative, actual, expected))
                continue
            checked += 1
            print("ok:", relative)
    except Failure as failure:
        failures.append(str(failure))
    finally:
        for fd in reversed(fds):
            os.close(fd)
    if not failures and checked == 0:
        failures.append("no private inputs are required for this selection")
    for failure in failures:
        print("FAIL:", failure, file=sys.stderr)
    if failures:
        return 1
    print("private inputs verified: %d (%s, stock build %s)"
          % (checked, "Bluetooth path A" if args.bluetooth_path_a else "Bluetooth path B", args.stock_build))
    return 0


def main(argv=None):
    return verify(parse_args(sys.argv[1:] if argv is None else argv))


if __name__ == "__main__":
    sys.exit(main())
