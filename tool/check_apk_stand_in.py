#!/usr/bin/env python3
"""Checks which APKs hold the mock's stand-in ad screen (ADR 0004).

Usage: check_apk_stand_in.py FLAVOR APK [APK ...] [--root REPOSITORY]

The markers are the Strings.standInAd* texts that stand_in_ad.dart shows, read
from strings.dart. They are searched for in libapp.so of every ABI, as UTF-16LE
(how Dart AOT stores Persian text) and as UTF-8. A store or adtest APK must hold
none. A mock APK must hold all of them: that is the positive control, without which a
changed encoding would let a store APK pass. So a run of the store flavors says
something only if the mock flavor of the same commit and toolchain passes too.

Exit codes: 0 passed, 1 failed, 2 usage or IO problem, or no readable markers.
"""

import argparse
import pathlib
import re
import sys
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
# adtest has a real provider in its place, so it must hold none, like a store.
FLAVORS = ("mock", "bazaar", "myket", "adtest")
SCREEN = "app/lib/access/stand_in_ad.dart"
STRINGS = "app/lib/ui/strings.dart"
ENCODINGS = ("utf-16-le", "utf-8")
# One or more adjacent single-quoted literals without escapes or interpolation.
LITERALS = r"((?:\s*'[^'\\$\n]*')+)\s*;"


def markers(root):
    """Name -> text of every standInAd string the screen uses."""
    screen = (root / SCREEN).read_text(encoding="utf-8")
    strings = (root / STRINGS).read_text(encoding="utf-8")
    names = sorted(set(re.findall(r"\bStrings\.(standInAd\w*)", screen)))
    if not names:
        raise ValueError(f"{SCREEN} uses no Strings.standInAd*")
    found = {}
    for name in names:
        match = re.search(rf"\bstatic const {name}\s*={LITERALS}", strings)
        text = "".join(re.findall(r"'([^']*)'", match[1])) if match else ""
        if not text:
            raise ValueError(f"no plain literal for {name} in {STRINGS}")
        found[name] = text
    return found


def check(texts, path, mock):
    """Returns a list of problems; [texts] is what markers() gives."""
    problems = []
    with zipfile.ZipFile(path) as apk:
        entries = apk.namelist()
        abis = sorted({e.split("/")[1] for e in entries
                       if e.startswith("lib/") and e.count("/") >= 2})
        if not abis:
            return ["no ABI: nothing under lib/"]
        for abi in abis:
            library = f"lib/{abi}/libapp.so"
            if library not in entries:
                problems.append(f"missing: {library}")
                continue
            data = apk.read(library)
            for name, text in texts.items():
                found = any(text.encode(e) in data for e in ENCODINGS)
                if mock and not found:
                    problems.append(f"{library}: {name} not found (positive control)")
                elif found and not mock:
                    problems.append(f"{library}: holds the stand-in's {name}")
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description="Check APKs for the stand-in ad.")
    parser.add_argument("flavor", choices=FLAVORS)
    parser.add_argument("apk", nargs="+")
    parser.add_argument("--root", type=pathlib.Path, default=ROOT)
    args = parser.parse_args(argv)
    failed = False
    try:
        texts = markers(args.root)
        for path in args.apk:
            print(f"stand-in ad: {path}")
            problems = check(texts, path, args.flavor == "mock")
            for problem in problems:
                print(f"  FAIL: {problem}")
            if not problems:
                state = "all" if args.flavor == "mock" else "none of the"
                print(f"  {state} {len(texts)} markers in libapp.so of every ABI")
            failed = failed or bool(problems)
    except (OSError, ValueError, zipfile.BadZipFile) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
