#!/usr/bin/env python3
"""Keeps the Dart debug symbols of one published build in a private folder, on
the owner's own computer (docs/release-signing.md). Never run in CI.

Usage: keep_symbols.py save --symbols DIR --apks DIR --flavor {bazaar|myket|mock}
                            --commit SHA --archive DIR [--sdk DIR]
       keep_symbols.py check --archive DIR

save: --symbols is the unzipped artifact symbols-<flavor>-<commit> and --apks
the unzipped artifact apk-<flavor>-<commit> of the same CI run. All three ABIs
are needed. The build commit in the manifest of every APK must be --commit, and
each symbols file must carry the GNU build id of lib/<abi>/libapp.so in its
APK. The result is
<archive>/<flavor>-<versionName>-<build number>-<commit>/ with the symbol files,
manifest.json and SHA256SUMS. An entry is never overwritten: saving the same
files again changes nothing, different ones are refused.

check: reads every entry of the archive again and compares the checksums.

The build id says that symbols and APK have the same machine code. It does not
say that they come from the same source: a change of comments or blank lines
moves line numbers and leaves libapp.so as it was. So take both artifacts from
one run.

The owner's store signing changes an APK's SHA-256, not the build id, so the
entry also fits the signed APKs. The SHA-256 kept is that of the CI APK.

The archive must be outside every git folder; keep it private and back it up.
Nothing is uploaded or sent, and no key is used. Needs Python 3.11; save also
needs the pinned Android build tools (--sdk or ANDROID_HOME).
"""

import argparse
import hashlib
import json
import os
import pathlib
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile

import check_apk_manifest
import sign_mock
from sign_mock import Failed

# ABI: Flutter's name of its symbols file, ELF class (1: 32 bit) and machine.
ABIS = {
    "armeabi-v7a": ("arm", 1, 40),
    "arm64-v8a": ("arm64", 2, 183),
    "x86_64": ("x64", 2, 62),
}
MANIFEST = "manifest.json"
SUMS = "SHA256SUMS"
NOTE = (
    "apkSha256 is of the APK as CI built it. Store signing changes that hash, "
    "not the build id of libapp.so."
)


def symbols_name(abi):
    return f"app.android-{ABIS[abi][0]}.symbols"


def apk_name(abi, flavor):
    return f"app-{abi}-{flavor}-release.apk"


def sha256(path):
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def read_elf(data, what):
    """(class, machine, {section name: (type, bytes in the file)}) of a little
    endian ELF file, which every Android ABI here is."""
    try:
        if data[:4] != b"\x7fELF" or data[4] not in (1, 2) or data[5] != 1:
            raise Failed(f"{what}: not a little endian ELF file")
        bits = data[4]
        (machine,) = struct.unpack_from("<H", data, 18)
        if bits == 1:
            (table,) = struct.unpack_from("<I", data, 32)
            size, count, names = struct.unpack_from("<HHH", data, 46)
            header = "<IIIIII"
        else:
            (table,) = struct.unpack_from("<Q", data, 40)
            size, count, names = struct.unpack_from("<HHH", data, 58)
            header = "<IIQQQQ"
        if table + count * size > len(data):
            raise Failed(f"{what}: a cut off ELF file")
        found = []
        for index in range(count):
            name, kind, _, _, offset, length = struct.unpack_from(
                header, data, table + index * size
            )
            # 8 is SHT_NOBITS: nothing of it is in the file.
            body = b"" if kind == 8 else data[offset : offset + length]
            if kind != 8 and len(body) != length:
                raise Failed(f"{what}: a cut off ELF file")
            found.append((name, kind, body))
        strings = found[names][2]
        sections = {}
        for name, kind, body in found:
            label = strings[name : strings.index(b"\0", name)].decode("ascii")
            sections[label] = (kind, body)
    except (struct.error, IndexError, ValueError):
        raise Failed(f"{what}: a cut off or damaged ELF file") from None
    return bits, machine, sections


