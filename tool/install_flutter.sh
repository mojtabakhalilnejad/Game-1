#!/usr/bin/env bash
# Downloads the pinned Flutter SDK, verifies it and unpacks it to DIR/flutter.
# Usage: tool/install_flutter.sh DIR
set -euo pipefail

version=3.50.4
sha256=42e2c5ae1fb14b1653570b17d5f7b30d11cc3fb412d03e695ef8150bb8abf468
archive_name="flutter_linux_${version}-stable.tar.xz"
url="https://storage.googleapis.com/flutter_infra_release/releases/stable/linux/${archive_name}"

dest="${1:?usage: install_flutter.sh DIR}"
mkdir -p "$dest"
archive="$dest/$archive_name"

# A cached archive is verified again, exactly like a fresh download.
if [ ! -f "$archive" ]; then
  curl --fail --location --retry 3 --output "$archive.part" "$url"
  mv "$archive.part" "$archive"
fi
echo "$sha256  $archive" | sha256sum --check --strict

rm -rf "$dest/flutter"
tar -xf "$archive" -C "$dest"
echo "Flutter $version installed in $dest/flutter"
