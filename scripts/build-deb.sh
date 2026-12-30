#!/bin/sh
# Build a Debian binary package from the checkout; no root or pip required.
set -eu
repo=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
version=$(python3 "$repo/spoolman_orca_sync.py" --version)
version=${version#spoolsync }
case "$version" in
    ""|*[!0-9A-Za-z.+~-]*) echo "Invalid package version: $version" >&2; exit 1 ;;
esac
dpkg --validate-version "$version"
out="${1:-$repo/dist}"
mkdir -p "$out"
out=$(CDPATH= cd -- "$out" && pwd)
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT HUP INT TERM
pkg="$stage/package"
install -d -m 0755 "$pkg/DEBIAN" "$pkg/usr/bin" "$pkg/usr/share/doc/spoolsync"
install -m 0755 "$repo/spoolman_orca_sync.py" "$pkg/usr/bin/spoolsync"
# Use the interpreter supplied by the declared Debian python3 dependency.
sed -i '1c\#!/usr/bin/python3' "$pkg/usr/bin/spoolsync"
install -m 0644 "$repo/README.md" "$repo/config.example.toml" "$pkg/usr/share/doc/spoolsync/"
cat > "$pkg/DEBIAN/control" <<EOF
Package: spoolsync
Version: $version
Section: utils
Priority: optional
Architecture: all
Maintainer: SpoolSync contributors
Depends: python3 (>= 3.11)
Homepage: https://github.com/painlessjeff2016/SpoolSync
Description: Synchronize Spoolman inventory with OrcaSlicer
 Imports filament colours, spool IDs, pricing and optional temperature data
 into OrcaSlicer user presets. Dry-run by default.
EOF
# Include checksums for installed files.
(cd "$pkg" && find usr -type f -print0 | sort -z | xargs -0 md5sum) > "$pkg/DEBIAN/md5sums"
chmod 0644 "$pkg/DEBIAN/control" "$pkg/DEBIAN/md5sums"
chmod 0755 "$pkg" "$pkg/DEBIAN"
dpkg-deb --root-owner-group --build "$pkg" "$out/spoolsync_${version}_all.deb"