def build_id(data, abi, what):
    """(GNU build id in hex, sections) of an ELF file of this ABI."""
    bits, machine, sections = read_elf(data, what)
    if (bits, machine) != ABIS[abi][1:]:
        raise Failed(f"{what}: not an ELF file for {abi}")
    note = sections.get(".note.gnu.build-id", (0, b""))[1]
    # One note: name size, value size, type 3 (NT_GNU_BUILD_ID), "GNU\0", value.
    if len(note) >= 16:
        name_size, size, kind = struct.unpack_from("<III", note)
        named = (name_size, kind, note[12:16]) == (4, 3, b"GNU\0")
        if named and size and len(note) >= 16 + size:
            return note[16 : 16 + size].hex(), sections
    raise Failed(f"{what}: no GNU build id")


def check_archive_place(path):
    path = pathlib.Path(path).resolve()
    if any((folder / ".git").exists() for folder in (path, *path.parents)):
        raise Failed("the archive is inside a git folder: choose a folder outside it")
    return path


def exact_files(folder, pattern, expected):
    """The files of this pattern in folder must be exactly the expected ones."""
    folder = pathlib.Path(folder)
    if not folder.is_dir():
        raise Failed(f"no folder {folder}")
    found = {p.name for p in folder.glob(pattern)}
    missing, extra = sorted(set(expected) - found), sorted(found - set(expected))
    if missing or extra:
        raise Failed(
            f"{folder}: missing {missing or 'none'}, not expected {extra or 'none'}"
        )


def check_apk(apk, abi, flavor, commit):
    """(versionName, build number, versionCode, build id of libapp.so)."""
    sign_mock.check_code(apk, abi)
    problems = check_apk_manifest.check(flavor, apk, commit)
    if problems:
        raise Failed(f"{apk.name}: {'; '.join(problems)}")
    _, code, version = sign_mock.badging(apk)
    if not re.fullmatch(r"[0-9A-Za-z._+-]+", version):
        raise Failed(f"{apk.name}: versionName {version!r} cannot name a folder")
    # What Flutter adds for a split APK; the rest is --build-number.
    number = code - sign_mock.ABIS[abi] * 1000
    if number < 0:
        raise Failed(f"{apk.name}: versionCode {code} is not that of a {abi} split APK")
    with zipfile.ZipFile(apk) as archive:
        library = archive.read(f"lib/{abi}/libapp.so")
    found, _ = build_id(library, abi, f"{apk.name}: libapp.so")
    return version, number, code, found


def collect(args, folder, entry):
    """Writes the entry into folder/entry and returns its name."""
    abis, builds = {}, set()
    for abi in ABIS:
        # Copies, so that what was checked is what is kept.
        symbols = entry / symbols_name(abi)
        shutil.copyfile(pathlib.Path(args.symbols) / symbols.name, symbols)
        apk = folder / apk_name(abi, args.flavor)
        shutil.copyfile(pathlib.Path(args.apks) / apk.name, apk)

        version, number, code, wanted = check_apk(apk, abi, args.flavor, args.commit)
        found, sections = build_id(symbols.read_bytes(), abi, symbols.name)
        # libapp.so has the same build id and is no symbols file.
        if not sections.get(".debug_info", (0, b""))[1]:
            raise Failed(f"{symbols.name}: no debug information in it")
        if found != wanted:
            raise Failed(
                f"{symbols.name}: build id {found}, libapp.so of {apk.name} has "
                f"{wanted}: take both artifacts from the same run"
            )
        builds.add((version, number))
        abis[abi] = {
            "symbols": symbols.name,
            "buildId": found,
            "apk": apk.name,
            "apkSha256": sha256(apk),
            "versionCode": code,
        }
    if len(builds) != 1:
        raise Failed(f"the APKs are not of one build: {sorted(builds)}")
    ((version, number),) = builds
    manifest = {
        "flavor": args.flavor,
        "commit": args.commit,
        "versionName": version,
        "buildNumber": number,
        "note": NOTE,
        "abis": abis,
    }
    (entry / MANIFEST).write_bytes((json.dumps(manifest, indent=2) + "\n").encode())
    lines = [f"{sha256(p)}  {p.name}\n" for p in sorted(entry.iterdir())]
    (entry / SUMS).write_bytes("".join(lines).encode())
    return f"{args.flavor}-{version}-{number}-{args.commit}"


def same(old, new):
    """Whether the folder old holds exactly the files of the folder new."""
    if old.is_symlink() or not old.is_dir():
        return False
    names = sorted(p.name for p in new.iterdir())
    return sorted(p.name for p in old.iterdir()) == names and all(
        (old / n).is_file() and sha256(old / n) == sha256(new / n) for n in names
    )


