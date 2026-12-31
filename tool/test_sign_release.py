"""Fake build tools for every check of the signing script; the last class uses
the real ones and a throwaway key, where they are (CI)."""

import contextlib
import gzip
import hashlib
import io
import json
import os
import pathlib
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import urllib.parse
import warnings
import zipfile
import zlib
from unittest import mock

import check_apk_ads
import sign_release
from test_check_apk_billing import make_dex

# The check itself, for the tests that do not replace it.
ADS_CHECK = check_apk_ads.check
# Invented ad ids of a private folder.
AD_IDS = ("11111111-2222-3333-4444-555555555555", "66666666-7777-8888-9999-000000000000")


def ads_dex(ids):
    """A dex with the ad SDK and the id string of [ids]."""
    return make_dex([check_apk_ads.SDK_CLASS], [check_apk_ads.packed(ids)])


def ads_file(ids=AD_IDS, store="bazaar"):
    return f"{store}.app={ids[0]}\n{store}.rewarded={ids[1]}\n".encode()


# What the fake keytool exports, and its fingerprint.
KEY = "a test certificate"
CERT = hashlib.sha256(KEY.encode()).hexdigest()
SHA = "0123456789abcdef0123456789abcdef01234567"
PACKAGE = "ir.baazistudio.lastvisit"
PASSWORD = "throwaway-password-0123"
ARM64, ARMV7 = "arm64-v8a", "armeabi-v7a"

# A made-up case: its APK package, its folder under scenarios/ and its files.
CASE, FOLDER = "case_made_up", "made-up"
PACKAGES = "assets/flutter_assets/packages/"
FILES = {
    "case.json": b'{"case": {"id": "made-up", "version": "1.2.0"}}',
    "locales/fa.json": b'{"title": "made up"}',
    "assets/images/a picture.webp": b"not really a picture",
}
SECOND = {"case.json": b'{"case": {"id": "two", "version": "0.1.0"}}'}
ACCESS = f"{PACKAGES}bundled_cases/access.json"
OPEN = b'{"access_version": 1, "locked": {}}\n'
# What a private build locks: every case but case 1.
LOCKED = b'{"access_version": 1, "locked": {"invented-two": "rewarded_ad"}}\n'


def make_ads(top, real=""):
    ads = top / "app/lib/access/ads.dart"
    ads.parent.mkdir(parents=True, exist_ok=True)
    ads.write_text(f"const Set<String> realAdFlavors = {{{real}}};\n")


def make_bundle(top, *packages, access=OPEN):
    """packages/bundled_cases under [top], listing [packages], and an ads.dart
    with no real provider."""
    make_ads(top)
    folder = top / "packages/bundled_cases"
    folder.mkdir(parents=True, exist_ok=True)
    listed = "".join(f"  {p}:\n    path: ../../scenarios/x\n" for p in packages)
    (folder / "pubspec.yaml").write_text(
        f"name: bundled_cases\ndependencies:\n{listed}flutter:\n  assets:\n"
        "    - access.json\n"
    )
    (folder / "access.json").write_bytes(access)


def in_apk(files, package=CASE):
    """APK entry -> bytes, percent-encoded as Flutter writes them."""
    return {
        f"{PACKAGES}{package}/{urllib.parse.quote(path)}": data
        for path, data in files.items()
    }


def set_bytes(case, version, visited=()):
    """A save set as bin/save_set.dart writes one, with a single save."""
    save = json.dumps(
        {
            "case_id": case,
            "case_version": version,
            "state": {"case_version": version, "visited": list(visited)},
        },
        separators=(",", ":"),
    ).encode()
    line = b'start\t%s,"crc32":"%08x"}\n' % (save[:-1], zlib.crc32(save))
    return gzip.compress(line, mtime=0)


def record(version="1.2.0", files=FILES, case="made-up"):
    digests = {p: hashlib.sha256(d).hexdigest() for p, d in files.items()}
    return {
        "version": version,
        "fingerprint": sign_release.published.fingerprint(digests),
        "files": digests,
        "ids": {"case": [case]},
        "saves": hashlib.sha256(set_bytes(case, version)).hexdigest(),
    }


def make_set(top, folder, version, data):
    path = top / "saves" / folder / f"{version}.saves.gz"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def make_case(scenarios, *records, folder=FOLDER, package=CASE):
    """A case folder with a pubspec.yaml and a register, and no content: only
    what is in the APK counts. records None: no register. The save set of each
    record goes to saves/ beside [scenarios]."""
    path = scenarios / folder
    path.mkdir(parents=True, exist_ok=True)
    (path / "pubspec.yaml").write_text(f"name: {package}\n")
    if records != (None,):
        register = {"format": 1, "versions": list(records)}
        (path / "published.json").write_text(json.dumps(register))
        for r in records:
            data = set_bytes(r["ids"]["case"][0], r["version"])
            make_set(scenarios.parent, folder, r["version"], data)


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
        self.scenarios = self.dir / "scenarios"
        make_case(self.scenarios, record())
        make_bundle(self.dir, CASE)
        self.apk(ARM64)
        self.apk(ARMV7)
        self.checks = {}
        patches = [
            mock.patch.dict(os.environ, {"ANDROID_HOME": str(self.dir / "sdk")}),
            mock.patch.object(sign_release, "SCENARIOS", self.scenarios),
            mock.patch.object(
                sign_release, "keytool", return_value=str(self.tools / "keytool")
            ),
        ]
        patches.append(
            mock.patch.object(sign_release.check_apk_stand_in, "markers", return_value={})
        )
        for module in ("check_apk_manifest", "check_apk_billing", "check_apk_native",
                       "check_apk_ads", "check_apk_stand_in"):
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

    def apk(self, abi, library_abi=None, assets=None, **meta):
        """assets: APK entry -> bytes, or a list of pairs to repeat an entry."""
        code = {ARMV7: 1007, ARM64: 2007}[abi]
        meta = {"package": PACKAGE, "code": code, "name": "0.1.0", **meta}
        with zipfile.ZipFile(self.path(abi), "w") as apk:
            apk.writestr(f"lib/{library_abi or abi}/libapp.so", b"\0")
            apk.writestr("meta.json", json.dumps(meta))
            if assets is None:
                assets = {**in_apk(FILES), ACCESS: OPEN}
            pairs = assets.items() if isinstance(assets, dict) else assets
            with warnings.catch_warnings():
                warnings.filterwarnings("ignore", "Duplicate name")
                for name, data in pairs:
                    apk.writestr(name, data)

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
        # The test build of the ad SDK: refused by name, whatever it holds.
        self.refused("an .adtest one", package=PACKAGE + ".adtest")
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

    def test_only_the_store_id_is_signed(self):
        # The placeholder the app had, on the command line and in both APKs.
        old = "ir.gameone.game_app"
        for abi in (ARM64, ARMV7):
            self.apk(abi, package=old)
        self.refused("not the application id of bazaar", package=old)
        self.refused("not the application id of bazaar", package="ir.other.game")
        self.refused(f"package {old}, not {PACKAGE}")
        self.assertEqual(self.keytool_calls(), [])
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


