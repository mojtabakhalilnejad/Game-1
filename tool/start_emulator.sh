#!/usr/bin/env bash
# Installs a pinned emulator and system image and starts a headless x86_64
# phone for the CI smoke test (24 and 27, 2048 MB of memory) or the 16 KB page
# check (35 and 36, 16 KB system images, 4096 MB). It does not wait for the
# boot: tool/emulator_smoke.py does. The emulator's serial is emulator-5554.
#
# Usage: start_emulator.sh {24|27|35|36} LOG_FILE
# Needs ANDROID_HOME, ANDROID_AVD_HOME and RUNNER_TEMP.
#
# Versions, archive names and checksums are those of Google's SDK repository, as
# listed in nixpkgs pkgs/development/mobile/androidenv/repo.json (2026-12-29).
# The revisions of the 35 and 36 images are those that booted in a trial run on
# 2026-12-30.
set -euo pipefail

api=$1
log=$2
tag=default
memory=2048
case $api in
  24) image_revision=8 ;;
  27) image_revision=1 ;;
  35) image_revision=5 tag=google_apis_ps16k memory=4096 ;;
  36) image_revision=7 tag=google_apis_ps16k memory=4096 ;;
  *) echo "Unsupported API level: $api" >&2; exit 2 ;;
esac
emulator_zip=emulator-linux_x64-16970787.zip # Emulator 37.3.10
emulator_sha1=5f7314368fc6c05c937f6991bb4106214dc389e7

# System libraries the emulator links to and the runner image lacks.
sudo apt-get update -q
sudo apt-get install -yq --no-install-recommends libpulse0 libnss3 libxkbfile1 \
  libxcomposite1 libxcursor1 libxdamage1 libxi6 libxtst6 libx11-xcb1 \
  libasound2t64 libgl1

sdk=${ANDROID_HOME:?}
tools=$sdk/cmdline-tools/latest/bin
image="system-images;android-$api;$tag;x86_64"

# The licences are already accepted on GitHub's runner; a prompt fails the run.
timeout 900 "$tools/sdkmanager" --install emulator "$image" </dev/null
properties=$sdk/system-images/android-$api/$tag/x86_64/source.properties
if ! grep -Eq "^Pkg\.Revision=$image_revision[[:space:]]*$" "$properties"; then
  echo "Expected revision $image_revision of $image:" >&2
  cat "$properties" >&2
  exit 1
fi

mkdir -p "${ANDROID_AVD_HOME:?}" "$(dirname "$log")"
echo no | timeout 120 "$tools/avdmanager" create avd --force -n smoke -k "$image"

# Swap in the pinned emulator last: avdmanager needs the one sdkmanager installed,
# because the archive has no package.xml.
# --retry alone does not cover a transfer that breaks off (curl exit 92).
curl -fsSL --retry 3 --retry-all-errors --max-time 600 -o "$RUNNER_TEMP/$emulator_zip" \
  "https://dl.google.com/android/repository/$emulator_zip"
echo "$emulator_sha1  $RUNNER_TEMP/$emulator_zip" | sha1sum -c -
rm -rf "$sdk/emulator"
unzip -q "$RUNNER_TEMP/$emulator_zip" -d "$sdk"

config=$ANDROID_AVD_HOME/smoke.avd/config.ini
sed -i -E '/^(hw\.ramSize|hw\.lcd\.(width|height|density))[[:space:]]*=/d' "$config"
printf '%s\n' hw.ramSize="$memory" hw.lcd.width=720 hw.lcd.height=1280 \
  hw.lcd.density=320 >>"$config"

# Name every missing system library at once; the emulator stops at the first.
missing=$(LD_LIBRARY_PATH="$sdk/emulator/lib64:$sdk/emulator/lib64/qt/lib" \
  ldd "$sdk/emulator/qemu/linux-x86_64/qemu-system-x86_64" | grep 'not found' || true)
if [ -n "$missing" ]; then
  echo "Missing system libraries: $missing" >&2
  exit 1
fi
"$sdk/emulator/emulator" -accel-check
"$sdk/emulator/emulator" -version | head -n 1
nohup "$sdk/emulator/emulator" -avd smoke -port 5554 -memory "$memory" -accel on \
  -gpu swiftshader_indirect -no-window -no-audio -no-boot-anim -no-snapshot \
  >"$log" 2>&1 &
