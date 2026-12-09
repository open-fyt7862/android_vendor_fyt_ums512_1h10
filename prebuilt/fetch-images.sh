#!/usr/bin/env bash
#
# Get the stock images of one unit that are too large for git (vendor.img, optionally socko.img) and check
# every image of that unit against units/<unit>/prebuilt/SHA256SUMS.
#
# usage: prebuilt/fetch-images.sh [--unit <name>] [--with-socko] [--from <official firmware zip>]
#   --unit   unit folder under units/ (default joying-jy-tq160n4g-1)
#   --from   extract the images from your own official firmware package instead of downloading
#            (runs the device repo's tools/unit/new-unit.py --images-only; Linux, needs debugfs)
#
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UNIT=joying-jy-tq160n4g-1
SOCKO=0
FROM=
while [ $# -gt 0 ]; do
    case "$1" in
        --unit) UNIT="$2"; shift ;;
        --with-socko) SOCKO=1 ;;
        --from) FROM="$2"; shift ;;
        *) echo "unknown argument: $1" >&2; exit 2 ;;
    esac
    shift
done

U="$HERE/units/$UNIT/prebuilt"
[ -f "$U/SHA256SUMS" ] || { echo "no unit $UNIT (missing $U/SHA256SUMS); units: $(ls "$HERE/units" | tr '\n' ' ')" >&2; exit 1; }

sha256() {
    if command -v sha256sum > /dev/null; then sha256sum "$1" | cut -d' ' -f1
    else shasum -a 256 "$1" | cut -d' ' -f1; fi
}
want() { awk -v f="$1" '$2 == f { print $1 }' "$U/SHA256SUMS"; }

if [ -n "$FROM" ]; then
    DEV="$HERE/../../../device/fyt/ums512_1h10"
    python3 "$DEV/tools/unit/new-unit.py" --images-only --out "$U" "$FROM"
else
    TAG=$(grep -v '^#' "$U/release.txt" | head -1)
    BASE=https://github.com/open-fyt7862/android_vendor_fyt_ums512_1h10/releases/download/$TAG
    fetch() {
        local out="$U/$1"
        [ -f "$out" ] && [ "$(sha256 "$out")" = "$(want "$1")" ] && { echo "ok (already here): $1"; return; }
        echo "downloading $1 ($UNIT, release $TAG)"
        curl -fL --retry 3 -o "$out.part" "$BASE/$1"
        mv "$out.part" "$out"
    }
    fetch vendor.img
    [ "$SOCKO" = 1 ] && fetch socko.img
fi

# Check every image of the unit that is present; vendor.img is required for a build.
bad=0
while read -r sum file; do
    [ -f "$U/$file" ] || { [ "$file" = vendor.img ] && { echo "missing: $file" >&2; bad=1; }; continue; }
    got=$(sha256 "$U/$file")
    if [ "$got" = "$sum" ]; then echo "ok: $file"; else echo "SHA-256 mismatch for $file: got $got, want $sum" >&2; bad=1; fi
done < <(grep -v '^#' "$U/SHA256SUMS")
exit $bad
