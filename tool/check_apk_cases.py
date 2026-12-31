#!/usr/bin/env python3
"""Checks that an APK bundles exactly the files its cases name.

Usage: check_apk_cases.py --case CASE_DIR [--case CASE_DIR ...] [--access FILE]
                          APK [APK ...]

For each case: case.json, the locale files of case.locales and every asset that
is not planned, each with the bytes of the file in CASE_DIR. Any other asset of a
case package is refused: another case, an unnamed file, a resolution variant. A
case package is one named case_* or bundled_cases, or one given here; any
case.json counts too. FILE is the build's access.json, bundled by
bundled_cases. The app's and its libraries' own assets are not judged.

Exit codes: 0 passed, 1 failed, 2 usage or IO problem.
"""

import argparse
import json
import pathlib
import re
import sys
import urllib.parse
import zipfile

PACKAGES = "assets/flutter_assets/packages/"


def package_name(folder):
    """The pubspec name of the case in [folder]."""
    pubspec = (folder / "pubspec.yaml").read_text(encoding="utf-8")
    name = re.search(r"^name: +(\w+) *$", pubspec, re.MULTILINE)
    if not name:
        raise ValueError(f"{folder}/pubspec.yaml has no name")
    return name[1]


def package_entries(apk):
    """(name, package, path inside it, info) of every package asset in [apk]."""
    for info in apk.infolist():
        # Flutter percent-encodes asset paths.
        name = urllib.parse.unquote(info.filename)
        if name.startswith(PACKAGES) and not info.is_dir():
            package, _, rest = name[len(PACKAGES):].partition("/")
            yield name, package, rest, info


def expected(folder):
    """APK entry -> source file, for the case in [folder]."""
    name = package_name(folder)
    case = json.loads((folder / "case.json").read_text(encoding="utf-8"))
    files = ["case.json",
             *(f"locales/{locale}.json" for locale in case["case"]["locales"]),
             *(a["path"] for a in case["assets"] if a["status"] != "planned")]
    return {f"{PACKAGES}{name}/{file}": folder / file for file in files}


def check(files, path):
    """Returns a list of problems; [files] is what expected() gives."""
    problems, found = [], set()
    packages = {entry[len(PACKAGES):].split("/")[0] for entry in files}
    with zipfile.ZipFile(path) as apk:
        for name, package, rest, info in package_entries(apk):
            if not (package in packages or package == "bundled_cases"
                    or package.startswith("case_") or rest.endswith("case.json")):
                continue
            if name in found:
                problems.append(f"twice in the APK: {name}")
            elif name not in files:
                problems.append(f"not named by a case: {name}")
            elif apk.read(info) != files[name].read_bytes():
                problems.append(f"differs from the case's file: {name}")
            found.add(name)
    problems += [f"missing: {name}" for name in sorted(files.keys() - found)]
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description="Check the case assets of APKs.")
    parser.add_argument("--case", action="append", required=True, type=pathlib.Path)
    parser.add_argument("--access", type=pathlib.Path)
    parser.add_argument("apk", nargs="+")
    args = parser.parse_args(argv)
    failed = False
    try:
        files = {}
        for folder in args.case:
            files.update(expected(folder))
        if args.access:
            files[f"{PACKAGES}bundled_cases/access.json"] = args.access
        for path in args.apk:
            print(f"case assets: {path}")
            problems = check(files, path)
            for problem in problems:
                print(f"  FAIL: {problem}")
            if not problems:
                extra = " and access.json" if args.access else ""
                print(f"  exactly the {len(files) - bool(args.access)} files of "
                      f"{len(args.case)} case(s){extra}")
            failed = failed or bool(problems)
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
