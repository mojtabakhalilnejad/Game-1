#!/usr/bin/env python3
"""Checks that a flavor may be built with its access.json (ADR 0004).

Usage: check_access.py FLAVOR [--root REPOSITORY]

The file must be well formed, name only bundled cases, leave case 1 free and be
listed as an asset. mock and the test build adtest, which are no stores, may
lock. A store flavor may lock a case only if it is in
realAdFlavors of app/lib/access/ads.dart. In app/lib the stand-in ad is chosen
by rewardedAds in that file only (GameApp may hand it a navigator, behind
isMockBuild), and the fake ads of the tests are used nowhere.

Exit codes: 0 passed, 1 failed, 2 usage or IO problem.
"""

import argparse
import json
import pathlib
import re
import sys

import private_cases

ROOT = pathlib.Path(__file__).resolve().parent.parent
STORE_FLAVORS = ("bazaar", "myket")
# No store: they may lock without a place in realAdFlavors.
TEST_FLAVORS = ("mock", "adtest")
FLAVORS = (*TEST_FLAVORS, *STORE_FLAVORS)
ADS = "app/lib/access/ads.dart"
STAND_IN = "app/lib/access/stand_in_ad.dart"
# The only uses of the stand-in outside its own file, by the file they are in.
MOCK_CHOICE = {
    ADS: (r"^import 'stand_in_ad\.dart';$",
          r"rewardedAds\(\{bool mock = isMockBuild\}\)\s*=>"
          r"\s*mock\s*\?\s*const StandInAds\(\)"),
    "app/lib/ui/game_app.dart": (
        r"^import '\.\./access/stand_in_ad\.dart';$",
        r"\bif \(isMockBuild\) StandInAds\.navigator = _navigator;"),
}


def _no_repeats(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("a key is repeated")
    return data


def locked_cases(path, case_ids):
    """The ids [path] locks; ValueError if it is not a good access file."""
    data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_no_repeats)
    if not (isinstance(data, dict) and data.keys() == {"access_version", "locked"}
            and type(data["access_version"]) is int and data["access_version"] == 1
            and isinstance(data["locked"], dict)):
        raise ValueError("not an access file of version 1")
    free = private_cases.case_id(ROOT / "scenarios/nilan-folio")
    for case, kind in data["locked"].items():
        if case not in case_ids:
            raise ValueError(f"'{case}' is not a bundled case")
        if case == free:
            raise ValueError("case 1 is free and may not be locked")
        if kind != "rewarded_ad":
            raise ValueError(f"unknown kind for '{case}'")
    return sorted(data["locked"])


def real_ad_flavors(root):
    found = re.findall(r"^const Set<String> realAdFlavors = \{([^}]*)\};$",
                       (root / ADS).read_text(encoding="utf-8"), re.MULTILINE)
    if len(found) != 1 or not re.fullmatch(r"(\s*'\w+'\s*,?)*\s*", found[0]):
        raise ValueError(f"{ADS}: realAdFlavors cannot be read")
    return set(re.findall(r"'(\w+)'", found[0]))


def check_provider(flavor, locked, root):
    """ValueError unless [flavor] may lock [locked] with the ads of [root]."""
    real = real_ad_flavors(root)
    if not real <= set(STORE_FLAVORS):
        raise ValueError(f"only store flavors can have a real provider: {sorted(real)}")
    if flavor not in TEST_FLAVORS and locked and flavor not in real:
        raise ValueError(f"{flavor} locks {', '.join(locked)} "
                         "and has no real ad provider")


def check(flavor, root):
    """Returns the locked ids; ValueError with the reason if not allowed."""
    listed = root / "packages/bundled_cases"
    pubspec = private_cases.read_yaml(listed / "pubspec.yaml")
    access = listed / "access.json"
    declared = "access.json" in pubspec.get("flutter", {}).get("assets", [])
    if access.exists() != declared:
        raise ValueError("access.json and its asset entry: keep both or neither")
    locked = []
    if declared:
        ids = {private_cases.case_id(listed / d["path"])
               for d in pubspec["dependencies"].values()}
        locked = locked_cases(access, ids)
    for source in sorted((root / "app/lib").rglob("*.dart")):
        text = source.read_text(encoding="utf-8")
        name = source.relative_to(root).as_posix()
        if re.search(r"fake_ads|FakeRewardedAds", text):
            raise ValueError(f"{name}: the fake ads are for tests only")
        if name != STAND_IN:
            for allowed in MOCK_CHOICE.get(name, ()):
                text = re.sub(allowed, "", text, flags=re.MULTILINE)
            if re.search(r"stand_in_ad|StandInAds|rewardedAds\(\s*mock\s*:", text):
                raise ValueError(f"{name}: the stand-in ad is for the mock "
                                 f"choice in {ADS} only")
    check_provider(flavor, locked, root)
    return locked


def main(argv=None):
    parser = argparse.ArgumentParser(description="Check a flavor's access.json.")
    parser.add_argument("flavor", choices=FLAVORS)
    parser.add_argument("--root", type=pathlib.Path, default=ROOT)
    args = parser.parse_args(argv)
    try:
        locked = check(args.flavor, args.root.resolve())
    except ValueError as error:
        print(f"FAIL: {error}")
        return 1
    except (OSError, KeyError, TypeError, AttributeError,
            private_cases.Failed) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(f"PASS: {args.flavor}, {len(locked)} locked case(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