class PublicationTest(Fakes):
    """The register (scenarios/<case>/published.json) of every case in the APK."""

    def never_signed(self, reason):
        """Refused with [reason] before the password is read or anything signed."""
        stdin = io.StringIO(PASSWORD + "\n")
        said = self.refused(reason, stdin=stdin)
        self.assertEqual(stdin.tell(), 0)
        self.assertEqual(self.keytool_calls(), [])
        self.assertEqual(self.calls(), [])
        return said

    def both(self, assets, access=OPEN):
        """[assets] and access.json (None: without it) in both APKs."""
        if access is not None:
            assets = dict(assets) if isinstance(assets, dict) else list(assets)
            if isinstance(assets, dict):
                assets.setdefault(ACCESS, access)
            else:
                assets.append((ACCESS, access))
        for abi in (ARMV7, ARM64):
            self.apk(abi, assets=assets)

    def signs(self):
        code, said = self.main()
        self.assertEqual(code, 0, said)

    def test_the_scripts_own_copy_of_the_repository(self):
        with mock.patch.object(
            sign_release, "SCENARIOS", sign_release.published.SCENARIOS
        ):
            folders = sign_release.case_folders()
        top = pathlib.Path(sign_release.__file__).resolve().parents[1]
        self.assertEqual(
            folders["case_nilan_folio"], top / "scenarios" / "nilan-folio"
        )

    def test_needs_no_third_party_package(self):
        # -S: no site-packages, as on the owner's computer.
        tool = pathlib.Path(sign_release.__file__).resolve().parent
        done = subprocess.run(
            [sys.executable, "-I", "-S", "-B", "-c",
             "import sys; sys.path.insert(0, sys.argv[1]); import sign_release",
             str(tool)],
            capture_output=True, text=True,
        )  # fmt: skip
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_the_last_of_several_records_and_several_cases(self):
        make_case(self.scenarios, record("1.0.0", {"case.json": b"old"}), record())
        self.second_case()
        make_bundle(self.dir, CASE, "case_two")
        self.both({**in_apk(FILES), **in_apk(SECOND, "case_two")})
        self.signs()

    def second_case(self):
        make_case(
            self.scenarios, record("0.1.0", SECOND, "two"), folder="two", package="case_two"
        )

    def test_not_recorded(self):
        for records in ((), (None,)):
            shutil.rmtree(self.scenarios)
            make_case(self.scenarios, *records)
            said = self.never_signed(
                "case made-up, version 1.2.0 is not recorded as published: record it, "
                "merge, then build again"
            )
            self.assertIn("app-armeabi-v7a-bazaar-release.apk", said)

    def test_broken_register(self):
        register = self.scenarios / FOLDER / "published.json"
        good = register.read_text()
        wrong = record()
        wrong["fingerprint"] = "0" * 64
        for reason, text in (
            ("not readable JSON", "{"),
            ("must hold exactly", "{}"),
            ("appears 2 times", good.replace('"format": 1', '"format": 1, "format": 1')),
            ("fingerprint does not match",
             json.dumps({"format": 1, "versions": [wrong]})),
            ("recorded twice",
             json.dumps({"format": 1, "versions": [record(), record()]})),
        ):  # fmt: skip
            register.write_text(text)
            said = self.never_signed(reason)
            self.assertIn("case made-up, version 1.2.0: published.json", said)
        register.unlink()
        register.mkdir()
        self.never_signed("published.json is not a regular file")

    def test_last_record_is_older_than_the_apk(self):
        make_case(self.scenarios, record("1.1.9"))
        self.never_signed(
            "version 1.2.0: the last record is version 1.1.9; record 1.2.0, merge"
        )

    def test_last_record_is_another_version(self):
        # Higher as a number, not as text. The APK's own version is recorded
        # too, but it is not the last record.
        for records in ([record("1.10.0")], [record(), record("1.10.0")]):
            make_case(self.scenarios, *records)
            self.never_signed(
                "version 1.2.0: the last record is version 1.10.0; this build is older"
            )

    def test_one_byte_changed(self):
        for path in ("locales/fa.json", "assets/images/a picture.webp"):
            data = bytearray(FILES[path])
            data[0] ^= 1
            self.both(in_apk({**FILES, path: bytes(data)}))
            said = self.never_signed(f"'{path}' changed")
            self.assertIn("case made-up, version 1.2.0", said)
            self.assertIn("raise case.version, merge, record it", said)

    def test_extra_and_missing_file(self):
        self.both(in_apk({**FILES, "assets/images/2.0x/a.webp": b"x"}))
        self.never_signed("'assets/images/2.0x/a.webp' is not in the record")
        self.both(in_apk({**FILES, "published.json": b"{}"}))
        self.never_signed("'published.json' is not in the record")
        less = {p: d for p, d in FILES.items() if p != "locales/fa.json"}
        self.both(in_apk(less))
        self.never_signed("'locales/fa.json' is not in the APK")

    def test_no_case_json_or_version(self):
        self.both(in_apk({"locales/fa.json": b"{}"}))
        self.never_signed("case made-up: its package has no case.json")
        for data, reason in (
            (b"{", "not readable JSON"),
            (b"{}", "has no version"),
            (b'{"case": {"version": 2}}', "invalid version"),
        ):
            self.both(in_apk({**FILES, "case.json": data}))
            self.never_signed(reason)

    def test_unknown_case_package(self):
        self.both({**in_apk(FILES), **in_apk(FILES, "case_private")})
        said = self.never_signed("a case package that is no case under scenarios/")
        self.assertIn("for a build with private cases, give --private", said)
        # Without a case.json too.
        self.both({**in_apk(FILES), **in_apk({"a.txt": b""}, "case_private")})
        self.never_signed("a case package that is no case")
        # A percent-encoded package name is read decoded.
        entry = f"{PACKAGES}case%5Fprivate/a.txt"
        self.both({**in_apk(FILES), entry: b""})
        self.never_signed("a case package that is no case")

    def test_case_json_in_an_oddly_named_package(self):
        for path in ("case.json", "deep/case.json", "case%2Ejson"):
            self.both({**in_apk(FILES), f"{PACKAGES}extras/{path}": b"{}"})
            self.never_signed("a case package that is no case")

    def test_the_case_list_holds_only_access_json(self):
        self.both({**in_apk(FILES), f"{PACKAGES}bundled_cases/case.json": b"{}"})
        self.never_signed("bundled_cases holds more than access.json")

    def test_no_case_at_all(self):
        for assets in ({}, {ACCESS: b"{}"}, {f"{PACKAGES}fonts/a.ttf": b""}):
            self.both(assets)
            self.never_signed("no case in it")

    def test_an_entry_twice(self):
        entry = f"{PACKAGES}{CASE}/case%2Ejson"
        self.both({**in_apk(FILES), entry: FILES["case.json"]})
        self.never_signed(f"twice in the APK: {PACKAGES}{CASE}/case.json")
        twice = [*in_apk(FILES).items()]
        self.both(twice + twice[:1])
        # The older check of raw names says it first.
        self.never_signed("case.json")

    def differs(self, assets, reason):
        """Refused when one APK, either one, holds [assets] and the other not."""
        for abi in (ARM64, ARMV7):
            self.apk(ARMV7)
            self.apk(ARM64)
            self.apk(abi, assets=assets)
            said = self.never_signed(reason.format(sign_release.apk_name(abi, "bazaar")))
            self.assertIn("do not hold the same cases", said)
            self.assertIn("take both APKs from the same run", said)

    def test_only_one_apk_wrong(self):
        changed = {**in_apk({**FILES, "locales/fa.json": b"{}"}), ACCESS: OPEN}
        self.differs(changed, "'case_made_up/locales/fa.json' differs")

    def test_access_json_in_one_apk_only_or_different(self):
        path = "'bundled_cases/access.json'"
        for abi, other in ((ARM64, ARMV7), (ARMV7, ARM64)):
            self.apk(other)
            self.apk(abi, assets=in_apk(FILES))
            has = sign_release.apk_name(other, "bazaar")
            self.never_signed(f"{path} is only in {has}")
        self.differs({**in_apk(FILES), ACCESS: OPEN + b" "}, f"{path} differs")

    def test_a_recorded_second_case_in_one_apk_only(self):
        self.second_case()
        more = {**in_apk(FILES), **in_apk(SECOND, "case_two"), ACCESS: OPEN}
        for listed in ((CASE,), (CASE, "case_two")):
            make_bundle(self.dir, *listed)
            self.differs(more, "'case_two/case.json' is only in {}")

    def test_both_lack_a_listed_case(self):
        self.second_case()
        make_bundle(self.dir, CASE, "case_two")
        said = self.never_signed("case package 'case_two' is missing")
        self.assertIn("app-armeabi-v7a-bazaar-release.apk", said)

    def test_both_hold_a_recorded_case_that_is_not_listed(self):
        self.second_case()
        self.both({**in_apk(FILES), **in_apk(SECOND, "case_two")})
        self.never_signed(
            "case package 'case_two' is in it, but packages/bundled_cases of this "
            "copy does not list it"
        )

    def test_the_case_list_of_this_copy_is_read_strictly(self):
        pubspec = self.dir / "packages/bundled_cases/pubspec.yaml"
        good = pubspec.read_text()
        for reason, text in (
            ("not a plain value", good.replace("name: ", "name: &a ")),
            ("is repeated", good + "name: bundled_cases\n"),
            ("declare access.json", good.split("flutter:")[0]),
            ("declare access.json", good + "    - more.json\n"),
            ("declare access.json", good.replace("name: bundled", "name: other")),
            ("declare access.json", "name: bundled_cases\n"),
        ):
            pubspec.write_text(text)
            self.never_signed(reason)

    def test_no_access_json_in_either(self):
        self.both(in_apk(FILES), access=None)
        said = self.never_signed("there is no bundled_cases/access.json in it")
        self.assertIn("app-armeabi-v7a-bazaar-release.apk", said)

    def test_access_json_is_not_that_of_this_copy(self):
        self.both(in_apk(FILES), access=OPEN.rstrip())
        self.never_signed("is not packages/bundled_cases/access.json of this copy")
        (self.dir / "packages/bundled_cases/access.json").unlink()
        self.never_signed("is not packages/bundled_cases/access.json of this copy")

    def test_access_json_by_the_rules_of_the_build(self):
        def access(locked="{}", version="1"):
            return f'{{"access_version": {version}, "locked": {locked}}}'.encode()

        locks = access('{"made-up": "rewarded_ad"}')
        make_bundle(self.dir, CASE, access=locks)
        make_ads(self.dir, "'bazaar'")
        self.both(in_apk(FILES), access=locks)
        self.signs()
        shutil.rmtree(self.out)
        (self.tools / "signed.jsonl").unlink()
        (self.tools / "keytool.jsonl").unlink()
        for reason, data in (
            ("Expecting", b"{"),
            ("not an access file of version 1", access(version="2")),
            ("not an access file of version 1", access(version="true")),
            ("not an access file of version 1", access(version="1.0")),
            ("not an access file of version 1", access(locked="[]")),
            ("'other' is not a bundled case", access('{"other": "rewarded_ad"}')),
            ("unknown kind for 'made-up'", access('{"made-up": "purchase"}')),
            ("a key is repeated",
             access('{"made-up": "rewarded_ad", "made-up": "rewarded_ad"}')),
        ):  # fmt: skip
            make_bundle(self.dir, CASE, access=data)
            self.both(in_apk(FILES), access=data)
            said = self.never_signed(reason)
            self.assertIn("packages/bundled_cases/access.json is not valid", said)

    def test_two_folders_with_one_name(self):
        make_case(self.scenarios, record(), folder="copy")
        self.never_signed("two cases")

    def test_a_linked_case_folder_is_not_one(self):
        (self.scenarios / FOLDER).rename(self.dir / "elsewhere")
        (self.scenarios / FOLDER).symlink_to(self.dir / "elsewhere")
        self.never_signed("a case package that is no case")


    def lock(self):
        locks = b'{"access_version": 1, "locked": {"made-up": "rewarded_ad"}}'
        make_bundle(self.dir, CASE, access=locks)
        self.both(in_apk(FILES), access=locks)

    def test_a_lock_needs_a_real_ad_provider_of_the_flavor(self):
        self.lock()
        refusal = "bazaar locks made-up and has no real ad provider"
        self.never_signed(refusal)
        make_ads(self.dir, "'myket'")
        self.never_signed(refusal)
        make_ads(self.dir, "'mock'")
        self.never_signed("only store flavors can have a real provider")
        (self.dir / "app/lib/access/ads.dart").write_text("// none\n")
        self.never_signed("realAdFlavors cannot be read")
        make_ads(self.dir, "'bazaar'")
        self.signs()

    def test_the_save_set_of_every_record(self):
        path = self.dir / "saves" / FOLDER / "1.2.0.saves.gz"
        good = path.read_bytes()
        said = "the save set in the same commit's ZIP does not match the record"
        path.unlink()
        self.assertIn("is missing", self.never_signed(said))
        path.write_bytes(good + b"\0")
        self.assertIn("was changed", self.never_signed(said))
        # The hash matches, but it is no set of this case and version.
        for data, why in (
            (b"not gzip", "is not a gzip file"),
            (set_bytes("made-up", "1.1.0"), "another case or version"),
            (set_bytes("other", "1.2.0"), "another case or version"),
        ):
            wrong = {**record(), "saves": hashlib.sha256(data).hexdigest()}
            make_case(self.scenarios, wrong)
            path.write_bytes(data)
            self.assertIn(why, self.never_signed(said))
        # The nodes the record names must be passed.
        wrong = record()
        wrong["ids"]["node_ending"] = ["n_end"]
        make_case(self.scenarios, wrong)
        self.assertIn("no save that passes node", self.never_signed(said))
        # An earlier record's set too.
        make_case(self.scenarios, record("1.0.0"), record())
        (path.parent / "1.0.0.saves.gz").unlink()
        self.never_signed("published version 1.0.0: the save set")

    def test_the_zip_of_another_commit(self):
        for commit, code in (("f" * 40, 1), (SHA, 0)):
            top = self.dir / f"game-1-{commit}"
            make_case(top / "scenarios", record())
            make_bundle(top, CASE)
            with mock.patch.object(sign_release, "SCENARIOS", top / "scenarios"):
                if code:
                    self.never_signed(f"is the ZIP of commit {commit}")
                else:
                    self.signs()


