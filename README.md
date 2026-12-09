# android_vendor_fyt_ums512_1h10 — lineage-22.2

Minimal private-input repository for the FYT 6315 LineageOS 22.2/Linux 5.15 device tree.

Unlike `lineage-17.1`, this branch contains no stock Android vendor image, FYT HALs, apps, kernel, DTB or 4.14
modules. The Android 15 stack is built from source. Each `units/<unit>/` folder records only the small stock
configuration inputs that cannot yet be replaced safely.

Private bytes are never committed. Put them under `units/<unit>/proprietary/` and run `verify-files.py --unit
<unit>`. A build remains fail-closed while a hash is `UNSET`, a file is missing, or bytes differ.

Current inputs:

- `wifi_board_config.ini` and `_aa.ini`: required for SC2355 Wi-Fi.
- Four `bt_configure_*.ini` files: required only if the Marlin3 Bluetooth path A is selected.

The WCN, GNSS and AGDSP firmware payloads stay in the unit's existing eMMC partitions and are read in place; they
are not copied into this repository or an Android image.
