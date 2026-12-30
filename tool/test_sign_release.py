"""Fake build tools for every check of the signing script; the last class uses
the real ones and a throwaway key, where they are (CI)."""

import contextlib
import hashlib
import io
import json
import os
import pathlib
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

import sign_release

# What the fake keytool exports, and its fingerprint.
KEY = "a test certificate"
CERT = hashlib.sha256(KEY.encode()).hexdigest()
SHA = "0123456789abcdef0123456789abcdef01234567"
PACKAGE = "ir.gameone.game_app"
PASSWORD = "throwaway-password-0123"
ARM64, ARMV7 = "arm64-v8a", "armeabi-v7a"

FAKE_APKSIGNER = r'''
import json, pathlib, sys, zipfile

here = pathlib.Path(__file__).parent
config = json.loads((here / "config.json").read_text())
args = sys.argv[1:]
if args[0] == "sign":
    password = sys.stdin.readline().rstrip("\n") if "stdin" in args else None
    with (here / "signed.jsonl").open("a") as file:
        file.write(json.dumps({"args": args, "password": password}) + "\n")
    if config.get("sign_fails"):
        sys.exit("wrong password " + str(password))
    out = args[args.index("--out") + 1]
    with zipfile.ZipFile(args[-1]) as source, zipfile.ZipFile(out, "w") as target:
        for info in source.infolist():
            if info.filename != "META-INF/FAKE.SF":
                extra = b"!" if info.filename == config.get("alter") else b""
                target.writestr(info, source.read(info) + extra)
        target.writestr("META-INF/FAKE.SF", config["cert"] + "\n" + config["dn"])
else:
    with zipfile.ZipFile(args[-1]) as apk:
        cert, dn = apk.read("META-INF/FAKE.SF").decode().split("\n")
    for scheme in ("v2", "v3"):
        print("Verified using %s scheme (x): %s" % (scheme, config.get(scheme, "true")))
    print("Number of signers: " + config.get("signers", "1"))
    print("Signer #1 certificate DN: " + dn)
    print("Signer #1 certificate SHA-256 digest: " + cert)
'''
# The certificate is the file's bytes: "exporting" it needs PASSWORD.
FAKE_KEYTOOL = r'''
import json, os, pathlib, sys

here = pathlib.Path(__file__).parent
config = json.loads((here / "config.json").read_text())
args = sys.argv[1:]
if "-exportcert" in args:
    password = os.environ.get("SIGN_RELEASE_STOREPASS")
    with (here / "keytool.jsonl").open("a") as file:
        file.write(json.dumps({"args": args, "password": password}) + "\n")
    if config.get("export_fails"):
        sys.exit("keystore password was incorrect " + str(password))
    pathlib.Path(args[args.index("-file") + 1]).write_bytes(config["key"].encode())
else:
    print("Owner: " + config["dn"])
'''
FAKE_AAPT2 = r'''
import json, sys, zipfile

with zipfile.ZipFile(sys.argv[-1]) as apk:
    meta = json.loads(apk.read("meta.json"))
print("package: name='%s' versionCode='%d' versionName='%s' x='y'"
      % (meta["package"], meta["code"], meta["name"]))
'''
# Aligned unless config says otherwise; "aligning" copies.
FAKE_ZIPALIGN = r'''
import json, pathlib, shutil, sys

here = pathlib.Path(__file__).parent
config = json.loads((here / "config.json").read_text())
if "-c" in sys.argv:
    name = pathlib.Path(sys.argv[-1]).name
    sys.exit(1 if config.get("unaligned") and not name.startswith("aligned-")
             and pathlib.Path(sys.argv[-1]).parent.name == "in" else 0)
(here / "aligned").write_text("yes")
shutil.copyfile(sys.argv[-2], sys.argv[-1])
'''


class Terminal(io.StringIO):
    def isatty(self):
        return True


