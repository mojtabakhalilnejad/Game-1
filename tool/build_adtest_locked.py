#!/usr/bin/env python3
"""The adtest x86_64 APK with an invented locked case, for the emulator only.

Usage: build_adtest_locked.py --out DIR --build-number NUMBER --commit SHA

Builds in a temporary copy of this working tree, laid out as a private checkout
(check_private_mechanism.py): the same invented case, locked, beside case 1.
DIR, which must not exist, gets app-x86_64-adtest-locked.apk and, for
check_apk_cases.py, case/ and access.json. Needs flutter on PATH and
tools/validator/requirements.txt.
"""

import argparse
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile

import check_private_mechanism as mechanism
import private_cases

NAME = "app-x86_64-adtest-locked.apk"


def lay_out(private):
    """A private checkout in [private] with the invented case locked."""
    shutil.copytree(mechanism.TEMPLATE, private)
    mechanism.copy_tree(private / "engine")
    mechanism.make_case(private / "cases/example")
    locked = private_cases.case_id(private / "cases/example")
    (private / "bundled_cases/access.json").write_text(
        json.dumps({"access_version": 1, "locked": {locked: "rewarded_ad"}}),
        encoding="utf-8",
    )
    (private / "engine" / private_cases.OVERRIDES).write_text(
        private_cases.OVERRIDE_TEXT, encoding="utf-8"
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description="adtest APK with a locked case.")
    parser.add_argument("--out", required=True, type=pathlib.Path)
    parser.add_argument("--build-number", required=True)
    parser.add_argument("--commit", required=True)
    args = parser.parse_args(argv)
    out = args.out.resolve()
    out.mkdir(parents=True)
    flutter = shutil.which("flutter")
    if not flutter:
        print("flutter is not on PATH", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory() as temporary:
        private = pathlib.Path(temporary) / "private"
        lay_out(private)
        app = private / "engine/app"
        private_cases.pub_get(flutter, app)
        subprocess.run(
            [flutter, "build", "apk", "--release", "--no-pub",
             "--flavor", "adtest", "--target-platform", "android-x64",
             "--split-per-abi", f"--build-number={args.build_number}",
             f"--split-debug-info={temporary}/symbols",
             f"--dart-define=GIT_SHA={args.commit}"],
            cwd=app, check=True,
        )
        shutil.copy2(
            app / "build/app/outputs/flutter-apk/app-x86_64-adtest-release.apk",
            out / NAME,
        )
        shutil.copytree(private / "cases/example", out / "case")
        shutil.copy2(private / "bundled_cases/access.json", out / "access.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
