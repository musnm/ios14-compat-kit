#!/bin/sh
# Vendor SPM packages that declare .iOS(.v15) or later into a local tree.
#
# SwiftPM refuses to resolve such a package for a 14.0 deployment target, and
# patching the `Package.swift` in place is not an option when the checkout is
# shared. This script clones the pinned tag into deps/spm/<Name> and records the
# provenance, so the copy is auditable and reproducible.
#
#   ./tools/ios14_vendor_spm.sh                    # clone the pinned tags
#   ./tools/ios14_vendor_spm.sh --from <cache-dir> # offline: copy checkouts
#   COMPAT_ROOT=/path/to/project ./tools/ios14_vendor_spm.sh
#
# Edit PACKAGES below: "<Name>|<repo-url>|<tag>".

set -eu

ROOT="${COMPAT_ROOT:-.}"
FROM=""
VENDOR_DIR="$ROOT/deps/spm"

while [ $# -gt 0 ]; do
    case "$1" in
        --from) FROM="$2"; shift 2 ;;
        --from=*) FROM="${1#--from=}"; shift ;;
        -h|--help) sed -n '2,15p' "$0"; exit 0 ;;
        *) echo "unknown argument: $1" >&2; exit 2 ;;
    esac
done

# ---------------------------------------------------------------------------
# Name | repo | tag
# ---------------------------------------------------------------------------
PACKAGES="
SwiftAnthropic|https://github.com/Anthropic/swift-anthropic|1.0.0
RealTimeCutVADLibrary|https://github.com/rtcut/RealTimeCutVADLibrary|2.1.0
"

mkdir -p "$VENDOR_DIR"

echo "$PACKAGES" | while IFS='|' read -r name repo tag; do
    [ -z "${name:-}" ] && continue

    dest="$VENDOR_DIR/$name"
    if [ -d "$dest/.git" ]; then
        echo "== $name already vendored at $dest"
        continue
    fi

    echo "== $name ($tag)"
    if [ -n "$FROM" ]; then
        src="$FROM/$name"
        if [ ! -d "$src" ]; then
            echo "   missing in cache: $src — skipping" >&2
            continue
        fi
        rm -rf "$dest"
        cp -R "$src" "$dest"
        echo "   copied from $src"
    else
        git clone --depth 1 --branch "$tag" "$repo" "$dest"
    fi

    # Provenance: what was vendored, from where, at which tag and commit.
    {
        echo "VENDORED_FROM"
        echo "repo=$repo"
        echo "tag=$tag"
        if [ -d "$dest/.git" ]; then
            echo "commit=$(git -C "$dest" rev-parse HEAD 2>/dev/null || echo unknown)"
        fi
        echo "vendored_at=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
        echo "reason=SwiftPM refuses .iOS(.v15) packages at a 14.0 deployment target"
    } > "$dest/VENDORED_FROM.txt"

    echo "   -> $dest (record in VENDORED_FROM.txt)"
done

echo
echo "Vendored packages live in $VENDOR_DIR."
echo "Point the app target at them (local path / XCLocalSwiftPackageReference), or"
echo "apply a patches/spm/<Name>/Package.swift overlay if you keep the manifest"
echo "unchanged for the 15+ path."
