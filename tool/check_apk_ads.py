#!/usr/bin/env python3
"""Checks which APKs hold the ad SDK, and with which ids (ADR 0004).

Usage: check_apk_ads.py {mock|bazaar|myket|adtest} [--ids ADS_PROPERTIES]
       APK [APK ...]

bazaar, myket and adtest must hold Adivery's class and exactly one id string
(app/android/app/src/ads/.../AdIds.kt):
- adtest: the published test ids, and the probe, its video and the test panel,
  which are the positive controls of the same checks on a store;
- bazaar and myket: the ids that ADS_PROPERTIES names for that flavor, or
  without them the placeholder, which never reaches the SDK. Never a test id, the
  probe, its video or the panel.
mock must hold none of it: no string of a dex file and no file name may name the
SDK or its crash reporter. So a run of another flavor says something only if
adtest of the same commit and toolchain passes too.

ADS_PROPERTIES is ads.properties of a private folder (docs/private-cases.md).
No id is ever printed: only whether they match.

Exit codes: 0 passed, 1 failed, 2 usage or IO problem.
"""

import argparse
import hashlib
import pathlib
import re
import sys
import zipfile

import check_apk_billing

FLAVORS = ("mock", "bazaar", "myket", "adtest")
STORES = ("bazaar", "myket")
# Adivery and sentry, as classes and as names, in lower case.
TRACES = ("com/adivery", "com.adivery", "io/sentry", "io.sentry")
SDK_CLASS = "Lcom/adivery/sdk/Adivery;"
# app/android/app/src/adtest/.../AdTestIds.kt (checked by the test).
TEST_IDS = (
    "59c36ce3-7125-40a7-bd34-144e6906c796",
    "16414bae-368e-4904-b259-c5b89362206d",
)
# app/android/app/src/ads/.../AdIds.kt and build.gradle.kts (checked by the test).
MARKER = "gameone.ads:"
PLACEHOLDER = "NO-AD-ID"
ID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")
KEYS = tuple(f"{flavor}.{what}" for flavor in STORES for what in ("app", "rewarded"))
# What only adtest has: the probe's class, its video (by its bytes, as resource
# names are shortened) and the line the test panel prints, in libapp.so.
PROBE = "AdVideoProbeActivity"
PROBE_VIDEO = "8753d0b724d63ebb95ecbf626d3758e8ad36cf97325d52ac47ea7af08ce7224e"
PANEL = b"AdResult: "


def packed(ids):
    """The id string of a build with [ids] (app, rewarded), None: placeholder."""
    return MARKER + ":".join(ids or (PLACEHOLDER, PLACEHOLDER))


def read_ids(path):
    """{flavor: (app, rewarded)} of an ads.properties, or ValueError. A message
    names a line or a key, never a value."""
    path = pathlib.Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"{path.name} is not a file")
    values = {}
    text = path.read_bytes().decode("ascii", "replace")
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, equals, value = (part.strip() for part in line.partition("="))
        where = f"{path.name}, line {number}"
        if not equals or key not in KEYS:
            raise ValueError(f"{where}: not one of {', '.join(KEYS)}=ID")
        if key in values:
            raise ValueError(f"{where}: {key} is repeated")
        if not ID.fullmatch(value):
            raise ValueError(f"{where}: {key} is not an id (lower case UUID)")
        if value in TEST_IDS:
            raise ValueError(f"{where}: {key} is a test id of Adivery")
        values[key] = value
    found = {}
    for flavor in STORES:
        pair = [values.get(f"{flavor}.{what}") for what in ("app", "rewarded")]
        if any(pair):
            if not all(pair):
                raise ValueError(f"{path.name}: {flavor} needs both app and rewarded")
            if pair[0] == pair[1]:
                raise ValueError(f"{path.name}: the two ids of {flavor} are the same")
            found[flavor] = tuple(pair)
    return found


def check(flavor, path, ids=None, signing=False):
    """Returns a list of problems; empty means the APK is correct. [ids] is the
    (app, rewarded) of a store flavor. With [signing], a store APK without real
    ids, or with none to compare with, is refused."""
    strings, named, held = set(), [], set()
    video = panel = False
    with zipfile.ZipFile(path) as apk:
        dexes = 0
        for name in apk.namelist():
            data = apk.read(name)
            if name.startswith("classes") and name.endswith(".dex"):
                dexes += 1
                strings.update(check_apk_billing.read_dex(data))
            if "adivery" in name.lower() or "sentry" in name.lower():
                named.append(name)
            video = video or hashlib.sha256(data).hexdigest() == PROBE_VIDEO
            panel = panel or (name.endswith("/libapp.so") and PANEL in data)
            held.update(
                i for i in TEST_IDS
                if i.encode() in data or i.encode("utf-16-le") in data
            )
    if not dexes:
        return ["no dex files"]
    markers = sorted(s for s in strings if s.startswith(MARKER))
    probe = any(PROBE in s for s in strings)
    problems = []
    if flavor == "mock":
        hits = sorted(s for s in strings if any(t in s.lower() for t in TRACES))
        if hits:
            problems.append(f"holds the ad SDK: {hits[:3]}")
        if named:
            problems.append(f"holds files of the ad SDK: {sorted(named)[:3]}")
        if markers:
            problems.append("holds an ad id string")
    else:
        if SDK_CLASS not in strings:
            problems.append(f"no {SDK_CLASS}")
        wanted = packed(TEST_IDS if flavor == "adtest" else ids)
        if len(markers) != 1:
            problems.append(f"{len(markers)} ad id strings, not one")
    if flavor == "adtest":
        if markers != [wanted]:
            problems.append("its ids are not the test ids")
        for what, there in (("probe", probe), ("probe video", video),
                            ("test panel", panel)):
            if not there:
                problems.append(f"no {what} (positive control)")
        return problems
    for what, there in (("test ids", held), ("probe", probe),
                        ("probe video", video), ("test panel", panel)):
        if there:
            problems.append(f"holds the ad {what}")
    if flavor in STORES and len(markers) == 1:
        placeholder = markers == [packed(None)]
        if signing and placeholder:
            problems.append("its ad ids are the placeholder: never signed")
        elif signing and not ids:
            problems.append(
                "there are no ad ids to compare with: they come from "
                "ads.properties of a private folder (--private)"
            )
        elif markers != [wanted]:
            problems.append(
                "its ad ids do not match those of ads.properties" if ids
                else "its ad ids are not the placeholder, and no --ids was given"
            )
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description="Check APKs for the ad SDK.")
    parser.add_argument("flavor", choices=FLAVORS)
    parser.add_argument("--ids", help="ads.properties, for a store flavor")
    parser.add_argument("apk", nargs="+")
    args = parser.parse_args(argv)
    failed = False
    try:
        ids = read_ids(args.ids).get(args.flavor) if args.ids else None
        for path in args.apk:
            print(f"ad SDK: {path}")
            problems = check(args.flavor, path, ids)
            for problem in problems:
                print(f"  FAIL: {problem}")
            if not problems:
                print("  " + {
                    "mock": "no ad SDK",
                    "adtest": "the SDK and its test ids",
                }.get(args.flavor, "the SDK; its ids match "
                      + ("those of --ids" if ids else "the placeholder")))
            failed = failed or bool(problems)
    except (OSError, ValueError, zipfile.BadZipFile) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
