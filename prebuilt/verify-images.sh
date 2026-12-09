#!/usr/bin/env bash
# Read-only verification of one unit's stock image inputs. vendor.img is mandatory; other release-sized images are
# optional locally, but every present file must match SHA256SUMS.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
[ "${1:-}" = "--unit" ] && [ $# -eq 2 ] || { echo "usage: prebuilt/verify-images.sh --unit <name>" >&2; exit 2; }
UNIT=$2
case "$UNIT" in *[!a-z0-9-]*|'') echo "invalid unit name: $UNIT" >&2; exit 2;; esac
U="$HERE/units/$UNIT/prebuilt"
[ -f "$U/SHA256SUMS" ] || { echo "missing $U/SHA256SUMS" >&2; exit 1; }
sha256() {
    if command -v sha256sum >/dev/null; then sha256sum "$1" | cut -d' ' -f1
    else shasum -a 256 "$1" | cut -d' ' -f1; fi
}
bad=0
count=0
while read -r expected file; do
    [ -n "$file" ] || continue
    if [ ! -f "$U/$file" ]; then
        if [ "$file" = vendor.img ]; then echo "missing required image: $file" >&2; bad=1; fi
        continue
    fi
    count=$((count + 1))
    got=$(sha256 "$U/$file")
    if [ "$got" = "$expected" ]; then echo "ok: $file"; else
        echo "SHA-256 mismatch for $file: got $got, want $expected" >&2
        bad=1
    fi
done < <(grep -v '^#' "$U/SHA256SUMS")
[ "$count" -gt 0 ] || { echo "no unit images were present" >&2; bad=1; }
exit "$bad"
