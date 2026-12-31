#!/usr/bin/env bash
# Installs the pinned Android NDK into ANDROID_HOME/ndk/VERSION, where Gradle
# looks first. Otherwise Gradle downloads it itself during the build, without a
# second try, and a download that broke off has stopped CI runs ("Error on
# ZipFile unknown archive").
#
# Usage: install_ndk.sh   (needs ANDROID_HOME; downloads 722 MB)
#
# The archive is unpacked only if its size and both checksums are right, and into
# a folder of its own first, so a broken one never reaches the SDK. The size and
# SHA-1 are those of Google's SDK repository (repository2-3.xml, 2026-12-31). The
# SHA-256 is of the file that had them that day.
set -euo pipefail

version=28.2.13676358 # ndkVersion in app/android/app/build.gradle.kts
archive=android-ndk-r28c-linux.zip
top=android-ndk-r28c
size=722261334
sha1=a7b54a5de87fecd125a17d54f73c446199e72a64
sha256=dfb20d396df28ca02a8c708314b814a4d961dc9074f9a161932746f815aa552f

target=${ANDROID_HOME:?}/ndk/$version
has_version() {
  grep -Eq "^Pkg\.Revision = ${version//./\\.}[[:space:]]*$" "$1/source.properties"
}

if [ -e "$target" ]; then
  if has_version "$target"; then
    echo "NDK $version is already in $target"
    exit 0
  fi
  echo "$target exists and is not NDK $version: remove it first" >&2
  exit 1
fi

mkdir -p "$ANDROID_HOME/ndk"
# On the SDK's own disk, so that the last step is one rename.
staging=$(mktemp -d "$ANDROID_HOME/.ndk-staging-XXXXXX")
trap 'rm -rf "$staging"' EXIT

good() {
  [ "$(stat -c %s "$staging/$archive")" = "$size" ] &&
    echo "$sha1  $staging/$archive" | sha1sum --check --strict &&
    echo "$sha256  $staging/$archive" | sha256sum --check --strict
}
for attempt in 1 2 3; do
  rm -f "$staging/$archive"
  if curl -fsSL --max-time 600 -o "$staging/$archive" \
    "https://dl.google.com/android/repository/$archive" && good; then
    break
  fi
  echo "Download $attempt of 3 failed or is not the pinned file" >&2
  if [ "$attempt" = 3 ]; then exit 1; fi
  sleep $((attempt * ${NDK_RETRY_SECONDS:-10}))
done

unzip -q "$staging/$archive" -d "$staging/unpacked"
rm "$staging/$archive"
has_version "$staging/unpacked/$top"
mv "$staging/unpacked/$top" "$target"
echo "NDK $version installed in $target"