class Fakes(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = pathlib.Path(folder.name)
        self.tools = self.dir / "sdk/build-tools" / sign_release.sign_mock.BUILD_TOOLS
        self.tools.mkdir(parents=True)
        for name, text in (
            ("apksigner", FAKE_APKSIGNER),
            ("aapt2", FAKE_AAPT2),
            ("zipalign", FAKE_ZIPALIGN),
            ("keytool", FAKE_KEYTOOL),
        ):
            path = self.tools / name
            path.write_text(f"#!{sys.executable} -IS\n{text}")
            path.chmod(0o755)
        self.configure()
        self.source, self.out = self.dir / "in", self.dir / "release/out"
        self.source.mkdir()
        self.keystore = self.dir / "release.p12"
        self.keystore.write_bytes(b"not a real keystore")
        self.apk(ARM64)
        self.apk(ARMV7)
        self.checks = {}
        patches = [
            mock.patch.dict(os.environ, {"ANDROID_HOME": str(self.dir / "sdk")}),
            mock.patch.object(
                sign_release, "keytool", return_value=str(self.tools / "keytool")
            ),
        ]
        for module in ("check_apk_manifest", "check_apk_billing", "check_apk_native"):
            patches.append(
                mock.patch.object(
                    getattr(sign_release, module), "check", return_value=[]
                )
            )
        for patch in patches:
            self.checks[getattr(patch, "attribute", "env")] = patch.start()
            self.addCleanup(patch.stop)
        self.manifest = sign_release.check_apk_manifest.check

    def configure(self, **changes):
        config = {"cert": CERT, "dn": "CN=Test Studio", "key": KEY}
        (self.tools / "config.json").write_text(json.dumps({**config, **changes}))

    def path(self, abi):
        return self.source / sign_release.apk_name(abi, "bazaar")

    def apk(self, abi, library_abi=None, **meta):
        code = {ARMV7: 1007, ARM64: 2007}[abi]
        meta = {"package": PACKAGE, "code": code, "name": "0.1.0", **meta}
        with zipfile.ZipFile(self.path(abi), "w") as apk:
            apk.writestr(f"lib/{library_abi or abi}/libapp.so", b"\0")
            apk.writestr("meta.json", json.dumps(meta))

    def digest(self, abi):
        return hashlib.sha256(self.path(abi).read_bytes()).hexdigest()

    def main(self, *extra, stdin=PASSWORD + "\n", options=None, **replace):
        values = {
            "--in": self.source,
            "--out": self.out,
            "--keystore": self.keystore,
            "--commit": SHA,
            "--package": PACKAGE,
            "--sha256-arm64": self.digest(ARM64),
            "--sha256-armv7": self.digest(ARMV7),
            "--cert-sha256": CERT,
        }
        values.update({"--" + k.replace("_", "-"): v for k, v in replace.items()})
        argv = [str(x) for k, v in values.items() if v is not None for x in (k, v)]
        argv += ["--password-stdin"] if options is None else options
        text = io.StringIO()
        with (
            contextlib.redirect_stdout(text),
            contextlib.redirect_stderr(text),
            mock.patch.object(
                sys,
                "stdin",
                io.StringIO(stdin) if isinstance(stdin, str) else stdin,
            ),
        ):
            code = sign_release.main([*argv, *extra])
        return code, text.getvalue()

    def refused(self, reason, *extra, **kwargs):
        code, said = self.main(*extra, **kwargs)
        self.assertEqual(code, 1, said)
        self.assertIn(reason, said)
        self.assertFalse(self.out.exists())
        # No temporary folder is left behind.
        if self.out.parent.exists():
            self.assertEqual(list(self.out.parent.iterdir()), [])
        return said

    def keytool_calls(self):
        return self.calls("keytool.jsonl")

    def calls(self, log="signed.jsonl"):
        path = self.tools / log
        if not path.exists():
            return []
        return [json.loads(x) for x in path.read_text().splitlines()]


class SignReleaseTest(Fakes):
    def test_signs_both_and_reports_without_the_password(self):
        (self.source / "app-x86_64-bazaar-release.apk").write_bytes(b"ignored")
        code, said = self.main()
        self.assertEqual(code, 0, said)
        self.assertEqual(
            sorted(p.name for p in self.out.iterdir()),
            [
                "app-arm64-v8a-bazaar-release.apk",
                "app-armeabi-v7a-bazaar-release.apk",
                "release-checksums.txt",
            ],
        )
        table = (self.out / "release-checksums.txt").read_text()
        self.assertIn(f"Certificate SHA-256: {CERT}", table)
        for abi in (ARM64, ARMV7):
            out = self.out / sign_release.apk_name(abi, "bazaar")
            self.assertIn(self.digest(abi), table)
            self.assertIn(hashlib.sha256(out.read_bytes()).hexdigest(), table)
        (asked,) = self.keytool_calls()
        for call in [asked, *self.calls()]:
            self.assertEqual(call["password"], PASSWORD)
            self.assertNotIn(PASSWORD, " ".join(call["args"]))
        self.assertNotIn(PASSWORD, said + table)
        self.assertEqual(list(self.out.parent.iterdir()), [self.out])

    def test_apksigner_asks_for_itself_on_a_terminal(self):
        terminal = Terminal()
        real = subprocess.run
        seen = []

        def run(command, **kwargs):
            if "sign" in command:
                seen.append((command, kwargs))
            return real(command, **kwargs)

        with (
            mock.patch.object(sign_release.subprocess, "run", run),
            mock.patch.object(sys, "stdin", terminal),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            sign_release.sign(
                sign_release.parser().parse_args(
                    ["--in", str(self.source), "--out", str(self.out),
                     "--keystore", str(self.keystore), "--commit", SHA,
                     "--package", PACKAGE, "--cert-sha256", CERT,
                     "--sha256-arm64", self.digest(ARM64),
                     "--sha256-armv7", self.digest(ARMV7)]
                )  # fmt: skip
            )
        self.assertEqual(len(seen), 2)
        for command, kwargs in seen:
            self.assertEqual(kwargs, {})
            self.assertFalse([a for a in command if a.startswith("--ks-pass")])
        # keytool asks for itself too.
        (asked,) = self.keytool_calls()
        self.assertIsNone(asked["password"])
        self.assertNotIn("-storepass:env", asked["args"])

    def test_no_terminal_without_the_stdin_option(self):
        self.refused("no terminal", options=[])

    def test_stdin_option_on_a_terminal_would_show_the_password(self):
        self.refused("would show what you type", stdin=Terminal())

    def test_the_commit_inside_the_apks_must_be_the_one_given(self):
        # The real manifest check, on what aapt2 would print of each APK.
        sign_release.check_apk_manifest.check.side_effect = (
            lambda flavor, apk, commit: sign_release.check_apk_manifest.commit_problems(
                [("meta-data", {
                    "=name": sign_release.check_apk_manifest.COMMIT_KEY, "=value": SHA,
                })],
                commit,
            )
        )  # fmt: skip
        # Checksums are right; only the commit is not.
        self.refused(f"built from commit {SHA}, not {'f' * 40}", commit="f" * 40)
        # Nothing touched the keystore.
        self.assertEqual(self.keytool_calls(), [])
        self.assertEqual(self.calls(), [])
        code, said = self.main()
        self.assertEqual(code, 0, said)
        self.assertIn(f"Commit (read from both APKs): {SHA}", said)

    def test_the_certificate_is_checked_before_signing(self):
        for reason, config in (
            ("expected " + CERT, {"key": "another key"}),
            ("debug key", {"dn": "C=US, O=Android, CN=Android Debug"}),
            ("could not read the key", {"export_fails": True}),
        ):
            self.configure(**config)
            self.assertNotIn(PASSWORD, self.refused(reason))
        mock_cert = hashlib.sha256(b"the mock key").hexdigest()
        self.configure(key="the mock key")
        with mock.patch.object(sign_release, "MOCK_CERT", mock_cert):
            self.refused("MOCK key")
        self.assertEqual(self.calls(), [])

    def test_the_certificate_is_required(self):
        with self.assertRaises(SystemExit):
            self.main(cert_sha256=None)
        self.assertEqual(self.calls(), [])

    def test_certificate_as_keytool_prints_it(self):
        colons = ":".join([CERT[i : i + 2].upper() for i in range(0, 64, 2)])
        self.assertEqual(self.main(cert_sha256=colons)[0], 0)

    def test_checksum_file_as_copied_from_a_ci_log(self):
        sums = self.dir / "sums.txt"
        sums.write_text(
            "".join(
                f"2026-12-30T10:00:00.0000000Z {self.digest(abi)}  "
                f"app/build/app/outputs/flutter-apk/{self.path(abi).name}\r\n"
                for abi in (ARM64, ARMV7)
            )
        )
        options = {"checksums": sums, "sha256_arm64": None, "sha256_armv7": None}
        code, said = self.main(**options)
        self.assertEqual(code, 0, said)

    def test_checksum_problems(self):
        self.refused("not the one you gave", sha256_arm64="0" * 64)
        self.refused("both --sha256-arm64", sha256_arm64=None)
        sums = self.dir / "sums.txt"
        sums.write_text(f"{self.digest(ARM64)}  {self.path(ARM64).name}\n")
        none = {"sha256_arm64": None, "sha256_armv7": None}
        self.refused("no checksum for app-armeabi", checksums=sums, **none)
        sums.write_text(sums.read_text() + f"{'0' * 64}  {self.path(ARM64).name}\n")
        self.refused("two different checksums", checksums=sums, **none)
        self.assertEqual(self.calls(), [])

    def test_wrong_inputs_are_never_signed(self):
        for reason, meta in (
            ("package", {"package": PACKAGE + ".mock"}),
            ("package", {"package": "ir.other.game"}),
            ("versionName differs", {"name": "0.2.0"}),
            ("plus 1000", {"code": 2008}),
            ("plus 1000", {"code": 7}),
        ):
            self.apk(ARM64, **meta)
            self.refused(reason)
        self.apk(ARM64, library_abi="x86_64")
        self.refused("native libraries for")
        self.apk(ARM64)
        self.refused("40-character", commit=SHA[:7])
        self.refused("mock package", package=PACKAGE + ".mock")
        # The private test build: refused by name, and by its manifest package.
        private = PACKAGE + ".mock.privatetest"
        self.refused("mock package", package=private)
        self.apk(ARM64, package=private)
        self.refused("package " + private)
        self.apk(ARM64)
        self.path(ARMV7).unlink()
        self.digest = lambda abi: "0" * 64 if abi == ARMV7 else Fakes.digest(self, abi)
        self.refused("no app-armeabi-v7a")
        self.assertEqual(self.calls(), [])

    def test_every_existing_check_stops_it(self):
        for module, problem in (
            ("check_apk_manifest", "<application> sets debuggable"),
            ("check_apk_billing", "contains a store SDK"),
            ("check_apk_native", "LOAD segment aligned to 4096"),
        ):
            check = getattr(sign_release, module).check
            check.return_value = [problem]
            self.refused(problem)
            check.return_value = []
        self.assertEqual(self.calls(), [])

    def test_bad_output_is_thrown_away(self):
        for reason, config in (
            ("debug key", {"dn": "C=US, O=Android, CN=Android Debug"}),
            ("MOCK key", {"cert": sign_release.MOCK_CERT}),
            ("expected " + CERT, {"cert": "cd" * 32}),
            ("no v2", {"v2": "false"}),
            ("no v3", {"v3": "false"}),
            ("exactly one signer", {"signers": "2"}),
            ("contents differ", {"alter": "meta.json"}),
        ):
            self.configure(**config)
            self.refused(reason)

    def test_the_mock_certificate_is_refused_as_expected_value(self):
        self.refused("MOCK certificate", cert_sha256=sign_release.MOCK_CERT)

    def test_a_wrong_password_is_not_shown(self):
        self.configure(sign_fails=True)
        said = self.refused("could not sign")
        self.assertIn("***", said)
        self.assertNotIn(PASSWORD, said)
        self.refused("no password", stdin="\n")

    def test_aligns_only_when_needed(self):
        self.assertEqual(self.main()[0], 0)
        self.assertFalse((self.tools / "aligned").exists())
        self.configure(unaligned=True)
        code, said = self.main(out=self.dir / "release/second")
        self.assertEqual(code, 0, said)
        self.assertTrue((self.tools / "aligned").exists())

    def test_nothing_is_overwritten(self):
        self.assertEqual(self.main()[0], 0)
        before = {p.name: p.read_bytes() for p in self.out.iterdir()}
        code, said = self.main()
        self.assertEqual(code, 1)
        self.assertIn("nothing is overwritten", said)
        self.assertEqual({p.name: p.read_bytes() for p in self.out.iterdir()}, before)

    def test_keystore_missing_or_in_a_git_folder(self):
        self.refused("no keystore", keystore=self.dir / "none.p12")
        (self.dir / ".git").mkdir()
        self.refused("inside a git folder")


# A dex header with no strings: passes the billing check.
EMPTY_DEX = b"dex\n035\0".ljust(0x70, b"\0")


def elf(wide):
    """The smallest ELF with one LOAD segment aligned to 16 KB."""
    data = bytearray(160)
    data[:6] = b"\x7fELF" + bytes([2 if wide else 1, 1])
    if wide:
        struct.pack_into("<Q", data, 0x20, 64)
        struct.pack_into("<HH", data, 0x36, 56, 1)
        struct.pack_into("<I", data, 64, 1)
        struct.pack_into("<Q", data, 64 + 0x30, 16384)
    else:
        struct.pack_into("<I", data, 0x1C, 52)
        struct.pack_into("<HH", data, 0x2A, 32, 1)
        struct.pack_into("<I", data, 52, 1)
        struct.pack_into("<I", data, 52 + 0x1C, 16384)
    return bytes(data)


BUILD_TOOLS_DIR = pathlib.Path(os.environ.get("ANDROID_HOME", "/nonexistent")) / (
    f"build-tools/{sign_release.sign_mock.BUILD_TOOLS}"
)
PLATFORM = BUILD_TOOLS_DIR.parent.parent / "platforms/android-36/android.jar"


@unittest.skipUnless(
    all((BUILD_TOOLS_DIR / n).is_file() for n in ("apksigner", "aapt2", "zipalign"))
    and PLATFORM.is_file(),
    "needs the Android build tools and platform",
)
class RealToolsTest(unittest.TestCase):
    def test_a_throwaway_key_signs_and_a_second_run_matches_it(self):
        with tempfile.TemporaryDirectory() as temporary:
            top = pathlib.Path(temporary)
            keystore, source = top / "throwaway.p12", top / "in"
            source.mkdir()
            subprocess.run(
                ["keytool", "-genkeypair", "-keystore", str(keystore),
                 "-storetype", "PKCS12", "-storepass", PASSWORD, "-alias", "release",
                 "-keyalg", "RSA", "-keysize", "4096", "-validity", "2",
                 "-dname", "CN=throwaway test only"],
                check=True, capture_output=True,
            )  # fmt: skip
            digests = {}
            for abi, code in ((ARMV7, 1007), (ARM64, 2007)):
                manifest = top / "AndroidManifest.xml"
                manifest.write_text(
                    '<manifest xmlns:android="http://schemas.android.com/apk/res/'
                    f'android" package="{PACKAGE}" android:versionCode="{code}" '
                    'android:versionName="0.1.0"><uses-sdk android:minSdkVersion="24" '
                    'android:targetSdkVersion="36"/>'
                    '<application android:hasCode="false"><meta-data '
                    f'android:name="{sign_release.check_apk_manifest.COMMIT_KEY}" '
                    f'android:value="{SHA}"/><meta-data '
                    f'android:name="{sign_release.check_apk_manifest.FLAVOR_KEY}" '
                    'android:value="bazaar"/></application></manifest>'
                )
                apk = source / sign_release.apk_name(abi, "bazaar")
                subprocess.run(
                    [str(BUILD_TOOLS_DIR / "aapt2"), "link", "-o", str(apk),
                     "--manifest", str(manifest), "-I", str(PLATFORM)],
                    check=True, capture_output=True,
                )  # fmt: skip
                with zipfile.ZipFile(apk, "a", zipfile.ZIP_DEFLATED) as archive:
                    archive.writestr("classes.dex", EMPTY_DEX)
                    archive.writestr(f"lib/{abi}/libapp.so", elf(abi == ARM64))
                digests[abi] = hashlib.sha256(apk.read_bytes()).hexdigest()

            exported = top / "certificate.der"
            subprocess.run(
                ["keytool", "-exportcert", "-keystore", str(keystore),
                 "-storepass", PASSWORD, "-alias", "release", "-file", str(exported)],
                check=True, capture_output=True,
            )  # fmt: skip
            certificate = hashlib.sha256(exported.read_bytes()).hexdigest()

            def run(out, certificate, commit=SHA):
                return subprocess.run(
                    [sys.executable, str(pathlib.Path(sign_release.__file__)),
                     "--in", str(source), "--out", str(out),
                     "--keystore", str(keystore), "--commit", commit,
                     "--package", PACKAGE, "--password-stdin",
                     "--sha256-arm64", digests[ARM64],
                     "--sha256-armv7", digests[ARMV7], "--cert-sha256", certificate],
                    input=PASSWORD + "\n", capture_output=True, text=True,
                )  # fmt: skip

            first = run(top / "first", certificate)
            said = first.stdout + first.stderr
            self.assertEqual(first.returncode, 0, said)
            self.assertNotIn(PASSWORD, said)
            self.assertIn(f"Certificate SHA-256: {certificate}", said)
            for name, other in (
                ("wrong-key", run(top / "wrong-key", CERT)),
                ("wrong-commit", run(top / "wrong-commit", certificate, "f" * 40)),
            ):
                self.assertEqual(other.returncode, 1, other.stdout + other.stderr)
                self.assertFalse((top / name).exists())


if __name__ == "__main__":
    unittest.main()
