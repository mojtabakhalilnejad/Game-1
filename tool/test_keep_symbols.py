"""Tiny made-up ELF files, 32 and 64 bit, and fake build tools."""

import contextlib
import io
import json
import os
import pathlib
import stat
import struct
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

import keep_symbols

SHA = "0123456789abcdef0123456789abcdef01234567"
ARMV7, ARM64, X64 = "armeabi-v7a", "arm64-v8a", "x86_64"
CODES = {ARMV7: 1007, ARM64: 2007, X64: 4007}
ID_OF = {ARMV7: b"\x11" * 16, ARM64: b"\x22" * 16, X64: b"\x33" * 16}

FAKE_AAPT2 = r"""
import json, sys, zipfile

with zipfile.ZipFile(sys.argv[-1]) as apk:
    meta = json.loads(apk.read("meta.json"))
print("package: name='x' versionCode='%d' versionName='%s' x='y'"
      % (meta["code"], meta["name"]))
"""


def elf(abi, build_id=None, debug=True, extra=b""):
    """An ELF file of this ABI with a build id note; debug adds .debug_info."""
    _, bits, machine = keep_symbols.ABIS[abi]
    value = ID_OF[abi] if build_id is None else build_id
    sections = [(b"", 0, b"")]
    if value:
        note = struct.pack("<III", 4, len(value), 3) + b"GNU\0" + value
        sections.append((b".note.gnu.build-id", 7, note))
    if debug:
        sections.append((b".debug_info", 1, b"lines" + extra))
    sections.append((b".shstrtab", 3, b""))
    names = b"".join(name + b"\0" for name, _, _ in sections)
    sections[-1] = (b".shstrtab", 3, names)

    start = 52 if bits == 1 else 64
    body, headers, name_at = b"", b"", 0
    for name, kind, data in sections:
        offset = start + len(body)
        if bits == 1:
            headers += struct.pack(
                "<10I", name_at, kind, 0, 0, offset, len(data), 0, 0, 1, 0
            )
        else:
            headers += struct.pack(
                "<IIQQQQIIQQ", name_at, kind, 0, 0, offset, len(data), 0, 0, 1, 0
            )
        body += data
        name_at += len(name) + 1
    count = len(sections)
    ident = b"\x7fELF" + bytes([bits, 1, 1]) + bytes(9)
    table = start + len(body)
    if bits == 1:
        head = struct.pack(
            "<HHIIIIIHHHHHH",
            3, machine, 1, 0, 0, table, 0, start, 0, 0, 40, count, count - 1,
        )  # fmt: skip
    else:
        head = struct.pack(
            "<HHIQQQIHHHHHH",
            3, machine, 1, 0, 0, table, 0, start, 0, 0, 64, count, count - 1,
        )  # fmt: skip
    return ident + head + body + headers


class ElfTest(unittest.TestCase):
    def test_reads_the_build_id_of_32_and_64_bit_files(self):
        for abi in (ARMV7, ARM64, X64):
            found, sections = keep_symbols.build_id(elf(abi), abi, "f")
            self.assertEqual(found, ID_OF[abi].hex())
            self.assertIn(".debug_info", sections)

    def test_refuses_what_it_cannot_read(self):
        whole = elf(ARM64)
        for data, abi, reason in (
            (b"not an ELF file", ARM64, "not a little endian ELF"),
            (b"\x7fELF", ARM64, "damaged"),
            (whole[:70], ARM64, "cut off"),
            (whole[:-10], ARM64, "cut off"),
            (elf(ARM64, build_id=b""), ARM64, "no GNU build id"),
            (elf(ARMV7, build_id=b""), ARMV7, "no GNU build id"),
            (whole, ARMV7, "not an ELF file for armeabi-v7a"),
            (whole, X64, "not an ELF file for x86_64"),
        ):
            with (
                self.subTest(reason=reason, abi=abi),
                self.assertRaisesRegex(keep_symbols.Failed, reason),
            ):
                keep_symbols.build_id(data, abi, "f")


