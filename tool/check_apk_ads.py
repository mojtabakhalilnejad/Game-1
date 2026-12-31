#!/usr/bin/env python3
"""Checks which APKs hold the ad SDK (ADR 0004).

Usage: check_apk_ads.py {mock|bazaar|myket|adtest} APK [APK ...]

An adtest APK must hold Adivery's class and its published test ids: that is the
positive control. Any other APK must hold none of the SDK: no string of a dex
file and no file name may name it or its crash reporter, and no file may hold
one of the test ids. So a run of another flavor says something only if adtest of
the same commit and toolchain passes too.

Exit codes: 0 passed, 1 failed, 2 usage or IO problem.
"""

import argparse
import sys
import zipfile

import check_apk_billing

FLAVORS = ("mock", "bazaar", "myket", "adtest")
# Adivery and sentry, as classes and as names, in lower case.
TRACES = ("com/adivery", "com.adivery", "io/sentry", "io.sentry")
SDK_CLASS = "Lcom/adivery/sdk/Adivery;"
# app/android/app/src/adtest/.../AdTestIds.kt (checked by the test).
TEST_IDS = (
    "59c36ce3-7125-40a7-bd34-144e6906c796",
    "16414bae-368e-4904-b259-c5b89362206d",
)


def check(flavor, path):
    """Returns a list of problems; empty means the APK is correct."""
    strings, held, named = set(), set(), []
    with zipfile.ZipFile(path) as apk:
        dexes = 0
        for name in apk.namelist():
            data = apk.read(name)
            if name.startswith("classes") and name.endswith(".dex"):
                dexes += 1
                strings.update(check_apk_billing.read_dex(data))
            if "adivery" in name.lower() or "sentry" in name.lower():
                named.append(name)
            held.update(
                i for i in TEST_IDS
                if i.encode() in data or i.encode("utf-16-le") in data
            )
    if not dexes:
        return ["no dex files"]
    if flavor == "adtest":
        problems = [] if SDK_CLASS in strings else [f"no {SDK_CLASS} (positive control)"]
        return problems + [f"no test id {i}" for i in TEST_IDS if i not in strings]
    problems = []
    hits = sorted(s for s in strings if any(t in s.lower() for t in TRACES))
    if hits:
        problems.append(f"holds the ad SDK: {hits[:3]}")
    if named:
        problems.append(f"holds files of the ad SDK: {sorted(named)[:3]}")
    if held:
        problems.append(f"holds the ad test ids: {sorted(held)}")
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description="Check APKs for the ad SDK.")
    parser.add_argument("flavor", choices=FLAVORS)
    parser.add_argument("apk", nargs="+")
    args = parser.parse_args(argv)
    failed = False
    try:
        for path in args.apk:
            print(f"ad SDK: {path}")
            problems = check(args.flavor, path)
            for problem in problems:
                print(f"  FAIL: {problem}")
            if not problems:
                print("  the SDK and its test ids" if args.flavor == "adtest"
                      else "  no ad SDK")
            failed = failed or bool(problems)
    except (OSError, ValueError, zipfile.BadZipFile) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
