#!/usr/bin/env bash
#
# Download the stock images that are too large for git (vendor.img, and optionally socko.img) from this
# repo's GitHub release, and check them against the stock FYT build 35420 SHA-256.
#
# usage: prebuilt/fetch-images.sh [--with-socko]
#
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BASE=https://github.com/open-fyt7862/android_vendor_fyt_ums512_1h10/releases/download/stock-35420

SHA_VENDOR=d8285bec8ed75b2b8de6f4a5a3cbc3a9a5265777c0ec53e5c55bf175cb63506e
SHA_SOCKO=8f15a909b6505b4259d9b0ddda45c640f4507fd09880437f68f8a49392c55b2c

sha256() {
    if command -v sha256sum > /dev/null; then sha256sum "$1" | cut -d' ' -f1
    else shasum -a 256 "$1" | cut -d' ' -f1; fi
}

fetch() { # name sha
    local out="$HERE/$1"
    if [ -f "$out" ] && [ "$(sha256 "$out")" = "$2" ]; then
        echo "ok (already here): $1"
        return
    fi
    echo "downloading $1"
    curl -fL --retry 3 -o "$out.part" "$BASE/$1"
    local got
    got="$(sha256 "$out.part")"
    if [ "$got" != "$2" ]; then
        rm -f "$out.part"
        echo "SHA-256 mismatch for $1: got $got, want $2" >&2
        exit 1
    fi
    mv "$out.part" "$out"
    echo "ok: $1"
}

fetch vendor.img "$SHA_VENDOR"
if [ "${1:-}" = "--with-socko" ]; then
    fetch socko.img "$SHA_SOCKO"
fi