class Fakes(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = pathlib.Path(folder.name).resolve()
        tools = self.dir / "sdk/build-tools" / keep_symbols.sign_mock.BUILD_TOOLS
        tools.mkdir(parents=True)
        (tools / "aapt2").write_text(f"#!{sys.executable} -IS\n{FAKE_AAPT2}")
        (tools / "aapt2").chmod(0o755)
        self.symbols, self.apks = self.dir / "symbols", self.dir / "apks"
        self.archive = self.dir / "private/archive"
        self.symbols.mkdir()
        self.apks.mkdir()
        for abi in keep_symbols.ABIS:
            self.symbol_file(abi)
            self.apk(abi)
        patches = [
            mock.patch.dict(os.environ, {"ANDROID_HOME": str(self.dir / "sdk")}),
            mock.patch.object(
                keep_symbols.check_apk_manifest, "check", return_value=[]
            ),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.manifest = keep_symbols.check_apk_manifest.check

    def symbol_file(self, abi, **kwargs):
        path = self.symbols / keep_symbols.symbols_name(abi)
        path.write_bytes(elf(abi, **kwargs))

    def apk(self, abi, library=None, **meta):
        meta = {"code": CODES[abi], "name": "0.1.0", **meta}
        if library is None:
            library = elf(abi, debug=False)
        path = self.apks / keep_symbols.apk_name(abi, "bazaar")
        with zipfile.ZipFile(path, "w") as apk:
            apk.writestr(f"lib/{abi}/libapp.so", library)
            apk.writestr("meta.json", json.dumps(meta))

    def run_tool(self, *argv):
        text = io.StringIO()
        with contextlib.redirect_stdout(text), contextlib.redirect_stderr(text):
            code = keep_symbols.main([str(a) for a in argv])
        return code, text.getvalue()

    def save(self, **replace):
        values = {
            "symbols": self.symbols,
            "apks": self.apks,
            "flavor": "bazaar",
            "commit": SHA,
            "archive": self.archive,
            **replace,
        }
        return self.run_tool(
            "save", *(x for k, v in values.items() for x in (f"--{k}", v))
        )

    def check(self):
        return self.run_tool("check", "--archive", self.archive)

    @property
    def entry(self):
        return self.archive / f"bazaar-0.1.0-7-{SHA}"

    def saved(self):
        code, said = self.save()
        self.assertEqual(code, 0, said)
        return said

    def refused(self, reason, **replace):
        before = self.snapshot()
        code, said = self.save(**replace)
        self.assertEqual(code, 1, said)
        self.assertIn(reason, said)
        # No new or changed entry, and no temporary folder.
        self.assertEqual(self.snapshot(), before)
        return said

    def snapshot(self):
        if not self.archive.exists():
            return {}
        return {
            str(p.relative_to(self.archive)): p.read_bytes() if p.is_file() else None
            for p in self.archive.rglob("*")
        }


class SaveTest(Fakes):
    def test_keeps_the_symbols_with_checksums_and_manifest(self):
        old = os.umask(0o022)
        self.addCleanup(os.umask, old)
        self.saved()
        self.assertEqual(os.umask(0o022), 0o022)
        self.assertEqual(list(self.archive.iterdir()), [self.entry])
        names = sorted(p.name for p in self.entry.iterdir())
        self.assertEqual(
            names,
            [
                "SHA256SUMS",
                "app.android-arm.symbols",
                "app.android-arm64.symbols",
                "app.android-x64.symbols",
                "manifest.json",
            ],
        )
        for folder in (self.archive.parent, self.archive, self.entry):
            self.assertEqual(stat.S_IMODE(folder.stat().st_mode), 0o700, folder)
        for name in names:
            mode = (self.entry / name).stat().st_mode
            self.assertEqual(stat.S_IMODE(mode), 0o600, name)
        manifest = json.loads((self.entry / "manifest.json").read_text())
        self.assertEqual(
            (manifest["flavor"], manifest["commit"], manifest["buildNumber"]),
            ("bazaar", SHA, 7),
        )
        self.assertEqual(manifest["versionName"], "0.1.0")
        self.assertIn("Store signing", manifest["note"])
        for abi, row in manifest["abis"].items():
            self.assertEqual(row["buildId"], ID_OF[abi].hex())
            self.assertEqual(row["versionCode"], CODES[abi])
            apk = self.apks / row["apk"]
            self.assertEqual(row["apkSha256"], keep_symbols.sha256(apk))
        self.assertEqual(sorted(manifest["abis"]), sorted(keep_symbols.ABIS))
        code, said = self.check()
        self.assertEqual(code, 0, said)
        self.assertIn("1 entries OK, 0 bad", said)

    def test_the_same_again_changes_nothing(self):
        self.saved()
        before = self.snapshot()
        stamps = [p.stat().st_mtime_ns for p in sorted(self.entry.iterdir())]
        said = self.saved()
        self.assertIn("Already kept, nothing changed", said)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(
            [p.stat().st_mtime_ns for p in sorted(self.entry.iterdir())], stamps
        )

    def test_an_entry_is_never_overwritten(self):
        self.saved()
        # The same build id with other line numbers: only the bytes differ.
        self.symbol_file(ARM64, extra=b" moved")
        self.refused("already exists with other content")

    def test_a_damaged_entry_is_not_repaired_by_saving_again(self):
        self.saved()
        (self.entry / "app.android-arm.symbols").write_bytes(b"rot")
        self.refused("already exists with other content")

    def test_an_empty_folder_in_the_place_of_an_entry(self):
        self.entry.mkdir(parents=True)
        self.refused("already exists with other content")

    def test_the_build_id_must_be_that_of_libapp(self):
        for abi in keep_symbols.ABIS:
            with self.subTest(abi=abi):
                self.symbol_file(abi, build_id=b"\x99" * 16)
                self.refused("take both artifacts from the same run")
                self.symbol_file(abi)

    def test_symbols_of_another_abi_under_this_name(self):
        path = self.symbols / "app.android-arm64.symbols"
        path.write_bytes(elf(X64))
        self.refused("not an ELF file for arm64-v8a")

    def test_libapp_is_no_symbols_file(self):
        self.symbol_file(ARMV7, debug=False)
        self.refused("no debug information")

    def test_no_build_id_in_libapp(self):
        self.apk(X64, library=elf(X64, build_id=b"", debug=False))
        self.refused("libapp.so: no GNU build id")

    def test_missing_and_extra_abis(self):
        for folder, name, reason in (
            (self.symbols, "app.android-x64.symbols", "missing"),
            (self.apks, "app-armeabi-v7a-bazaar-release.apk", "missing"),
        ):
            with self.subTest(name=name):
                path = folder / name
                data = path.read_bytes()
                path.unlink()
                self.refused(reason)
                path.write_bytes(data)
        for folder, name in (
            (self.symbols, "app.android-ia32.symbols"),
            (self.apks, "app-x86-bazaar-release.apk"),
            (self.apks, "app-arm64-v8a-myket-release.apk"),
        ):
            with self.subTest(name=name):
                (folder / name).write_bytes(b"extra")
                self.refused(f"not expected ['{name}']")
                (folder / name).unlink()

    def test_the_flavor_names_the_apks(self):
        self.refused("app-arm64-v8a-myket-release.apk", flavor="myket")

    def test_the_commit_in_the_manifest_must_be_the_one_given(self):
        # The real commit check, on what aapt2 would print.
        check = keep_symbols.check_apk_manifest
        self.manifest.side_effect = lambda flavor, apk, commit: check.commit_problems(
            [("meta-data", {"=name": check.COMMIT_KEY, "=value": SHA})], commit
        )
        self.refused(f"built from commit {SHA}, not {'f' * 40}", commit="f" * 40)
        self.saved()

    def test_a_short_commit(self):
        self.refused("full 40-character commit", commit=SHA[:7])

    def test_apks_of_two_builds(self):
        self.apk(X64, code=4008)
        self.refused("not of one build")
        self.apk(X64, name="0.2.0")
        self.refused("not of one build")

    def test_a_version_name_that_cannot_name_a_folder(self):
        self.apk(ARMV7, name="../0.1.0")
        self.refused("cannot name a folder")

    def test_an_archive_inside_a_git_folder(self):
        repository = self.dir / "clone"
        (repository / "sub").mkdir(parents=True)
        # A worktree has a file, not a folder.
        (repository / ".git").write_text("gitdir: elsewhere")
        link = self.dir / "link"
        link.symlink_to(repository / "sub")
        for archive in (repository, repository / "sub/archive", link / "archive"):
            with self.subTest(archive=archive):
                code, said = self.save(archive=archive)
                self.assertEqual(code, 1, said)
                self.assertIn("inside a git folder", said)
        self.assertEqual(list((repository / "sub").iterdir()), [])


class CheckTest(Fakes):
    def test_finds_every_kind_of_damage(self):
        self.saved()
        symbols = self.entry / "app.android-arm64.symbols"
        sums = self.entry / "SHA256SUMS"
        manifest = self.entry / "manifest.json"
        for path, damage, reason in (
            (symbols, lambda d: d + b"!", "checksum does not match"),
            (manifest, lambda d: d.replace(b"bazaar", b"myket!"), "checksum does not"),
            (symbols, None, "holds"),
            (sums, None, "holds"),
            (sums, lambda d: b"", "does not list exactly"),
            (sums, lambda d: d.split(b"\n", 1)[1], "does not list exactly"),
            (sums, lambda d: d + b"junk\n", "a bad line"),
            (sums, lambda d: b"\xff", "utf-8"),
            (self.entry / "extra", lambda d: b"x", "holds"),
        ):
            with self.subTest(path=path.name, reason=reason):
                data = path.read_bytes() if path.exists() else None
                if damage:
                    path.write_bytes(damage(data or b""))
                else:
                    path.unlink()
                code, said = self.check()
                self.assertEqual(code, 1, said)
                self.assertIn(reason, said)
                if data is None:
                    path.unlink()
                else:
                    path.write_bytes(data)
        self.assertEqual(self.check()[0], 0)

    def test_one_bad_entry_fails_the_whole_archive(self):
        self.saved()
        (self.archive / "stray.txt").write_text("x")
        (self.archive / ".saving-left").mkdir()
        code, said = self.check()
        self.assertEqual(code, 1, said)
        self.assertIn("1 entries OK, 1 bad", said)

    def test_nothing_to_check_is_not_a_pass(self):
        code, said = self.check()
        self.assertEqual(code, 1, said)
        self.assertIn("no archive folder", said)
        self.archive.mkdir(parents=True)
        code, said = self.check()
        self.assertEqual(code, 1, said)
        self.assertIn("holds no entry", said)


if __name__ == "__main__":
    unittest.main()
