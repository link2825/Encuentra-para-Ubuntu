#!/bin/sh
set -eu
printf '%s\n' '========== INICIO DEL RESULTADO =========='
trap 'printf "%s\n" "========== FIN DEL RESULTADO =========="' EXIT

cd "$(dirname "$0")"
output=${1:-dist}
mkdir -p "$output"
stage=$(mktemp -d)
trap 'rm -r "$stage"; printf "%s\n" "========== FIN DEL RESULTADO =========="' EXIT
tar --exclude='__pycache__' --exclude='*.pyc' -C packaging -cf "$stage/source.tar" .
mkdir "$stage/package"
tar -xf "$stage/source.tar" -C "$stage/package"
find "$stage/package" -type d -exec chmod 755 {} +
find "$stage/package" -type f -exec chmod 644 {} +
chmod 755 "$stage/package"/DEBIAN/postinst "$stage/package"/DEBIAN/prerm \
    "$stage/package"/DEBIAN/postrm "$stage/package"/usr/bin/encuentra \
    "$stage/package"/usr/lib/encuentra/encuentra-update
version=$(sed -n 's/^Version: //p' packaging/DEBIAN/control)
dpkg --validate-version "$version"
/usr/bin/python3 scripts/release-notes control "$version" >> "$stage/package/DEBIAN/control"
/usr/bin/python3 scripts/release-notes markdown "$version" > "$output/RELEASE-NOTES.md"
printf '%s\n' "$version" > "$stage/package/usr/lib/encuentra/VERSION"
chmod 644 "$stage/package/usr/lib/encuentra/VERSION"
name="encuentra_$(printf '%s' "$version" | tr '~' '-')_all.deb"
SOURCE_DATE_EPOCH=${SOURCE_DATE_EPOCH:-$(git log -1 --format=%ct -- packaging build-deb.sh scripts/release-notes)}
export SOURCE_DATE_EPOCH
find "$stage/package" -exec touch -h -d "@$SOURCE_DATE_EPOCH" {} +
dpkg-deb --root-owner-group --build "$stage/package" "$output/$name"
(cd "$output"; sha256sum "$name" > SHA256SUMS; cat SHA256SUMS)