def save(args):
    """(the entry's folder, whether it is new), or raises and changes no entry."""
    if args.sdk:
        os.environ["ANDROID_HOME"] = args.sdk
    args.commit = args.commit.strip().lower()
    if not re.fullmatch(r"[0-9a-f]{40}", args.commit):
        raise Failed("--commit is the full 40-character commit of the CI run")
    sign_mock.build_tool("aapt2")
    archive = check_archive_place(args.archive)
    exact_files(args.symbols, "*.symbols", [symbols_name(a) for a in ABIS])
    exact_files(args.apks, "*.apk", [apk_name(a, args.flavor) for a in ABIS])
    # Folders 0700 and files 0600.
    old_mask = os.umask(0o077)
    try:
        archive.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".saving-", dir=archive) as folder:
            folder = pathlib.Path(folder)
            entry = folder / "entry"
            entry.mkdir()
            target = archive / collect(args, folder, entry)
            if os.path.lexists(target):
                if same(target, entry):
                    return target, False
                raise Failed(
                    f"{target} already exists with other content: nothing is "
                    "overwritten"
                )
            entry.rename(target)
    finally:
        os.umask(old_mask)
    return target, True


def entry_problem(entry):
    """What is wrong with one entry of the archive, or None."""
    if entry.is_symlink() or not entry.is_dir():
        return "not an entry folder"
    expected = sorted([MANIFEST, *map(symbols_name, ABIS)])
    files = sorted(p.name for p in entry.iterdir())
    if files != sorted([*expected, SUMS]):
        return f"holds {files}, not {sorted([*expected, SUMS])}"
    listed = {}
    for line in (entry / SUMS).read_text(encoding="utf-8").splitlines():
        match = re.fullmatch(r"([0-9a-f]{64})  (.+)", line)
        if not match or match[2] in listed:
            return f"a bad line in {SUMS}"
        listed[match[2]] = match[1]
    if sorted(listed) != expected:
        return f"{SUMS} does not list exactly {expected}"
    changed = [name for name in expected if sha256(entry / name) != listed[name]]
    if changed:
        return f"checksum does not match: {', '.join(changed)}"
    return None


def check(path):
    """True if there is at least one entry and every one is as it was saved."""
    archive = pathlib.Path(path)
    if not archive.is_dir():
        raise Failed(f"no archive folder {archive}")
    good = bad = 0
    for entry in sorted(archive.iterdir()):
        # .saving-* is what a stopped run left; .DS_Store and the like.
        if entry.name.startswith("."):
            continue
        try:
            problem = entry_problem(entry)
        except (OSError, ValueError) as error:
            problem = str(error)
        print(f"FAIL: {entry.name}: {problem}" if problem else f"OK: {entry.name}")
        bad += bool(problem)
        good += not problem
    print(f"{good} entries OK, {bad} bad")
    if not good + bad:
        print("FAIL: the archive holds no entry", file=sys.stderr)
    return bool(good) and not bad


def parser():
    found = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    actions = found.add_subparsers(dest="action", required=True)
    saving = actions.add_parser("save")
    saving.add_argument("--symbols", required=True)
    saving.add_argument("--apks", required=True)
    saving.add_argument(
        "--flavor", choices=tuple(check_apk_manifest.PACKAGES), required=True
    )
    saving.add_argument("--commit", required=True)
    saving.add_argument("--archive", required=True)
    saving.add_argument("--sdk")
    checking = actions.add_parser("check")
    checking.add_argument("--archive", required=True)
    return found


def main(argv=None):
    if sys.version_info < (3, 11):
        print("FAIL: Python 3.11 or newer is needed", file=sys.stderr)
        return 1
    args = parser().parse_args(argv)
    try:
        if args.action == "check":
            return 0 if check(args.archive) else 1
        target, new = save(args)
    except KeyboardInterrupt:
        print("\nStopped. No entry was written.", file=sys.stderr)
        return 1
    except (Failed, OSError, ValueError, zipfile.BadZipFile,
            subprocess.TimeoutExpired) as error:  # fmt: skip
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    print(f"Kept in {target}" if new else f"Already kept, nothing changed: {target}")
    print("Keep this folder private and back it up.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
