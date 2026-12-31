#!/usr/bin/env python3
"""Checks what a launcher shows for a finished APK.

Usage: check_apk_launcher.py {mock|bazaar|myket|adtest} [--private-test] APK [APK ...]

Fails unless the app label is the flavor's, the icon is an adaptive icon with a
background, a foreground and a monochrome layer, and a round icon is set.

--private-test, with mock alone, expects the label of a private test build. Only
tool/private_cases.py passes it.

Reads the APK with aapt2 of the pinned build tools under ANDROID_HOME.
"""

import re
import subprocess
import sys

import sign_mock

# app_name in app/android/app/src/{main,mock,adtest}/res (checked by the test).
LABELS = {
    "mock": "بازدید آزمایشی",
    "bazaar": "آخرین بازدید",
    "myket": "آخرین بازدید",
    "adtest": "بازدید تبلیغ آزمایشی",
}
# app_name in app/android/app/src/privatetest/res, with --private-test only.
PRIVATE_TEST_LABEL = "بازدید خصوصی"
LAYERS = ("background", "foreground", "monochrome")


def aapt2(*args):
    return sign_mock.run([sign_mock.build_tool("aapt2"), "dump", *args])


def check(flavor, path, private_test=False):
    """Returns a list of problems; empty means the APK is correct."""
    badging = aapt2("badging", str(path))
    problems = []
    # Also every localised label, application-label-xx.
    labels = re.findall(r"^application-label(?:-[\w-]+)?:'(.*)'$", badging, re.M)
    label = PRIVATE_TEST_LABEL if private_test else LABELS[flavor]
    if set(labels) != {label}:
        problems.append(f"label {sorted(set(labels))}, not {label!r}")
    # What the newest Android takes: the file for the last density listed.
    icons = re.findall(r"^application-icon-\d+:'(.*)'$", badging, re.M)
    if not icons or not icons[-1].endswith(".xml"):
        problems.append(f"no adaptive icon: {icons[-1:]}")
    else:
        tree = aapt2("xmltree", "--file", icons[-1], str(path))
        elements = re.findall(r"^ *E: ([\w-]+) ", tree, re.M)
        if elements[:1] != ["adaptive-icon"]:
            problems.append(f"the icon is <{elements[:1]}>, not adaptive")
        problems += [f"the icon has no {x}" for x in LAYERS if x not in elements]
    manifest = aapt2("xmltree", "--file", "AndroidManifest.xml", str(path))
    if ":roundIcon(0x0101052c)=@" not in manifest:
        problems.append("no round icon")
    return problems


def main(argv):
    paths = argv[1:]
    private_test = paths[:1] == ["--private-test"]
    if private_test:
        paths = paths[1:]
    if not paths or argv[0] not in LABELS or (private_test and argv[0] != "mock"):
        print(__doc__, file=sys.stderr)
        return 2
    failed = False
    for path in paths:
        print(f"{argv[0]}: {path}")
        try:
            problems = check(argv[0], path, private_test)
        except (sign_mock.Failed, OSError, subprocess.TimeoutExpired) as error:
            problems = [str(error)]
        for problem in problems:
            print(f"  FAIL: {problem}")
            failed = True
        if not problems:
            print("  launcher label and icon OK")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
