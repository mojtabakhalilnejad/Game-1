#!/usr/bin/env bash
# Fails unless the running emulator is the API level given, has 16 KB memory
# pages, and has both page size compatibility properties off. Prints what it read.
# Used before and after the play in .github/workflows/page-16k.yml.
#
# Usage: check_page_16k.sh API   (adb on PATH, ANDROID_SERIAL set)
set -euo pipefail

want=$1
read_phone() { adb shell "$@" </dev/null | tr -d '\r'; }
expect() {
  if [ "$2" != "$3" ]; then
    echo "$1 is '$2', expected '$3'" >&2
    exit 1
  fi
}

sdk=$(read_phone getprop ro.build.version.sdk)
size=$(read_phone getconf PAGE_SIZE)
linker=$(read_phone getprop bionic.linker.16kb.app_compat.enabled)
manager=$(read_phone getprop pm.16kb.app_compat.disabled)
expect ro.build.version.sdk "$sdk" "$want"
expect PAGE_SIZE "$size" 16384
expect bionic.linker.16kb.app_compat.enabled "$linker" false
expect pm.16kb.app_compat.disabled "$manager" true
echo "PAGE16K-CONDITIONS| sdk=$sdk page_size=$size" \
  "bionic.linker.16kb.app_compat.enabled=$linker pm.16kb.app_compat.disabled=$manager"