class CopyTest(unittest.TestCase):
    """The git checkout the script is in, when there is one."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.top = pathlib.Path(folder.name)
        (self.top / "app").mkdir()
        (self.top / "app/pubspec.lock").write_text("lock\n")
        (self.top / "ads.dart").write_text("ads\n")
        self.head = commit_all(self.top)
        patch = mock.patch.object(sign_release, "SCENARIOS", self.top / "scenarios")
        patch.start()
        self.addCleanup(patch.stop)

    def refused(self, reason, commit=None, allowed=()):
        with self.assertRaisesRegex(sign_release.Failed, reason):
            sign_release.check_copy(commit or self.head, allowed)

    def test_must_be_clean_and_at_the_commit(self):
        sign_release.check_copy(self.head, ())
        self.refused("is not at --commit", commit="f" * 40)
        (self.top / "app/pubspec.lock").write_text("changed\n")
        self.refused("other changes: app/pubspec.lock")
        # What private_cases.py leaves behind.
        sign_release.check_copy(self.head, ("app/pubspec.lock",))
        (self.top / "ads.dart").write_text("a provider\n")
        self.refused("ads.dart", allowed=("app/pubspec.lock",))
        git(self.top, "checkout", "--", ".")
        (self.top / "new.dart").write_text("")
        self.refused("new.dart")


def git(where, *args):
    return subprocess.run(
        ["git", "-C", str(where), "-c", "user.name=t", "-c", "user.email=t@example.org",
         "-c", "commit.gpgsign=false", *args],
        check=True, capture_output=True, text=True,
    ).stdout.strip()  # fmt: skip


def commit_all(where):
    if not (where / ".git").exists():
        git(where, "init", "-q")
    git(where, "add", "-A")
    git(where, "commit", "-qm", "x", "--allow-empty")
    return git(where, "rev-parse", "HEAD")


# Made-up private cases. None of these words may be printed.
HIDDEN = "hidden-folder"
HIDDEN_PACKAGE = "case_hidden_folder"
SECRETS = ("hidden", "n_invented", "invented words", "invented_picture", "t.invented")


def private_content(version="0.3.0", node="n_invented"):
    case = {
        "case": {"id": "invented-two", "version": version, "access": {}},
        "characters": [], "evidence": [], "timeline": [], "chapters": [],
        "threads": [], "endings": [], "flags": [], "assets": [], "puzzles": [],
        "nodes": [{"id": node, "type": "ending", "text_key": "t.invented"}],
    }  # fmt: skip
    return {
        "case.json": json.dumps(case).encode(),
        "locales/fa.json": b'{"t.invented": "invented words"}',
        "assets/invented_picture.webp": b"invented",
    }


class PrivateTest(Fakes):
    """--private: a build that also holds cases of a private folder."""

    def setUp(self):
        super().setUp()
        self.out.parent.mkdir()  # sign_release.py makes none for private cases
        make_ads(self.dir, "'bazaar'")
        one = "case_nilan_folio"
        self.one = {"case.json": b'{"case": {"id": "one", "version": "1.0.0"}}'}
        make_case(
            self.scenarios, record("1.0.0", self.one, "one"),
            folder="nilan-folio", package=one,
        )  # fmt: skip
        self.private = self.dir / "private"
        self.case = self.private / "cases" / HIDDEN
        self.files = private_content()
        for path, data in self.files.items():
            self.put(f"cases/{HIDDEN}/{path}", data)
        self.put(
            f"cases/{HIDDEN}/pubspec.yaml",
            f"name: {HIDDEN_PACKAGE}\npublish_to: none\nenvironment:\n  sdk: ^3.0.0\n"
            "flutter:\n  assets:\n    - case.json\n    - locales/\n".encode(),
        )
        self.put(
            "bundled_cases/pubspec.yaml",
            "name: bundled_cases\npublish_to: none\nenvironment:\n  sdk: ^3.0.0\n"
            f"flutter:\n  assets:\n    - access.json\ndependencies:\n  {one}:\n"
            "    path: ../engine/scenarios/nilan-folio\n"
            f"  {HIDDEN_PACKAGE}:\n    path: ../cases/{HIDDEN}\n".encode(),
        )
        self.put("bundled_cases/access.json", LOCKED)
        self.put("engine.sha", f"{SHA}\n".encode())
        self.put(".gitignore", b"/engine/\n")
        (self.private / "engine").mkdir()
        self.register()
        commit_all(self.private)
        self.hold()

    def put(self, name, data):
        path = self.private / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def register(self, **changes):
        """Records the folder's case as published.py would, with its set."""
        published = sign_release.published
        version, ids = published.read_case(self.files)
        data = set_bytes("invented-two", version, ["n_invented"])
        make_set(self.private, HIDDEN, version, data)
        digests = {p: published.sha256(d) for p, d in self.files.items()}
        entry = {
            "version": version,
            "fingerprint": published.fingerprint(digests),
            "files": digests,
            "ids": ids,
            "saves": published.sha256(data),
            **changes,
        }
        self.put(
            f"cases/{HIDDEN}/published.json",
            json.dumps({"format": 1, "versions": [entry]}).encode(),
        )

    def hold(self, files=None, access=LOCKED, only=None, extra=None):
        """Both APKs (or [only] one) with case 1, the private case and access."""
        assets = {
            **in_apk(self.one, "case_nilan_folio"),
            **in_apk(self.files if files is None else files, HIDDEN_PACKAGE),
            **(extra or {}),
        }
        if access is not None:
            assets[ACCESS] = access
        for abi in (only,) if only else (ARMV7, ARM64):
            self.apk(abi, assets=assets)

    def quiet(self, said):
        for word in SECRETS:
            self.assertNotIn(word, said)

    def signs(self):
        code, said = self.main(private=self.private)
        self.assertEqual(code, 0, said)
        self.quiet(said)

    def never_signed(self, reason):
        stdin = io.StringIO(PASSWORD + "\n")
        said = self.refused(reason, stdin=stdin, private=self.private)
        self.assertEqual(stdin.tell(), 0)
        self.assertEqual(self.keytool_calls() + self.calls(), [])
        self.quiet(said)
        return said

    def test_signs_with_private_cases_and_only_with_the_option(self):
        said = self.refused("is no case under scenarios/")
        self.assertIn("give --private", said)
        self.signs()

    def signed_out(self, out, *extra):
        return self.main(*extra, private=self.private, out=out)

    @unittest.skipIf(os.name == "nt", "Unix permissions")
    def test_signed_files_are_the_owners_alone(self):
        before = os.umask(0)
        self.addCleanup(os.umask, before)
        out = self.dir / "private-out"
        code, said = self.signed_out(out)
        self.assertEqual(code, 0, said)
        found = [out, *out.rglob("*")]
        self.assertEqual(len(found), 4, found)
        for path in found:
            self.assertEqual(
                path.stat().st_mode & 0o777, 0o700 if path.is_dir() else 0o600, path
            )

    @unittest.skipIf(os.name == "nt", "symlinks")
    def test_no_git_or_synced_folder_link_or_overwrite(self):
        (self.dir / "repo/.git").mkdir(parents=True)
        (self.dir / "real").mkdir()
        (self.dir / "link").symlink_to(self.dir / "real")
        (self.dir / "taken").mkdir()
        for name, why in (("repo/out", "git folder"), ("OneDrive/out", "synced"),
                          ("link/out", "symlink"), ("taken", "already exists")):
            with self.subTest(name):
                code, said = self.signed_out(self.dir / name)
                self.assertEqual(code, 1, said)
                self.assertIn(why, said)
        self.assertEqual(self.keytool_calls() + self.calls(), [])

    def test_a_folder_made_meanwhile_is_not_overwritten(self):
        out = self.dir / "meanwhile"
        check = sign_release.check_output

        def made_meanwhile(*args):
            out.mkdir(exist_ok=True)
            return check(*args)

        with mock.patch.object(sign_release, "check_output", made_meanwhile):
            code, said = self.signed_out(out)
        self.assertEqual(code, 1, said)
        self.assertIn("appeared meanwhile", said)
        self.assertEqual(list(out.iterdir()), [])

    def test_the_place_is_checked_again_before_anything_is_made(self):
        check, asked = sign_release.private_output.check, []

        def changed(*args):
            asked.append(args)
            if len(asked) == 2:
                raise sign_release.private_output.Refused("changed meanwhile")
            return check(*args)

        with mock.patch.object(sign_release.private_output, "check", changed):
            code, said = self.signed_out(self.dir / "place-out")
        self.assertEqual(code, 1, said)
        self.assertIn("changed meanwhile", said)
        self.assertEqual(self.keytool_calls() + self.calls(), [])

    def test_on_windows_only_with_the_owners_word(self):
        out = self.dir / "win-out"
        with mock.patch.object(sign_release.private_output, "windows",
                               return_value=True):
            code, said = self.signed_out(out)
            self.assertEqual(code, 1, said)
            self.assertIn("--private-folder-checked", said)
            self.assertEqual(self.keytool_calls() + self.calls(), [])
            code, said = self.signed_out(out, "--private-folder-checked")
        self.assertEqual(code, 0, said)

    def test_the_engine_pin_is_the_commit(self):
        self.put("engine.sha", b"f" * 40)
        commit_all(self.private)
        self.never_signed("engine.sha of the private folder is not --commit")

    def test_the_folder_is_committed(self):
        refusal = "the private folder is not as committed"
        self.put(f"cases/{HIDDEN}/locales/fa.json", b"{}")
        self.never_signed(refusal)
        git(self.private, "checkout", "--", ".")
        # Untracked, though ignored.
        self.put(".git/info/exclude", b"*.saves.gz\n")
        make_set(self.private, HIDDEN, "0.2.0", b"x")
        self.never_signed(refusal)
        shutil.rmtree(self.private / ".git")
        self.never_signed("reading the private folder failed")

    def test_the_folder_holds_data_only(self):
        self.put(f"cases/{HIDDEN}/invented_picture.dart", b"")
        commit_all(self.private)
        self.never_signed("reading the private folder failed")

    def test_the_record_of_a_private_case(self):
        self.put(f"cases/{HIDDEN}/published.json", b'{"format": 1, "versions": []}')
        commit_all(self.private)
        self.never_signed("case invented-two, version 0.3.0 is not recorded")
        self.register()
        commit_all(self.private)
        # The APK is older than the newest record.
        self.register(version="0.4.0")
        commit_all(self.private)
        self.never_signed("the last record is version 0.4.0")
        self.register()
        commit_all(self.private)
        self.hold({**self.files, "locales/fa.json": b"{}"})
        said = self.never_signed("case invented-two, version 0.3.0: not the files that were recorded")
        self.assertNotIn("locales", said)
        self.hold({**self.files, "case.json": b'{"case": {"version": "invented words"}}'})
        self.never_signed("case invented-two: it cannot be checked")
        self.hold({**self.files, "case.json": b"invented words"})
        self.never_signed("case invented-two: it cannot be checked")

    def test_the_save_set_of_a_private_case(self):
        path = self.private / "saves" / HIDDEN / "0.3.0.saves.gz"
        for data in (None, path.read_bytes() + b"\0"):
            path.unlink() if data is None else path.write_bytes(data)
            commit_all(self.private)
            self.never_signed("case invented-two, version 0.3.0: the save set in the same commit's ZIP")
        data = set_bytes("invented-two", "0.3.0")  # passes no node
        self.register(saves=hashlib.sha256(data).hexdigest())
        path.write_bytes(data)
        commit_all(self.private)
        said = self.never_signed("case invented-two, version 0.3.0: the save set")
        self.assertNotIn("node", said)

    def test_published_check_runs_on_a_private_case(self):
        # The folder went on to content that lost a published node.
        self.put(
            f"cases/{HIDDEN}/case.json", private_content("0.4.0", "n_other")["case.json"]
        )
        commit_all(self.private)
        self.never_signed("case invented-two, version 0.3.0: published.py check fails")

    def test_the_cases_are_exactly_those_of_the_folder(self):
        for abi in (ARMV7, ARM64):
            self.apk(abi, assets={**in_apk(self.one, "case_nilan_folio"), ACCESS: OPEN})
        self.never_signed("case invented-two is missing")
        for abi in (ARMV7, ARM64):
            self.apk(abi, assets={**in_apk(self.files, HIDDEN_PACKAGE), ACCESS: OPEN})
        self.never_signed("case package 'case_nilan_folio' is missing")
        self.hold(extra=in_apk(FILES))
        self.never_signed("a case package that the private folder does not list")

    def test_case_one_is_the_record_of_the_public_copy(self):
        make_case(self.scenarios, folder="nilan-folio", package="case_nilan_folio")
        self.never_signed("case nilan-folio, version 1.0.0 is not recorded")

    def test_the_apks_differ_without_naming_files(self):
        self.hold({**self.files, "locales/fa.json": b"{}"}, only=ARM64)
        self.never_signed("case invented-two differs")
        self.hold()
        self.hold(extra=in_apk(FILES, "case_hidden_extra"), only=ARM64)
        self.never_signed("an unlisted case is only in")

    def test_errors_that_would_quote_private_files_are_withheld(self):
        entry = f"{PACKAGES}{HIDDEN_PACKAGE}/assets/invented%5Fpicture.webp"
        self.hold(extra={entry: b""})  # twice once decoded
        self.never_signed("checking the cases of the APKs failed")
        # Twice as it stands: the older check names it first.
        pairs = [*in_apk(self.files, HIDDEN_PACKAGE).items()]
        self.apk(ARMV7, assets=pairs + pairs)
        self.never_signed("checking app-armeabi-v7a-bazaar-release.apk failed")
        self.hold()
        billing = sign_release.check_apk_billing.check
        billing.return_value = ["assets/invented_picture.webp holds a store SDK"]
        self.never_signed("checking app-armeabi-v7a-bazaar-release.apk failed")
        billing.return_value = []
        real = sign_release.sign_one
        with mock.patch.object(
            sign_release, "sign_one", side_effect=sign_release.Failed("invented words")
        ):
            said = self.refused("signing failed", private=self.private)
        self.quiet(said)
        self.assertIs(sign_release.sign_one, real)

    def test_access_of_the_private_folder(self):
        self.hold(access=LOCKED.rstrip())
        self.never_signed("is not the private folder's bundled_cases/access.json")
        self.hold(access=None)
        self.never_signed("there is no bundled_cases/access.json")
        unknown = b'{"access_version": 1, "locked": {"invented words": "rewarded_ad"}}'
        self.put("bundled_cases/access.json", unknown)
        commit_all(self.private)
        self.hold(access=unknown)
        self.never_signed("bundled_cases/access.json is not valid. Correct it")

    def test_a_private_lock_needs_a_real_ad_provider(self):
        make_ads(self.dir)
        self.never_signed("bazaar locks invented-two and has no real ad provider")
        make_ads(self.dir, "'bazaar'")
        self.signs()

    def lock(self, locked):
        access = json.dumps({"access_version": 1, "locked": locked}).encode()
        self.put("bundled_cases/access.json", access)
        commit_all(self.private)
        self.hold(access=access)

    def test_exactly_every_case_but_case_one_is_locked(self):
        self.lock({})
        self.never_signed("must lock every case but case 1: it locks 0 of 1")
        self.lock({"invented-two": "rewarded_ad", "one": "rewarded_ad"})
        said = self.never_signed("must lock every case but case 1: it locks 1 of 1")
        self.assertNotIn("invented-two", said)
        # Case 1 of the repository is refused by the rules of the file.
        real = sign_release.private_cases.case_id(
            sign_release.check_access.ROOT / "scenarios/nilan-folio")
        self.one = {"case.json": b'{"case": {"id": "%s", "version": "1.0.0"}}'
                    % real.encode()}
        make_case(
            self.scenarios, record("1.0.0", self.one, real),
            folder="nilan-folio", package="case_nilan_folio",
        )  # fmt: skip
        self.lock({"invented-two": "rewarded_ad", real: "rewarded_ad"})
        self.never_signed("bundled_cases/access.json is not valid")

    def ads(self, built, named=ads_file(), extra=None):
        """Signs, with the real check of the ad SDK: the APKs hold the ids
        [built] and ads.properties of the folder is [named]."""
        if named is None:
            (self.private / "ads.properties").unlink(missing_ok=True)
        else:
            self.put("ads.properties", named)
        commit_all(self.private)
        self.hold(extra={"classes.dex": ads_dex(built), **(extra or {})})
        return mock.patch.object(sign_release.check_apk_ads, "check", ADS_CHECK)

    def test_signs_only_the_ids_of_the_folder(self):
        with self.ads(AD_IDS):
            code, said = self.main(private=self.private)
        self.assertEqual(code, 0, said)
        other = (AD_IDS[1], AD_IDS[0])
        for built, named, why in (
            (None, ads_file(), "placeholder: never signed"),
            (None, None, "placeholder: never signed"),
            (AD_IDS, None, "no ad ids to compare with"),
            (AD_IDS, ads_file(store="myket"), "no ad ids to compare with"),
            (other, ads_file(), "do not match those of ads.properties"),
            (check_apk_ads.TEST_IDS, ads_file(), "holds the ad test ids"),
            (AD_IDS, ads_file(check_apk_ads.TEST_IDS),
             "reading the private folder failed"),
        ):
            shutil.rmtree(self.out, ignore_errors=True)
            for log in self.tools.glob("*.jsonl"):
                log.unlink()
            with self.ads(built, named):
                said = self.never_signed(why)
            for value in (*AD_IDS, *check_apk_ads.TEST_IDS):
                self.assertNotIn(value, said)

    def test_the_apk_must_hold_the_sdk(self):
        with self.ads(AD_IDS, extra={"classes.dex": make_dex(["La/B;"])}):
            self.never_signed("no Lcom/adivery/sdk/Adivery;")

    def test_the_ids_are_committed(self):
        self.put("ads.properties", ads_file())
        self.never_signed("the private folder is not as committed")

    def test_a_build_without_private_is_refused_by_the_ads_check(self):
        for ids, why in ((None, "placeholder: never signed"),
                         (AD_IDS, "no ad ids to compare with")):
            for abi in (ARMV7, ARM64):
                self.apk(abi, assets={**in_apk(FILES), ACCESS: OPEN,
                                      "classes.dex": ads_dex(ids)})
            with mock.patch.object(sign_release.check_apk_ads, "check", ADS_CHECK):
                self.refused(why)

    def test_the_stand_in_is_refused(self):
        sign_release.check_apk_stand_in.check.return_value = ["holds the stand-in"]
        self.never_signed("holds the stand-in")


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
            # The script judges the APKs against the scenarios/ of its own copy
            # of the repository, so it runs from a copy with a made-up case.
            here = pathlib.Path(sign_release.__file__).resolve().parents[1]
            repository = top / "repository"
            for folder in ("tool", "tools/validator"):
                (repository / folder).mkdir(parents=True)
                for script in (here / folder).glob("*.py"):
                    shutil.copy(script, repository / folder)
            # A store build holds real ids, so it is one with private cases: a
            # private folder with one invented case, which it locks.
            private, files = top / "private", private_content()
            ads_of = repository / "app/lib"
            for dart in ("access/stand_in_ad.dart", "ui/strings.dart"):
                (ads_of / dart).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(here / "app/lib" / dart, ads_of / dart)
            make_ads(repository, "'bazaar'")
            # check_access reads the id of case 1, which stays free.
            content = (here / "scenarios/nilan-folio/case.json").read_bytes()
            one = json.loads(content)["case"]
            first = {"case.json": content}
            make_case(
                repository / "scenarios",
                record(one["version"], first, one["id"]),
                folder="nilan-folio", package="case_nilan_folio",
            )  # fmt: skip
            (repository / "scenarios/nilan-folio/case.json").write_bytes(content)
            listed = (
                "name: bundled_cases\npublish_to: none\nenvironment:\n  sdk: ^3.0.0\n"
                "flutter:\n  assets:\n    - access.json\ndependencies:\n"
                "  case_nilan_folio:\n    path: ../engine/scenarios/nilan-folio\n"
                f"  {HIDDEN_PACKAGE}:\n    path: ../cases/{HIDDEN}\n"
            )
            pubspec = (
                f"name: {HIDDEN_PACKAGE}\npublish_to: none\nenvironment:\n"
                "  sdk: ^3.0.0\nflutter:\n  assets:\n    - case.json\n    - locales/\n"
            )
            for name, data in (
                *((f"cases/{HIDDEN}/{n}", d) for n, d in files.items()),
                (f"cases/{HIDDEN}/pubspec.yaml", pubspec.encode()),
                ("bundled_cases/pubspec.yaml", listed.encode()),
                ("bundled_cases/access.json", LOCKED),
                ("ads.properties", ads_file()),
                ("engine.sha", f"{SHA}\n".encode()),
                (".gitignore", b"/engine/\n"),
            ):  # fmt: skip
                (private / name).parent.mkdir(parents=True, exist_ok=True)
                (private / name).write_bytes(data)
            (private / "engine").mkdir()
            commit_all(private)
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
                    '<uses-permission android:name="android.permission.INTERNET"/>'
                    '<uses-permission android:name='
                    '"android.permission.ACCESS_NETWORK_STATE"/>'
                    '<application android:hasCode="false"><meta-data '
                    'android:name="com.adivery.sdk.TRACK_ADVERTISING_ID" '
                    'android:value="false"/><meta-data '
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
                    archive.writestr("classes.dex", ads_dex(AD_IDS))
                    archive.writestr(f"lib/{abi}/libapp.so", elf(abi == ARM64))
                    for name, data in {
                        **in_apk(first, "case_nilan_folio"),
                        **in_apk(files, HIDDEN_PACKAGE),
                        ACCESS: LOCKED,
                    }.items():
                        archive.writestr(name, data)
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
                    # -S: standard library only, as on the owner's computer.
                    [sys.executable, "-S", str(repository / "tool/sign_release.py"),
                     "--in", str(source), "--out", str(out),
                     "--keystore", str(keystore), "--commit", commit,
                     "--package", PACKAGE, "--password-stdin",
                     "--private", str(private),
                     "--sha256-arm64", digests[ARM64],
                     "--sha256-armv7", digests[ARMV7], "--cert-sha256", certificate],
                    input=PASSWORD + "\n", capture_output=True, text=True,
                )  # fmt: skip

            unrecorded = run(top / "unrecorded", certificate)
            said = unrecorded.stdout + unrecorded.stderr
            self.assertEqual(unrecorded.returncode, 1, said)
            self.assertIn("is not recorded as published", said)
            self.assertFalse((top / "unrecorded").exists())
            published = sign_release.published
            version, ids = published.read_case(files)
            saves = set_bytes("invented-two", version, ["n_invented"])
            make_set(private, HIDDEN, version, saves)
            digests_of = {p: published.sha256(d) for p, d in files.items()}
            entry = {
                "version": version,
                "fingerprint": published.fingerprint(digests_of),
                "files": digests_of,
                "ids": ids,
                "saves": published.sha256(saves),
            }
            (private / "cases" / HIDDEN / "published.json").write_text(
                json.dumps({"format": 1, "versions": [entry]}))
            commit_all(private)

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
