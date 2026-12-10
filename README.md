# android_vendor_fyt_ums512_1h10 — lineage-22.2

Minimal private-input repository for the FYT 6315 LineageOS 22.2/Linux 5.15 device tree.

Unlike `lineage-17.1`, this branch contains no stock Android vendor image, FYT HALs, apps, kernel, DTB or 4.14
modules. The Android 15 stack is built from source. Each `units/<unit>/` folder records only the small stock
configuration inputs that cannot yet be replaced safely.

## Layout

```
verify-files.py                     tracked: the verifier the device build runs
verifier-contract.json              tracked: machine-readable description of the verifier interface
units/<unit>/private-inputs.json    tracked: unit, stock build and pinned sha256 of each input
units/<unit>/proprietary/.gitkeep   tracked: keeps the folder
units/<unit>/proprietary/vendor/... ignored by Git: the private bytes, at their /vendor path
```

Private bytes are never committed. `.gitignore` ignores everything under `units/*/proprietary/` except `.gitkeep`,
and nothing else.

## Current inputs

| File (under `proprietary/`) | `requiredWhen` | Needed for |
|---|---|---|
| `vendor/etc/wifi_board_config.ini`, `vendor/etc/wifi_board_config_aa.ini` | `always` | SC2355 Wi-Fi |
| `vendor/etc/bluetooth/bt_configure_{pskey,rf}{,_aa}.ini` (four files) | `bluetooth-path-a` | Marlin3 Bluetooth (path A) |

Bluetooth path B (external RTL8761 UART) does not use the Marlin3 INIs, so they are not required for it.

The WCN, GNSS and AGDSP firmware payloads stay in the unit's existing eMMC partitions and are read in place; they
are not copied into this repository or an Android image.

## Verifying a unit

```
./verify-files.py --unit <unit> [--bluetooth-path-a] --stock-build <value>
```

- `--unit` names the folder under `units/`.
- `--bluetooth-path-a` also requires the `bluetooth-path-a` inputs. Without it the check is for path B and only
  `always` inputs are required.
- `--stock-build` must equal the manifest's `stockBuild` (the device tree's `FYT_UNIT_STOCK_BUILD`). It is
  required, so a unit cannot be verified against the wrong stock firmware by omission.

Exit status is 0 only when every required input is pinned, present and byte-identical; 1 for any manifest,
provenance or file failure; 2 for a usage error. Options cannot be abbreviated or repeated.

The check fails closed. It rejects:

- a required input whose `sha256` is `UNSET`, or no required inputs at all;
- a `stockBuild` that is missing, not a build string, or different from `--stock-build`;
- a manifest that is not exactly `{schemaVersion: 1, unit, stockBuild, files}`, has duplicate JSON keys or
  `NaN`-style constants, or names a different unit;
- a record that is not exactly `{requiredWhen, sha256}`, a `requiredWhen` other than `always` or
  `bluetooth-path-a`, or a `sha256` that is neither `UNSET` nor 64 lowercase hex digits. These are checked for
  every record, including ones the selected path does not need;
- unsafe paths (absolute, `..`, `.`, empty or hidden segments, backslashes, characters outside
  `[A-Za-z0-9._-]`), paths that differ only in case, and a path that is also a parent directory of another;
- a symlink anywhere from `units/<unit>/` down to the file (unit folder, manifest, `proprietary/`, each directory
  and the file itself), or anything that is not a regular file;
- missing files and wrong bytes.

Files under `proprietary/` that the manifest does not list are ignored.

## Verifier contract

`verifier-contract.json` describes `verify-files.py` for the device tree without any private data: the exact
argument form, the manifest and private-root paths, the manifest `schemaVersion`, the `UNSET` marker and, for each
`requiredWhen` value, whether it is required on Bluetooth path A and path B. The device tree reads it twice:

- at every build configuration (`tools/check-stock-files.py`), to check that every stock file the device installs
  is listed in the unit's `private-inputs.json` and required, so the verifier hashes it, on the selected path;
- in `tools/release-manifest.py generate`, read with `git cat-file` from the pinned vendor commit (replace refs
  ignored), together with that commit's `verify-files.py` and `private-inputs.json`. A release refuses a vendor
  commit whose required inputs are still `UNSET`;
- in `tools/release-manifest.py check-tree`, from the checked-out vendor commit of a candidate or release
  tree, which also takes `privateRoot` as the only place ignored files may be.

`tests/test_vendor_metadata.py` keeps the contract equal to the verifier's own constants. A change to the verifier
interface changes the contract in the same commit.

## Candidate and release builds

A candidate or release build of the device tree configures only when this checkout is exactly the commit
the tree's release manifest pins (device `tools/release-manifest.py check-tree`): index equal to `HEAD`, working
tree equal to the index, no unmerged, skip-worktree or assume-unchanged entry, and no untracked or ignored file
except the private bytes under `units/<unit>/proprietary/` (the contract's `privateRoot` for the built unit),
which `verify-files.py` hashes. `.gitignore` therefore hides only that root, so `git status` lists anything
else that would stop the build. The tests write no bytecode into the checkout; `verify-files.py` imports
nothing from it.

## Tests

```
python3 -B -m unittest discover -s tests
```

`-B` (or `PYTHONDONTWRITEBYTECODE=1`) keeps `unittest` from writing `tests/__pycache__/` into the checkout.

The tests build synthetic fixtures in temporary directories. They need no proprietary bytes. They accept the
tracked manifest with `UNSET` or with real pinned hashes; in both cases the real manifest, verified without its
bytes, fails for every required input (`UNSET` or missing).
