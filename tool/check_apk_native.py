#!/usr/bin/env python3
"""Checks an APK's native libraries: 16 KB pages and computed installed size.

Usage: check_apk_native.py [--libs {compressed|stored}] APK [APK ...]

16 KB page size, for the 64-bit ABIs: every ELF LOAD segment must be aligned to
16384 bytes or more, and a library stored uncompressed (mapped straight from the
APK) must also start at a multiple of 16384 in the file. A compressed library is
unpacked into a file of its own at install, so its place in the APK does not
matter. 32-bit libraries are listed but not judged: 16 KB pages are 64-bit only.
This reads the files; it does not run them on a 16 KB system.

Installed size (computed): the APK plus the libraries Android unpacks from it,
without compiled code (oat) or app data. It must not exceed INSTALLED_LIMIT.

--libs also requires every library to be stored that way.
"""

import argparse
import os
import struct
import sys
import zipfile

PAGE = 16384
ABIS_64 = ("arm64-v8a", "x86_64")
# Bytes (1 MB = 1,000,000), for one APK plus its unpacked libraries. PROVISIONAL:
# proposed from a local estimate (x86_64 about 26.8 MB, arm64-v8a 25.2 MB) with
# about 8 MB of room; to be set again from the first CI measurement.
INSTALLED_LIMIT = 35_000_000
PT_LOAD = 1


def load_alignments(data):
    """The p_align of every LOAD segment of an ELF file."""
    if data[:4] != b"\x7fELF" or len(data) < 52 or data[5] != 1:
        raise ValueError("not a little-endian ELF file")
    if data[4] == 2:  # 64-bit
        (table,) = struct.unpack_from("<Q", data, 0x20)
        size, count = struct.unpack_from("<HH", data, 0x36)
        align_at, align = 0x30, "<Q"
    elif data[4] == 1:  # 32-bit
        (table,) = struct.unpack_from("<I", data, 0x1C)
        size, count = struct.unpack_from("<HH", data, 0x2A)
        align_at, align = 0x1C, "<I"
    else:
        raise ValueError("unknown ELF class")
    found = []
    for i in range(count):
        header = table + i * size
        if struct.unpack_from("<I", data, header)[0] == PT_LOAD:
            found.append(struct.unpack_from(align, data, header + align_at)[0])
    if not found:
        raise ValueError("no LOAD segment")
    return found


def data_offset(file, info):
    """Where an entry's bytes start: after its local header, not the central one."""
    file.seek(info.header_offset)
    header = file.read(30)
    if header[:4] != b"PK\x03\x04":
        raise ValueError(f"bad local header: {info.filename}")
    name, extra = struct.unpack_from("<HH", header, 26)
    return info.header_offset + 30 + name + extra


def libraries(apk):
    return [
        i
        for i in apk.infolist()
        if i.filename.startswith("lib/") and i.filename.endswith(".so")
    ]


def installed_bytes(path):
    """The APK plus the libraries that are unpacked from it at install."""
    with zipfile.ZipFile(path) as apk:
        unpacked = sum(
            i.file_size
            for i in libraries(apk)
            if i.compress_type != zipfile.ZIP_STORED
        )
    return os.path.getsize(path) + unpacked


def check(path, libs=None):
    """Returns a list of problems; empty means the APK is correct."""
    problems = []
    with zipfile.ZipFile(path) as apk, open(path, "rb") as file:
        entries = libraries(apk)
        if not entries:
            return ["no native libraries"]
        for info in entries:
            name = info.filename
            abi = name.split("/")[1]
            stored = info.compress_type == zipfile.ZIP_STORED
            aligns = load_alignments(apk.read(info))
            how = "stored" if stored else "compressed"
            text = f"  {name}: {info.file_size} bytes, {how} {info.compress_size}"
            text += f", LOAD align {sorted(set(aligns))}"
            if libs and how != libs:
                problems.append(f"{name} is {how}, expected {libs}")
            if abi not in ABIS_64:
                print(text + " (32-bit, not judged)")
                continue
            if min(aligns) < PAGE:
                problems.append(f"{name}: LOAD segment aligned to {min(aligns)}")
            if stored:
                offset = data_offset(file, info)
                text += f", offset in APK {offset}"
                if offset % PAGE:
                    problems.append(f"{name}: stored at offset {offset}, not 16 KB")
            print(text)
    total = installed_bytes(path)
    print(
        f"  computed installed size (APK + unpacked libraries): {total} bytes, "
        f"limit {INSTALLED_LIMIT}"
    )
    if total > INSTALLED_LIMIT:
        problems.append(f"installed size {total} is over {INSTALLED_LIMIT}")
    return problems


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--libs", choices=("compressed", "stored"))
    parser.add_argument("apks", nargs="+")
    args = parser.parse_args(argv)
    failed = False
    for path in args.apks:
        print(path)
        for problem in check(path, args.libs):
            print(f"  FAIL: {problem}")
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
