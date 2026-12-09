#!/usr/bin/env bash
#
# Fetch or extract one unit's stock images. Every candidate is verified in a private staging directory before
# any selected-unit file is replaced, so a failed download or wrong firmware package leaves known-good inputs intact.
#
# usage: prebuilt/fetch-images.sh --unit <name> [--with-socko] [--from <official firmware zip>]
#   --unit   required unit folder under units/
#   --from   extract from an official firmware package instead of downloading release assets
#
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UNIT=
SOCKO=0
FROM=
while [ $# -gt 0 ]; do
    case "$1" in
        --unit) [ $# -ge 2 ] || { echo "--unit needs a value" >&2; exit 2; }; UNIT="$2"; shift ;;
        --with-socko) SOCKO=1 ;;
        --from) [ $# -ge 2 ] || { echo "--from needs a value" >&2; exit 2; }; FROM="$2"; shift ;;
        *) echo "unknown argument: $1" >&2; exit 2 ;;
    esac
    shift
done
[ -n "$UNIT" ] || { echo "--unit is required" >&2; exit 2; }
case "$UNIT" in *[!a-z0-9-]*|'') echo "invalid unit name: $UNIT" >&2; exit 2;; esac

U="$HERE/units/$UNIT/prebuilt"
[ -f "$U/SHA256SUMS" ] || { echo "no unit $UNIT (missing $U/SHA256SUMS); units: $(ls "$HERE/units" | tr '\n' ' ')" >&2; exit 1; }

sha256() {
    if command -v sha256sum >/dev/null; then sha256sum "$1" | cut -d' ' -f1
    else shasum -a 256 "$1" | cut -d' ' -f1; fi
}
want() { awk -v f="$1" '$2 == f { print $1 }' "$U/SHA256SUMS"; }
verify_file() {
    local root=$1 file=$2 expected got
    expected=$(want "$file")
    [ -n "$expected" ] || { echo "no expected hash for $file" >&2; return 1; }
    [ -f "$root/$file" ] || { echo "missing staged file: $file" >&2; return 1; }
    got=$(sha256 "$root/$file")
    [ "$got" = "$expected" ] || { echo "SHA-256 mismatch for $file: got $got, want $expected" >&2; return 1; }
}
install_staged() {
    local root=$1 file=$2
    mkdir -p "$U/$(dirname "$file")"
    mv "$root/$file" "$U/$file"
    echo "installed verified: $file"
}

STAGE=$(mktemp -d "$HERE/.fetch-images.XXXXXX")
trap 'rm -rf "$STAGE"' EXIT

if [ -n "$FROM" ]; then
    [ -f "$FROM" ] || { echo "firmware package not found: $FROM" >&2; exit 1; }
    DEV="$HERE/../../../device/fyt/ums512_1h10"
    python3 "$DEV/tools/unit/new-unit.py" --images-only --out "$STAGE" "$FROM"
    files=()
    while read -r _ file; do
        [ -n "$file" ] || continue
        verify_file "$STAGE" "$file"
        files+=("$file")
    done < <(grep -v '^#' "$U/SHA256SUMS")
    for file in "${files[@]}"; do install_staged "$STAGE" "$file"; done
else
    TAG=$(grep -v '^#' "$U/release.txt" | head -1)
    [ -n "$TAG" ] || { echo "empty release tag in $U/release.txt" >&2; exit 1; }
    BASE="https://github.com/open-fyt7862/android_vendor_fyt_ums512_1h10/releases/download/$TAG"
    fetch() {
        local file=$1
        if [ -f "$U/$file" ] && verify_file "$U" "$file"; then
            echo "ok (already here): $file"
            return
        fi
        echo "downloading $file ($UNIT, release $TAG)"
        mkdir -p "$STAGE/$(dirname "$file")"
        curl -fL --retry 3 -o "$STAGE/$file" "$BASE/$file"
        verify_file "$STAGE" "$file"
        install_staged "$STAGE" "$file"
    }
    fetch vendor.img
    [ "$SOCKO" = 1 ] && fetch socko.img
fi

# Verify all present images. vendor.img is mandatory for any build.
bad=0
while read -r _ file; do
    [ -n "$file" ] || continue
    if [ ! -f "$U/$file" ]; then
        [ "$file" = vendor.img ] && { echo "missing: $file" >&2; bad=1; }
        continue
    fi
    if verify_file "$U" "$file"; then echo "ok: $file"; else bad=1; fi
done < <(grep -v '^#' "$U/SHA256SUMS")
exit "$bad"
