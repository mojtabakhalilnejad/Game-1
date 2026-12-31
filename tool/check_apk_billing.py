#!/usr/bin/env python3
"""Checks that an APK holds no trace of a store's billing SDK, whatever its
flavor: the first store version sells nothing.

Usage: check_apk_billing.py [--adtest] APK [APK ...]

No string of any dex file may name an SDK's package or a store's app. The store
apps' names are there because they survive R8 renaming an SDK's classes. The
manifest is checked by check_apk_manifest.py.

--adtest is for the APKs of that flavor alone: its ad SDK names the two store
apps, so exactly those two strings are let through there. A store's billing
classes and every longer name still fail.
"""

import struct
import sys
import zipfile

TRACES = (
    # Poolakey and Myket's billing library, as classes and as names.
    "Lir/cafebazaar/", "ir.cafebazaar.",
    "Lir/myket/", "ir.myket.",
    # The store apps that such a library talks to.
    "com.farsitel.bazaar", "ir.mservices.market",
)  # fmt: skip


# What Adivery's SDK holds in the adtest APK, and nothing longer.
ADTEST_NAMES = ("com.farsitel.bazaar", "ir.mservices.market")


def read_dex(data):
    """All the strings of a dex file."""
    if data[:4] != b"dex\n":
        raise ValueError("not a dex file")

    def u4(offset):
        return struct.unpack_from("<I", data, offset)[0]

    def string(offset):
        while data[offset] & 0x80:  # skip the ULEB128 length
            offset += 1
        offset += 1
        return data[offset : data.index(0, offset)].decode("utf-8", "replace")

    return [string(u4(u4(0x3C) + 4 * i)) for i in range(u4(0x38))]


def check(path, adtest=False):
    """Returns a list of problems; empty means the APK is correct."""
    strings = []
    with zipfile.ZipFile(path) as apk:
        names = [
            n for n in apk.namelist()
            if n.startswith("classes") and n.endswith(".dex")
        ]
        if not names:
            return ["no dex files"]
        for name in names:
            strings += read_dex(apk.read(name))
    allowed = ADTEST_NAMES if adtest else ()
    hits = sorted({
        s for s in strings
        if s not in allowed and any(trace in s for trace in TRACES)
    })
    return [f"contains a store SDK: {hits[:3]}"] if hits else []


def main(argv):
    adtest = argv[:1] == ["--adtest"]
    if adtest:
        argv = argv[1:]
    if not argv:
        print(__doc__, file=sys.stderr)
        return 2
    failed = False
    for path in argv:
        print(path)
        for problem in check(path, adtest):
            print(f"  FAIL: {problem}")
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
