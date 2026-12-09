# prebuilt/: stock images used as-is

All files come unmodified from Joying's official firmware package for this unit, FYT build 35420
(`Android 10.0 1024X600 1280X720 2023.8.31.zip`). There is no FYT kernel source, so the build reuses
the stock kernel, device tree blob and vendor partition.

| File | In git? | Used by | SHA-256 |
|---|---|---|---|
| `kernel` | yes | `TARGET_PREBUILT_KERNEL` (inside our `boot.img`) | `c2de54df3da3c48eab3c70b7cd0789514c45a05a0fdb723919e645e2480ab005` |
| `dtb/ums512_1h10.dtb` | yes | `BOARD_PREBUILT_DTBIMAGE_DIR` (inside `boot.img`) | `f0cab6f179e36bdb641c804310dacec21e751c70470b10053cdd7d734840db9e` |
| `dtbo.img` | yes | `BOARD_PREBUILT_DTBOIMAGE` (not flashed by our OTA) | `235f1fce9416f0805129497a8f456e6f2207de5e18b0f800a406c31654eae586` |
| `elable.img` | yes | logical `elable` partition in super | `3539185d101ef149acf7d60da04b080293924e9445270292476321c7892e3402` |
| `vendor.img` | **no** (336 MB) | `BOARD_PREBUILT_VENDORIMAGE` | `d8285bec8ed75b2b8de6f4a5a3cbc3a9a5265777c0ec53e5c55bf175cb63506e` |
| `socko.img` | **no** (57 MB) | nothing (reference only; the unit keeps its own) | `8f15a909b6505b4259d9b0ddda45c640f4507fd09880437f68f8a49392c55b2c` |

GitHub refuses files over 100 MB, so `vendor.img` (and `socko.img`) are attached to the
[`stock-35420` release](https://github.com/open-fyt7862/android_vendor_fyt_ums512_1h10/releases/tag/stock-35420).
Get them with:

```bash
vendor/fyt/ums512_1h10/prebuilt/fetch-images.sh            # vendor.img
vendor/fyt/ums512_1h10/prebuilt/fetch-images.sh --with-socko
```

The script checks each file against the SHA-256 above and refuses anything else.
