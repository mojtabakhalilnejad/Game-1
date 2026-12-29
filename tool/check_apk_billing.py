#!/usr/bin/env python3
"""Checks that an APK holds only its own store's billing SDK.

Usage: check_apk_billing.py {mock|bazaar|myket} APK [APK ...]

The required SDK must be *defined* in a dex file (not merely referenced), and
the other stores' SDKs must not appear in any dex string at all. The SDKs are
kept from R8 renaming by app/android/app/proguard-<store>.pro.
"""

import struct
import sys
import zipfile

SDKS = {
    "bazaar": "Lir/cafebazaar/poolakey/",
    "myket": "Lir/myket/billingclient/",
}
# Broader than SDKS so that a moved or extra package is still caught.
FORBIDDEN = {"bazaar": "Lir/cafebazaar/", "myket": "Lir/myket/"}


def read_dex(data):
    """Returns (all strings, descriptors of the classes defined here)."""
    if data[:4] != b"dex\n":
        raise ValueError("not a dex file")

    def u4(offset):
        return struct.unpack_from("<I", data, offset)[0]

    def string(offset):
        while data[offset] & 0x80:  # skip the ULEB128 length
            offset += 1
        offset += 1
        return data[offset : data.index(0, offset)].decode("utf-8", "replace")

    strings = [string(u4(u4(0x3C) + 4 * i)) for i in range(u4(0x38))]
    types_off = u4(0x44)
    defined = [
        strings[u4(types_off + 4 * u4(u4(0x64) + 32 * i))]
        for i in range(u4(0x60))
    ]
    return strings, defined


def check(flavor, path):
    """Returns a list of problems; empty means the APK is correct."""
    strings, defined = [], []
    with zipfile.ZipFile(path) as apk:
        names = [
            n for n in apk.namelist()
            if n.startswith("classes") and n.endswith(".dex")
        ]
        if not names:
            return ["no dex files"]
        for name in names:
            found_strings, found_defined = read_dex(apk.read(name))
            strings += found_strings
            defined += found_defined

    problems = []
    for store, package in SDKS.items():
        if store == flavor:
            count = sum(d.startswith(package) for d in defined)
            if count == 0:
                problems.append(f"missing {store} SDK: no class under {package}")
            else:
                print(f"  {count} classes defined under {package}")
        else:
            hits = [s for s in strings if FORBIDDEN[store] in s]
            if hits:
                problems.append(f"contains {store} SDK: {hits[:3]}")
    return problems


def main(argv):
    if len(argv) < 2 or argv[0] not in ("mock", *SDKS):
        print(__doc__, file=sys.stderr)
        return 2
    failed = False
    for path in argv[1:]:
        print(f"{argv[0]}: {path}")
        for problem in check(argv[0], path):
            print(f"  FAIL: {problem}")
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
