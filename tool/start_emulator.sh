#!/usr/bin/env bash
# Installs a pinned emulator and system image and starts a headless x86_64
# phone with 2048 MB of memory, for the CI smoke test. It does not wait for the
# boot: tool/emulator_smoke.py does.
#
# Usage: start_emulator.sh {24|27} LOG_FILE
# Needs ANDROID_HOME, ANDROID_AVD_HOME and RUNNER_TEMP.
#
# Versions, archive names and checksums are those of Google's SDK repository, as
# listed in nixpkgs pkgs/development/mobile/androidenv/repo.json (2026-12-29).
set -euo pipefail

api=$1
log=$2
case $api in
  24) image_revision=8 ;;
  27) image_revision=1 ;;
  *) echo "Unsupported API level: $api" >&2; exit 2 ;;
esac
emulator_zip=emulator-linux_x64-16970787.zip # Emulator 37.3.10
emulator_sha1=5f7314368fc6c05c937f6991bb4106214dc389e7

sdk=${ANDROID_HOME:?}
tools=$sdk/cmdline-tools/latest/bin
image="system-images;android-$api;default;x86_64"

# The licences are already accepted on GitHub's runner; a prompt fails the run.
timeout 900 "$tools/sdkmanager" --install emulator "$image" </dev/null
properties=$sdk/system-images/android-$api/default/x86_64/source.properties
if ! grep -Eq "^Pkg\.Revision=$image_revision[[:space:]]*$" "$properties"; then
  echo "Expected revision $image_revision of $image:" >&2
  cat "$properties" >&2
  exit 1
fi

mkdir -p "${ANDROID_AVD_HOME:?}" "$(dirname "$log")"
echo no | timeout 120 "$tools/avdmanager" create avd --force -n smoke -k "$image"

# Swap in the pinned emulator last: avdmanager needs the one sdkmanager installed,
# because the archive has no package.xml.
curl -fsSL --retry 3 --max-time 600 -o "$RUNNER_TEMP/$emulator_zip" \
  "https://dl.google.com/android/repository/$emulator_zip"
echo "$emulator_sha1  $RUNNER_TEMP/$emulator_zip" | sha1sum -c -
rm -rf "$sdk/emulator"
unzip -q "$RUNNER_TEMP/$emulator_zip" -d "$sdk"

config=$ANDROID_AVD_HOME/smoke.avd/config.ini
sed -i -E '/^(hw\.ramSize|hw\.lcd\.(width|height|density))[[:space:]]*=/d' "$config"
printf '%s\n' hw.ramSize=2048 hw.lcd.width=720 hw.lcd.height=1280 \
  hw.lcd.density=320 >>"$config"

"$sdk/emulator/emulator" -accel-check
"$sdk/emulator/emulator" -version | head -n 1
nohup "$sdk/emulator/emulator" -avd smoke -memory 2048 -accel on \
  -gpu swiftshader_indirect -no-window -no-audio -no-boot-anim -no-snapshot \
  >"$log" 2>&1 &
