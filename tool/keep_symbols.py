#!/usr/bin/env python3
"""Keeps the Dart debug symbols of one published build in a private folder, on
the owner's own computer (docs/release-signing.md). Never run in CI.

Usage: keep_symbols.py save --symbols ZIP --apks ZIP --flavor {bazaar|myket|mock}
                            --commit SHA --run-id NUMBER
                            --symbols-digest SHA256 --apks-digest SHA256
                            --archive DIR [--sdk DIR]
       keep_symbols.py check --archive DIR

save: --symbols is the downloaded ZIP of the artifact symbols-<flavor>-<commit>
and --apks that of apk-<flavor>-<commit> of the same CI run. --run-id is that
run's id and the two digests are those its page shows for the two artifacts
("sha256:..."). A ZIP with another digest is refused. Both ZIPs must hold exactly
the files of all three ABIs; they are unpacked into a temporary folder. The
build commit in the manifest of every APK must be --commit, and
each symbols file must carry the GNU build id of lib/<abi>/libapp.so in its
APK. The result is
<archive>/<flavor>-<versionName>-<build number>-<commit>/ with the symbol files,
manifest.json (with the run id and the two ZIP digests) and SHA256SUMS. An entry
is never overwritten: saving the same ZIPs again changes nothing, anything else
is refused.

The tool does not contact GitHub. The run id is recorded as the owner typed it
and is not verified. A matching digest shows that a ZIP is the file with the
digest typed; that this is the artifact of that run is only as sure as the owner
copying it from the run's page.

check: reads every entry of the archive again and compares the checksums.

The build id says that symbols and APK have the same machine code. It does not
say that they come from the same source: a change of comments or blank lines
moves line numbers and leaves libapp.so as it was. So take both artifacts from
one run.

The owner's store signing changes an APK's SHA-256, not the build id, so the
entry also fits the signed APKs. The SHA-256 kept is that of the CI APK.

The archive must be outside every git folder; keep it private and back it up.
The archive, an entry or its files may not be symlinks. Except on Windows they
must also belong to this user, with no access for group or others.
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
import stat
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib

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
# Far above what CI makes (an APK may have 20 MB).
MAX_ZIP_BYTES = 300_000_000
MAX_MEMBER_BYTES = 100_000_000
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


def unsafe(path):
    """Why path is a symlink or, except on Windows, not private to this user;
    None if it is neither."""
    info = os.lstat(path)
    if stat.S_ISLNK(info.st_mode):
        return f"{path} is a symlink: use the real folder or file"
    if os.name == "nt":
        return None
    if info.st_uid != os.geteuid():
        return f"{path} belongs to another user: use a copy of your own"
    if info.st_mode & 0o077:
        mode = "700" if stat.S_ISDIR(info.st_mode) else "600"
        return f"group or others can access {path}: run chmod {mode} on it"
    return None


def entry_unsafe(entry):
    """Why an entry or one of its files cannot be trusted, or None."""
    problem = unsafe(entry)
    if problem:
        return problem
    if not entry.is_dir():
        return "not an entry folder"
    for path in sorted(entry.iterdir()):
        mode = os.lstat(path).st_mode
        if not (stat.S_ISREG(mode) or stat.S_ISLNK(mode)):
            return f"{path} is not a regular file"
        problem = unsafe(path)
        if problem:
            return problem
    return None


def check_archive_place(path):
    """The resolved path of the archive, which may not exist yet."""
    given = pathlib.Path(path)
    if given.is_symlink():
        raise Failed(f"{given} is a symlink: give the real folder")
    path = given.resolve()
    if any((folder / ".git").exists() for folder in (path, *path.parents)):
        raise Failed("the archive is inside a git folder: choose a folder outside it")
    if path.is_dir() and (problem := unsafe(path)):
        raise Failed(problem)
    return path


def digest(text, option):
    """The 64 hex digits of a digest as GitHub shows it."""
    found = re.fullmatch(r"(?:sha256:)?([0-9a-f]{64})", text.strip().lower())
    if not found:
        raise Failed(f"{option} is the sha256: digest (64 hex digits) of the artifact")
    return found[1]


def unpack(source, wanted, expected, folder, option):
    """Writes exactly the expected files of the ZIP source into folder, if the
    SHA-256 of the ZIP is wanted."""
    source = pathlib.Path(source)
    if not source.is_file():
        raise Failed(f"{option}: {source} is not the downloaded ZIP file")
    if source.stat().st_size > MAX_ZIP_BYTES:
        raise Failed(f"{option}: {source} is too big")
    # A copy, so that what was hashed is what is unpacked.
    copy = folder.with_name(folder.name + ".zip")
    shutil.copyfile(source, copy)
    if sha256(copy) != wanted:
        raise Failed(
            f"{option}: {source} does not have the digest given with {option}-digest. "
            "Copy it from the run's page, and download the ZIP again"
        )
    folder.mkdir()
    try:
        with zipfile.ZipFile(copy) as archive:
            members = archive.infolist()
            names = sorted(m.orig_filename for m in members)
            if names != sorted(expected):
                missing = sorted(set(expected) - set(names))
                extra = sorted(set(names) - set(expected))
                twice = sorted({n for n in names if names.count(n) > 1})
                raise Failed(
                    f"{option}: missing {missing or 'none'}, not expected "
                    f"{extra or 'none'}, twice {twice or 'none'}"
                )
            for member in members:
                if member.file_size > MAX_MEMBER_BYTES:
                    raise Failed(f"{option}: {member.filename} is too big")
                # Encrypted, or a method that can unpack without a bound.
                if member.flag_bits & 1 or member.compress_type not in (0, 8):
                    raise Failed(f"{option}: {member.filename} is not plain deflate")
                with (
                    archive.open(member) as data,
                    open(folder / member.filename, "xb") as file,
                ):
                    shutil.copyfileobj(data, file)
    except (zipfile.BadZipFile, zlib.error, EOFError) as error:
        raise Failed(f"{option}: {source} is a damaged ZIP file: {error}") from None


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
    symbols_in, apks_in = folder / "symbols", folder / "apks"
    unpack(
        args.symbols,
        args.symbols_digest,
        [symbols_name(a) for a in ABIS],
        symbols_in,
        "--symbols",
    )
    unpack(
        args.apks,
        args.apks_digest,
        [apk_name(a, args.flavor) for a in ABIS],
        apks_in,
        "--apks",
    )
    abis, builds = {}, set()
    for abi in ABIS:
        symbols = entry / symbols_name(abi)
        shutil.copyfile(symbols_in / symbols.name, symbols)
        apk = apks_in / apk_name(abi, args.flavor)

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
        # As the owner copied them from the run's page; see the docstring.
        "runId": args.run_id,
        "artifactZipSha256": {
            "symbols": args.symbols_digest,
            "apks": args.apks_digest,
        },
        "note": NOTE,
        "abis": abis,
    }
    (entry / MANIFEST).write_bytes((json.dumps(manifest, indent=2) + "\n").encode())
    lines = [f"{sha256(p)}  {p.name}\n" for p in sorted(entry.iterdir())]
    (entry / SUMS).write_bytes("".join(lines).encode())
    return f"{args.flavor}-{version}-{number}-{args.commit}"


def same(old, new):
    """Whether the entry old, already found safe, holds exactly the files of
    the folder new."""
    names = sorted(p.name for p in new.iterdir())
    return sorted(p.name for p in old.iterdir()) == names and all(
        sha256(old / n) == sha256(new / n) for n in names
    )


def save(args):
    """(the entry's folder, whether it is new), or raises and changes no entry."""
    if args.sdk:
        os.environ["ANDROID_HOME"] = args.sdk
    args.commit = args.commit.strip().lower()
    if not re.fullmatch(r"[0-9a-f]{40}", args.commit):
        raise Failed("--commit is the full 40-character commit of the CI run")
    args.run_id = args.run_id.strip()
    if not re.fullmatch(r"[1-9][0-9]*", args.run_id):
        raise Failed("--run-id is the number in the address of the run's page")
    args.symbols_digest = digest(args.symbols_digest, "--symbols-digest")
    args.apks_digest = digest(args.apks_digest, "--apks-digest")
    sign_mock.build_tool("aapt2")
    archive = check_archive_place(args.archive)
    # Folders 0700 and files 0600.
    old_mask = os.umask(0o077)
    try:
        archive.mkdir(parents=True, exist_ok=True)
        if problem := unsafe(archive):
            raise Failed(problem)
        with tempfile.TemporaryDirectory(prefix=".saving-", dir=archive) as folder:
            folder = pathlib.Path(folder)
            entry = folder / "entry"
            entry.mkdir()
            target = archive / collect(args, folder, entry)
            if os.path.lexists(target):
                if problem := entry_unsafe(target):
                    raise Failed(f"{target} already exists: {problem}")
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
    if not (entry.is_symlink() or entry.is_dir()):
        return "not an entry folder"
    if problem := unsafe(entry):
        return problem
    if not entry.is_dir():
        return "not an entry folder"
    expected = sorted([MANIFEST, *map(symbols_name, ABIS)])
    files = sorted(p.name for p in entry.iterdir())
    if files != sorted([*expected, SUMS]):
        return f"holds {files}, not {sorted([*expected, SUMS])}"
    # Before anything is read: a link or a pipe could be anything.
    if problem := entry_unsafe(entry):
        return problem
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
    if not (archive.is_symlink() or archive.is_dir()):
        raise Failed(f"no archive folder {archive}")
    if problem := unsafe(archive):
        raise Failed(problem)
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
    saving.add_argument("--run-id", required=True)
    saving.add_argument("--symbols-digest", required=True)
    saving.add_argument("--apks-digest", required=True)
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
