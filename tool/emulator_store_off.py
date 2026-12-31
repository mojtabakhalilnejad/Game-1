#!/usr/bin/env python3
"""After emulator_play.py played case 1 with a store APK: the ad SDK never ran.

Usage: emulator_store_off.py --flavor {bazaar|myket} --out DIR
                             [--serial emulator-PORT]

DIR is the --out of that run, with its log, and the app is still installed.
Nothing of case 1 is locked, so nothing may have started the SDK: no configure
line in the log, no file of the SDK in the app's data and not one byte sent by
the app since it was installed (the checks of emulator_adtest.py, whose adtest
run is their positive control). It asks adb for root, so it only runs on a
verified emulator.

Exit codes: 0 passed, 1 failed, 2 usage.
"""

import argparse
import pathlib
import sys

import emulator_adtest as adtest
import emulator_smoke as smoke

FLAVORS = ("bazaar", "myket")


def check(out):
    package = smoke.PACKAGE
    phone = smoke.Phone(out)
    # An empty or foreign log would have no configure line either.
    if package not in phone.read_log():
        raise smoke.SmokeFailure(f"{phone.log} is not the log of a run of {package}")
    smoke.become_root()
    adtest.still_off(phone, package, "after playing case 1")


def main(argv=None):
    parser = argparse.ArgumentParser(description="The ad SDK stayed off.")
    parser.add_argument("--flavor", choices=FLAVORS, required=True)
    parser.add_argument("--out", type=pathlib.Path, required=True)
    parser.add_argument("--serial", help="emulator-PORT, default: ANDROID_SERIAL")
    args = parser.parse_args(argv)
    smoke.use_flavor(args.flavor)
    try:
        smoke.use_emulator(args.serial)
        check(args.out)
    except (smoke.SmokeFailure, smoke.NotVerified) as failure:
        print(f"FAILED: {failure}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
