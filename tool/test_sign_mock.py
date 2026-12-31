"""Fake build tools, so that signing runs without an Android SDK; the last class
uses the real ones and throwaway keys, where they are (CI)."""

import base64
import contextlib
import fnmatch
import hashlib
import io
import json
import os
import pathlib
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
import warnings
import zipfile
import zlib
from unittest import mock

import sign_mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
# What the fake keytool finds in the keystore, and its fingerprint.
KEY_DER = b"not a real certificate"
CERT = hashlib.sha256(KEY_DER).hexdigest()
DEBUG = "cd" * 32
PASSWORD = "throwaway-password-0123"
KEYSTORE = b"not a real keystore"
SHA = "0123456789abcdef0123456789abcdef01234567"

# Signs by adding META-INF/FAKE.SF naming the certificate; verifies by reading it.
FAKE_APKSIGNER = r'''
import json, os, pathlib, stat, sys, zipfile

here = pathlib.Path(__file__).parent
config = json.loads((here / "config.json").read_text())
args = sys.argv[1:]
if args[0] == "sign":
    keystore = pathlib.Path(args[args.index("--ks") + 1])
    with (here / "signed.jsonl").open("a") as file:
        file.write(json.dumps({
            "args": args,
            "secret": any(k.endswith("KEYSTORE_BASE64") for k in os.environ),
            "password": os.environ.get(args[args.index("--ks-pass") + 1][4:]),
            "mode": stat.S_IMODE(keystore.stat().st_mode),
            "key": keystore.read_bytes().decode("latin-1"),
        }) + "\n")
    if config.get("sign_fails"):
        sys.exit("bad password " + os.environ["MOCK_KEYSTORE_PASSWORD"])
    out = args[args.index("--out") + 1]
    with zipfile.ZipFile(args[-1]) as source, zipfile.ZipFile(out, "w") as target:
        for info in source.infolist():
            if info.filename != "META-INF/FAKE.SF":
                data = source.read(info)
                if info.filename == config.get("alter"):
                    data += b"!"
                if info.filename == config.get("collide"):
                    data = b"buckeroo"
                target.writestr(info, data)
                if info.filename == config.get("twice"):
                    target.writestr(info, data)
        target.writestr("META-INF/FAKE.SF", config["cert"] + "\n" + config["dn"])
else:
    with zipfile.ZipFile(args[-1]) as apk:
        cert, dn = apk.read("META-INF/FAKE.SF").decode().split("\n")
    print("Verifies")
    print("Verified using v1 scheme (JAR signing): false")
    print("Verified using v2 scheme (APK Signature Scheme v2): " + config.get("v2", "true"))
    print("Number of signers: " + config.get("signers", "1"))
    print("Signer #1 certificate DN: " + dn)
    print("Signer #1 certificate SHA-256 digest: " + cert)
    print("Signer #1 public key SHA-256 digest: " + "ef" * 32)
    print("Source Stamp Signer certificate SHA-256 digest: " + "12" * 32)
'''
# Prints the certificate in the keystore, as keytool -exportcert -rfc does.
FAKE_KEYTOOL = r'''
import base64, json, os, pathlib, stat, sys

here = pathlib.Path(__file__).parent
args = sys.argv[1:]
with (here / "keytool.jsonl").open("a") as file:
    file.write(json.dumps({
        "args": args,
        "secret": any(k.endswith("KEYSTORE_BASE64") for k in os.environ),
        "password": os.environ.get(args[args.index("-storepass:env") + 1]),
        "signed_before": (here / "signed.jsonl").exists(),
    }) + "\n")
config = json.loads((here / "config.json").read_text())
if config.get("keytool_fails"):
    sys.exit("bad password " + os.environ["REHEARSAL_KEYSTORE_PASSWORD"])
if not config.get("no_certificate"):
    print("-----BEGIN CERTIFICATE-----")
    print(base64.b64encode(config["key_der"].encode()).decode())
    print("-----END CERTIFICATE-----")
'''
FAKE_AAPT2 = r'''
import json, pathlib, sys, zipfile

config = json.loads((pathlib.Path(__file__).parent / "config.json").read_text())
with zipfile.ZipFile(sys.argv[-1]) as apk:
    if "number" in apk.namelist():
        config.setdefault("number", int(apk.read("number")))
    marked = apk.read("flavor").decode() if "flavor" in apk.namelist() else None
abi, flavor = pathlib.Path(sys.argv[-1]).name[len("app-"):-len("-release.apk")].rsplit("-", 1)
ids = {"mock": "ir.gameone.game_app.mock"}
package = config.get("package", ids.get(flavor, "ir.baazistudio.lastvisit"))
if "xmltree" in sys.argv:
    android = "http://schemas.android.com/apk/res/android:"
    sha = config.get("commit", "0123456789abcdef0123456789abcdef01234567")
    print('E: manifest (line=2)')
    print('  A: package="%s" (Raw: "%s")' % (package, package))
    print('    E: application (line=3)')
    print('        E: meta-data (line=4)')
    for name, number, value in (("name", "0x01010003", "ir.gameone.game_app.BUILD_COMMIT"),
                                ("value", "0x01010024", sha)):
        print('          A: %s%s(%s)="%s" (Raw: "%s")' % (android, name, number, value, value))
    built = marked or flavor
    # What the ad SDK makes a store build hold (check_apk_manifest.py).
    if flavor in ("bazaar", "myket"):
        print('        E: meta-data (line=6)')
        for name, number, value in (
            ("name", "0x01010003", "com.adivery.sdk.TRACK_ADVERTISING_ID"),
            ("value", "0x01010024", "false"),
        ):
            print('          A: %s%s(%s)="%s" (Raw: "%s")' % (android, name, number, value, value))
        for name in ("INTERNET", "ACCESS_NETWORK_STATE"):
            name = "android.permission." + name
            print('    E: uses-permission (line=7)')
            print('      A: %sname(0x01010003)="%s" (Raw: "%s")' % (android, name, name))
    print('        E: meta-data (line=5)')
    for name, number, value in (("name", "0x01010003", "ir.gameone.game_app.STORE_FLAVOR"),
                                ("value", "0x01010024", built)):
        print('          A: %s%s(%s)="%s" (Raw: "%s")' % (android, name, number, value, value))
    sys.exit()
offset = {"armeabi-v7a": 1000, "arm64-v8a": 2000, "x86_64": 4000}[abi]
print("package: name='%s' versionCode='%d' versionName='0.1.0' x='y'"
      % (package, offset + config.get("number", 7)))
'''


def abi_of(path):
    return path.name[len("app-") : -len("-release.apk")].rsplit("-", 1)[0]


def library(abi, sha=SHA):
    """A stand-in libapp.so: the commit among other bytes, as in the real one."""
    return f"lib/{abi}/libapp.so", b"\x7fELF\0\0" + sha.encode() + b"\0\0"


def make_apk(path, certificate=DEBUG, dn="C=US, O=Android, CN=Android Debug",
             files=None, flavor=None):  # fmt: skip
    """files replaces the native libraries: [(name, bytes), ...]. flavor is the
    one in the manifest, else the file name's."""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as apk:
        apk.writestr("classes.dex", "plumless")
        if flavor:
            apk.writestr("flavor", flavor)
        for name, data in [library(abi_of(path))] if files is None else files:
            apk.writestr(name, data)
        apk.writestr("META-INF/FAKE.SF", f"{certificate}\n{dn}")


class Fakes(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = pathlib.Path(folder.name)
        self.tools = self.dir / "sdk/build-tools" / sign_mock.BUILD_TOOLS
        self.tools.mkdir(parents=True)
        for name, text in (
            ("apksigner", FAKE_APKSIGNER),
            ("aapt2", FAKE_AAPT2),
            ("zipalign", ""),
            ("keytool", FAKE_KEYTOOL),
        ):
            path = self.tools / name
            path.write_text(f"#!{sys.executable} -IS\n{text}")
            path.chmod(0o755)
        (self.dir / "jdk").mkdir()
        (self.dir / "jdk/bin").symlink_to(self.tools)
        self.configure()
        self.source, self.out, self.work = (self.dir / n for n in ("in", "out", "work"))
        self.source.mkdir()
        self.work.mkdir()
        for abi in sign_mock.ABIS:
            make_apk(self.source / sign_mock.apk_name(abi))
        for patch in (
            mock.patch.dict(
                os.environ,
                {
                    "ANDROID_HOME": str(self.dir / "sdk"),
                    "JAVA_HOME": str(self.dir / "jdk"),
                    "MOCK_KEYSTORE_BASE64": base64.b64encode(KEYSTORE).decode() + "\n",
                    "MOCK_KEYSTORE_PASSWORD": PASSWORD + "\n",
                    "MOCK_CERT_SHA256": CERT,
                    "BUILD_NUMBER": "7",
                    "BUILD_SHA": SHA,
                    "GITHUB_STEP_SUMMARY": str(self.dir / "summary"),
                },
            ),
            mock.patch.object(sign_mock.check_apk_billing, "check", return_value=[]),
            mock.patch.object(sign_mock.check_apk_native, "check", return_value=[]),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def configure(self, **changes):
        config = {"cert": CERT, "dn": "CN=mock test only - not for release",
                  "key_der": KEY_DER.decode()}  # fmt: skip
        (self.tools / "config.json").write_text(json.dumps({**config, **changes}))

    def main(self, action, *options):
        text = io.StringIO()
        argv = [action, "--in", str(self.source), "--out", str(self.out), *options]
        if action == "sign":
            argv += ["--work", str(self.work)]
        with contextlib.redirect_stdout(text), contextlib.redirect_stderr(text):
            code = sign_mock.main(argv)
        return code, text.getvalue()

    @contextlib.contextmanager
    def rehearsal(self, **changes):
        """The environment of a rehearsal: REHEARSAL_* and no MOCK_* key."""
        with mock.patch.dict(os.environ):
            for name in [n for n in os.environ if n.startswith("MOCK_")]:
                os.environ["REHEARSAL_" + name[len("MOCK_") :]] = os.environ.pop(name)
            os.environ.update(changes)
            yield

    def calls(self):
        path = self.tools / "signed.jsonl"
        return [json.loads(x) for x in path.read_text().splitlines()]


class SignTest(Fakes):
    def test_signs_all_three_and_leaves_no_secret_behind(self):
        code, said = self.main("sign")
        self.assertEqual(code, 0, said)
        calls = self.calls()
        self.assertEqual(len(calls), 3)
        for call in calls:
            self.assertEqual(call["mode"], 0o600)
            self.assertEqual(call["key"], KEYSTORE.decode())
            self.assertEqual(call["password"], PASSWORD)
            self.assertFalse(call["secret"])
            self.assertNotIn(PASSWORD, " ".join(call["args"]))
            self.assertIn("env:MOCK_KEYSTORE_PASSWORD", call["args"])
        self.assertEqual(list(self.work.iterdir()), [])
        self.assertNotIn(PASSWORD, said)

    def test_a_failure_removes_the_keystore_and_hides_the_password(self):
        self.configure(sign_fails=True)
        code, said = self.main("sign")
        self.assertEqual(code, 1)
        self.assertIn("bad password ***", said)
        self.assertNotIn(PASSWORD, said)
        self.assertEqual(list(self.work.iterdir()), [])

    def test_missing_or_broken_secrets(self):
        for name, value in (
            ("MOCK_KEYSTORE_BASE64", ""),
            ("MOCK_KEYSTORE_PASSWORD", " "),
            ("MOCK_KEYSTORE_BASE64", "%%%"),
        ):
            with mock.patch.dict(os.environ, {name: value}):
                code, said = self.main("sign")
                self.assertEqual(code, 1)
                self.assertIn(name, said)

    def test_only_mock_apks_without_billing_are_signed(self):
        with mock.patch.object(
            sign_mock.check_apk_billing, "check", return_value=["contains bazaar SDK"]
        ):
            self.assertEqual(self.main("sign")[0], 1)
        (self.source / "app-x86_64-bazaar-release.apk").write_bytes(b"x")
        code, said = self.main("sign")
        self.assertEqual(code, 1)
        self.assertIn("must hold exactly", said)


    def test_identity_is_checked_before_the_key_is_touched(self):
        for reason, config, env in (
            ("package", {"package": "ir.baazistudio.lastvisit"}, {}),
            ("package", {"package": "ir.gameone.game_app.mock.privatetest"}, {}),
            ("versionCode", {"number": 6}, {}),
            ("BUILD_NUMBER", {}, {"BUILD_NUMBER": ""}),
            ("BUILD_SHA", {}, {"BUILD_SHA": ""}),
            ("BUILD_SHA", {}, {"BUILD_SHA": SHA[:7]}),
            ("BUILD_SHA", {}, {"BUILD_SHA": SHA.upper()}),
            ("BUILD_SHA", {}, {"BUILD_SHA": SHA + "\n"}),
            ("does not name BUILD_SHA", {}, {"BUILD_SHA": "f" * 40}),
        ):
            self.configure(**config)
            with (
                mock.patch.dict(os.environ, env),
                mock.patch.object(sign_mock.base64, "b64decode") as decode,
            ):
                code, said = self.main("sign")
            self.assertEqual(code, 1)
            self.assertIn(reason, said)
            decode.assert_not_called()
            self.assertFalse((self.tools / "signed.jsonl").exists())
            self.assertEqual(list(self.work.iterdir()), [])


    def test_wrong_libraries_stop_it_before_the_key(self):
        path = self.source / sign_mock.apk_name("x86_64")
        own, other = library("x86_64"), library("arm64-v8a")
        for reason, files in (
            ("native libraries for", []),
            ("native libraries for", [other]),
            ("native libraries for", [own, other]),
            ("native libraries for", [own, ("lib/mips/x.so", b"x")]),
            ("no lib/x86_64/libapp.so", [("lib/x86_64/libflutter.so", own[1])]),
            ("does not name BUILD_SHA", [library("x86_64", "f" * 40)]),
            ("does not name BUILD_SHA", [(own[0], SHA.encode("utf-16-le"))]),
        ):
            make_apk(path, files=files)
            with mock.patch.object(sign_mock.base64, "b64decode") as decode:
                code, said = self.main("sign")
            self.assertEqual(code, 1, files)
            self.assertIn(reason, said)
            decode.assert_not_called()

    def test_a_duplicate_entry_is_never_signed(self):
        path = self.source / sign_mock.apk_name("x86_64")
        with zipfile.ZipFile(path, "a") as apk, warnings.catch_warnings():
            warnings.simplefilter("ignore")
            apk.writestr("classes.dex", "plumless")
        with mock.patch.object(sign_mock.base64, "b64decode") as decode:
            code, said = self.main("sign")
        self.assertEqual(code, 1)
        self.assertIn("duplicate ZIP entries", said)
        decode.assert_not_called()


# A dex header with no strings and no classes: passes the mock billing check.
EMPTY_DEX = b"dex\n035\0".ljust(0x70, b"\0")


class RehearsalStepTest(Fakes):
    """Runs the signing script of upgrade-rehearsal as it is in the workflow,
    with fake build tools and a stand-in for tool/make_mock_key.sh."""

    def test_both_sets_are_signed_and_the_key_is_gone(self):
        self.rehearse("mock")

    def test_a_store_flavor_is_rehearsed_the_same_way(self):
        self.rehearse("bazaar")

    def rehearse(self, flavor):
        text = (ROOT / ".github/workflows/android.yml").read_text(encoding="utf-8")
        block = re.search(
            r"- name: Sign both builds with a throwaway key \(rehearsal\)\n"
            r".*?run: \|\n((?: {10}[^\n]*\n)+)",
            text,
            re.S,
        )[1]
        script = "".join(line[10:] for line in block.splitlines(True))
        repository, temp = self.dir / "repository", self.dir / "temp"
        (repository / "tool").mkdir(parents=True)
        temp.mkdir()
        for name in ("sign_mock", "check_apk_billing", "check_apk_manifest"):
            shutil.copy(ROOT / f"tool/{name}.py", repository / "tool")
        # The fake APKs have no native libraries to judge.
        (repository / "tool/check_apk_native.py").write_text(
            "def check(path, libs):\n    return []\n"
        )
        encoded = base64.b64encode(KEYSTORE).decode()
        (repository / "tool/make_mock_key.sh").write_text(
            'mkdir -m 700 "$1"\n'
            f'printf %s {PASSWORD} >"$1/keystore.password"\n'
            f'printf %s {encoded} >"$1/keystore.base64"\n'
            f'echo {CERT} >"$1/certificate.sha256"\n'
        )
        for which, number in (("old", 7), ("new", 8)):
            (temp / which).mkdir()
            for abi in sign_mock.ABIS:
                name = sign_mock.apk_name(abi, flavor)
                with zipfile.ZipFile(temp / which / name, "w") as apk:
                    apk.writestr("classes.dex", EMPTY_DEX)
                    apk.writestr(*library(abi, SHA if flavor == "mock" else ""))
                    apk.writestr("number", str(number))
                    apk.writestr("META-INF/FAKE.SF", f"{DEBUG}\nCN=Android Debug")
        env = {
            k: v for k, v in os.environ.items()
            if not k.startswith(("MOCK_", "REHEARSAL_"))
        }  # fmt: skip
        env.update(RUNNER_TEMP=str(temp), GITHUB_OUTPUT=str(temp / "output"))
        env["FLAVOR"] = flavor
        done = subprocess.run(
            ["bash", "-e", "-c", script],
            cwd=repository,
            env=env,
            capture_output=True,
            text=True,
        )
        said = done.stdout + done.stderr
        self.assertEqual(done.returncode, 0, said)
        # Only the masking commands, which the runner consumes, hold a secret.
        rest = [x for x in said.splitlines() if not x.startswith("::add-mask::")]
        for secret in (PASSWORD, encoded):
            self.assertIn(f"::add-mask::{secret}", said.splitlines())
            self.assertNotIn(secret, "\n".join(rest))
            self.assertNotIn(secret, (self.dir / "summary").read_text())
        self.assertLess(said.index("::add-mask::"), said.index("REHEARSAL"))
        self.assertEqual(
            sorted(p.name for p in temp.iterdir()),
            ["new", "old", "output", "signed-new", "signed-old"],
        )
        for which in ("old", "new"):
            self.assertEqual(len(list((temp / f"signed-{which}").iterdir())), 3)
        self.assertEqual((temp / "output").read_text(), f"certificate={CERT}\n")
        self.assertEqual(len(self.calls()), 6)


class StoreFlavorTest(Fakes):
    """A store APK is signed and checked in a rehearsal only."""

    def store(self, flavor):
        shutil.rmtree(self.source)
        self.source.mkdir()
        for abi in sign_mock.ABIS:
            # A store build does not keep the commit in libapp.so.
            make_apk(self.source / sign_mock.apk_name(abi, flavor),
                     files=[library(abi, "")])  # fmt: skip

    def test_only_a_store_flavor_may_name_the_store_apps(self):
        """The narrow exception of check_apk_billing.py, never for the mock."""
        with mock.patch.object(
            sign_mock.check_apk_billing, "check", return_value=[]
        ) as check:
            for flavor, ad_sdk in (("mock", False), ("bazaar", True), ("myket", True)):
                sign_mock.check_apk_billing_of(pathlib.Path("a.apk"), flavor)
                check.assert_called_with("a.apk", ad_sdk)

    def test_both_store_flavors_in_a_rehearsal(self):
        for flavor in ("bazaar", "myket"):
            self.store(flavor)
            shutil.rmtree(self.out, ignore_errors=True)
            for action in ("sign", "verify"):
                with self.rehearsal():
                    code, said = self.main(action, "--rehearsal", "--flavor", flavor)
                self.assertEqual(code, 0, said)
            self.assertIn("REHEARSAL", said)
            self.assertNotIn("Owner test APK", said)

    def test_an_apk_of_another_flavor_under_this_name_is_refused(self):
        for flavor, built in (
            ("bazaar", "myket"),
            ("myket", "bazaar"),
            ("mock", "bazaar"),
        ):
            shutil.rmtree(self.source)
            self.source.mkdir()
            for abi in sign_mock.ABIS:
                make_apk(self.source / sign_mock.apk_name(abi, flavor), flavor=built)
            self.configure(package=sign_mock.check_apk_manifest.PACKAGES[flavor])
            with self.rehearsal():
                code, said = self.main("sign", "--rehearsal", "--flavor", flavor)
            self.assertEqual(code, 1, said)
            self.assertIn(f"built as flavor '{built}'", said)
            self.assertFalse((self.tools / "signed.jsonl").exists())
            if flavor == "mock":
                code, said = self.main("sign")
                self.assertEqual(code, 1, said)
                self.assertIn("built as flavor", said)

    def test_without_rehearsal_no_store_apk_is_signed_or_verified(self):
        for flavor in ("bazaar", "myket"):
            self.store(flavor)
            for options in (["--flavor", flavor], []):
                for action in ("sign", "verify"):
                    with mock.patch.object(sign_mock.base64, "b64decode") as decode:
                        code, said = self.main(action, *options)
                    self.assertEqual(code, 1, said)
                    decode.assert_not_called()
            self.assertFalse((self.tools / "signed.jsonl").exists())
            self.assertEqual(list(self.work.iterdir()), [])

    def test_a_store_apk_named_as_mock_is_refused(self):
        self.configure(package="ir.baazistudio.lastvisit")
        code, said = self.main("sign")
        self.assertEqual(code, 1)
        self.assertIn("package", said)
        self.assertFalse((self.tools / "signed.jsonl").exists())

    def test_a_store_apk_of_another_package_or_commit_is_refused(self):
        self.store("bazaar")
        for reason, config in (
            ("package", {"package": "ir.gameone.game_app.mock"}),
            ("built from commit", {"commit": "f" * 40}),
        ):
            self.configure(**config)
            with self.rehearsal():
                code, said = self.main("sign", "--rehearsal", "--flavor", "bazaar")
            self.assertEqual(code, 1, said)
            self.assertIn(reason, said)
            self.assertFalse((self.tools / "signed.jsonl").exists())

    def test_one_flavor_is_not_taken_for_another(self):
        self.store("bazaar")
        with self.rehearsal():
            code, said = self.main("sign", "--rehearsal", "--flavor", "myket")
        self.assertEqual(code, 1)
        self.assertIn("must hold exactly", said)


class RehearsalEnvironmentTest(Fakes):
    """A rehearsal and the fixed mock key never meet."""

    def nothing_signed(self):
        self.assertFalse((self.tools / "signed.jsonl").exists())
        self.assertEqual(list(self.work.iterdir()), [])

    def test_a_rehearsal_refuses_the_mock_variables(self):
        for name in (
            "MOCK_KEYSTORE_BASE64",
            "MOCK_KEYSTORE_PASSWORD",
            "MOCK_KEYSTORE_OTHER",
            "MOCK_CERT_SHA256",
        ):
            for value in ("x", ""):
                for action in ("sign", "verify"):
                    with self.rehearsal(**{name: value}):
                        code, said = self.main(action, "--rehearsal")
                    self.assertEqual(code, 1, said)
                    self.assertIn(f"refuses to run with {name} set", said)
                self.nothing_signed()

    def test_a_rehearsal_does_not_take_the_mock_variables_instead(self):
        code, said = self.main("sign", "--rehearsal")
        self.assertEqual(code, 1, said)
        self.assertIn("refuses to run", said)
        self.nothing_signed()

    def test_without_rehearsal_the_rehearsal_variables_are_refused(self):
        for name in (
            "REHEARSAL_KEYSTORE_BASE64",
            "REHEARSAL_KEYSTORE_PASSWORD",
            "REHEARSAL_CERT_SHA256",
        ):
            for action in ("sign", "verify"):
                with mock.patch.dict(os.environ, {name: "x"}):
                    code, said = self.main(action)
                self.assertEqual(code, 1, said)
                self.assertIn(f"refuses to run with {name} set", said)
            self.nothing_signed()

    def test_the_fixed_mock_certificate_is_no_rehearsals(self):
        with self.rehearsal(REHEARSAL_CERT_SHA256=sign_mock.MOCK_CERT):
            code, said = self.main("verify", "--rehearsal")
            self.assertEqual(code, 1, said)
            self.assertIn("must not use the fixed mock certificate", said)
            with self.assertRaisesRegex(sign_mock.Failed, "fixed mock"):
                sign_mock.expected_certificate(True)
            code, said = self.main("sign", "--rehearsal")
            self.assertEqual(code, 1, said)
            self.assertIn("must not use the fixed mock certificate", said)
        self.nothing_signed()

    def refused(self, reason, cert=CERT):
        """The rehearsal's sign fails, and apksigner sign never ran."""
        with self.rehearsal(REHEARSAL_CERT_SHA256=cert):
            code, said = self.main("sign", "--rehearsal")
        self.assertEqual(code, 1, said)
        self.assertIn(reason, said)
        self.assertNotIn(PASSWORD, said)
        self.assertFalse((self.tools / "signed.jsonl").exists())
        self.assertEqual(list(self.out.iterdir()), [])
        self.assertEqual(list(self.work.iterdir()), [])

    def test_the_fixed_mock_key_is_refused_before_any_signature(self):
        with mock.patch.object(sign_mock, "MOCK_CERT", CERT):
            self.refused("given the fixed mock key; nothing was signed", cert=DEBUG)
        # The real signing is as before, and asks keytool nothing.
        (self.tools / "keytool.jsonl").unlink()
        self.assertEqual(self.main("sign")[0], 0)
        self.assertFalse((self.tools / "keytool.jsonl").exists())

    def test_another_key_than_the_expected_one_is_refused_before_any_signature(self):
        self.refused(f"certificate is {CERT}, expected {DEBUG}", cert=DEBUG)

    def test_an_unreadable_key_is_refused_before_any_signature(self):
        self.configure(keytool_fails=True)
        self.refused("bad password ***")
        self.configure(no_certificate=True)
        self.refused("printed no certificate")
        with mock.patch.dict(os.environ, {"JAVA_HOME": str(self.dir)}):
            self.refused("no keytool")

    def test_signing_needs_the_expected_certificate(self):
        with self.rehearsal(REHEARSAL_CERT_SHA256=""):
            code, said = self.main("sign", "--rehearsal")
        self.assertEqual(code, 1, said)
        self.assertIn("REHEARSAL_CERT_SHA256 is unset", said)
        self.nothing_signed()

    def test_the_key_is_checked_once_first_with_the_password_in_the_environment(self):
        with self.rehearsal():
            code, said = self.main("sign", "--rehearsal")
        self.assertEqual(code, 0, said)
        self.assertEqual(len(self.calls()), 3)
        lines = (self.tools / "keytool.jsonl").read_text().splitlines()
        self.assertEqual(len(lines), 1)
        call = json.loads(lines[0])
        self.assertFalse(call["signed_before"])
        self.assertFalse(call["secret"])
        self.assertEqual(call["password"], PASSWORD)
        self.assertNotIn(PASSWORD, " ".join(call["args"]))


class VerifyTest(Fakes):
    def refused(self, reason, **config):
        self.configure(**config)
        self.assertEqual(self.main("sign")[0], 0)
        self.fails_verify(reason)

    def fails_verify(self, reason):
        code, said = self.main("verify")
        self.assertEqual(code, 1, said)
        self.assertIn(reason, said)

    def test_good_apks_are_listed_in_the_summary(self):
        self.assertEqual(self.main("sign")[0], 0)
        code, said = self.main("verify")
        self.assertEqual(code, 0, said)
        summary = (self.dir / "summary").read_text()
        self.assertIn(f"Certificate SHA-256: {CERT}", summary)
        for number in ("1007", "2007", "4007"):
            self.assertIn(f"| {number} | 0.1.0 |", summary)
        self.assertIn("only if the whole run is green and upgrade says PASS", summary)
        self.assertIn("bootstrap only", summary)

    def test_expected_certificate_unset_or_different(self):
        self.assertEqual(self.main("sign")[0], 0)
        for value in ("", CERT.upper(), CERT[:-2], "00" * 32):
            with mock.patch.dict(os.environ, {"MOCK_CERT_SHA256": value}):
                self.assertEqual(self.main("verify")[0], 1, value)

    def test_debug_certificate(self):
        self.refused("debug certificate", dn="C=US, O=Android, CN=Android Debug")

    def test_the_inputs_own_certificate(self):
        with mock.patch.dict(os.environ, {"MOCK_CERT_SHA256": DEBUG}):
            self.refused("certificate of the debug-signed input", cert=DEBUG)

    def test_no_v2_or_two_signers(self):
        self.refused("no v2 signature", v2="false")
        self.refused("exactly one signer", signers="2")

    def test_changed_contents(self):
        self.refused("contents differ", alter="classes.dex")

    def test_same_name_size_and_crc_but_other_bytes(self):
        self.assertEqual(zlib.crc32(b"plumless"), zlib.crc32(b"buckeroo"))
        self.refused("contents differ", collide="classes.dex")

    def test_duplicate_entry_in_the_output(self):
        # The fake apksigner's zipfile warns about the second copy.
        self.refused("duplicate ZIP entries", twice="classes.dex")

    def test_duplicate_entry_in_the_input_of_verify(self):
        self.assertEqual(self.main("sign")[0], 0)
        path = self.source / sign_mock.apk_name("x86_64")
        with zipfile.ZipFile(path, "a") as apk, warnings.catch_warnings():
            warnings.simplefilter("ignore")
            apk.writestr("classes.dex", "plumless")
        self.fails_verify("duplicate ZIP entries")

    def test_verify_checks_the_commit_and_libraries_again(self):
        self.assertEqual(self.main("sign")[0], 0)
        for value in ("", "f" * 40):
            with mock.patch.dict(os.environ, {"BUILD_SHA": value}):
                self.fails_verify("BUILD_SHA")
        path = self.out / sign_mock.apk_name("x86_64")
        make_apk(path, CERT, "CN=mock", [library("arm64-v8a")])
        self.fails_verify("native libraries for")

    def test_wrong_version_code_or_package(self):
        self.assertEqual(self.main("sign")[0], 0)
        for reason, config in (
            ("versionCode", {"number": 6}),
            ("package", {"package": "ir.baazistudio.lastvisit"}),
        ):
            self.configure(**config)
            self.fails_verify(reason)

    def test_size_limit_is_inclusive(self):
        self.assertEqual(self.main("sign")[0], 0)
        largest = max(p.stat().st_size for p in self.out.iterdir())
        with mock.patch.object(sign_mock, "MAX_BYTES", largest):
            self.assertEqual(self.main("verify")[0], 0)
        with mock.patch.object(sign_mock, "MAX_BYTES", largest - 1):
            self.fails_verify("over the limit")
        self.assertEqual(sign_mock.MAX_BYTES, 20_000_000)

    def test_a_rehearsal_is_never_called_an_owner_apk(self):
        with self.rehearsal():
            self.assertEqual(self.main("sign", "--rehearsal")[0], 0)
            code, said = self.main("verify", "--rehearsal")
        self.assertEqual(code, 0, said)
        for text in (said, (self.dir / "summary").read_text()):
            self.assertIn("REHEARSAL", text)
            self.assertNotIn("Owner test APK", text)
            self.assertNotIn("Hand this APK out", text)

    def test_alignment_problem(self):
        with mock.patch.object(
            sign_mock.check_apk_native, "check", return_value=["not 16 KB"]
        ):
            self.refused("not 16 KB")

    def test_no_build_tools(self):
        shutil.rmtree(self.tools)
        with self.assertRaisesRegex(sign_mock.Failed, sign_mock.BUILD_TOOLS):
            sign_mock.build_tool("apksigner")


class PinTest(unittest.TestCase):
    def test_build_tools_are_the_apps(self):
        text = (ROOT / "app/android/app/build.gradle.kts").read_text()
        self.assertIn(f'buildToolsVersion = "{sign_mock.BUILD_TOOLS}"', text)

    def test_package_is_the_mock_one(self):
        import emulator_smoke

        self.assertEqual(
            emulator_smoke.PACKAGES, sign_mock.check_apk_manifest.PACKAGES
        )
        self.assertEqual(emulator_smoke.PACKAGE, emulator_smoke.PACKAGES["mock"])


class WorkflowTest(unittest.TestCase):
    """What keeps the key safe in .github/workflows/android.yml."""

    text = (ROOT / ".github/workflows/android.yml").read_text(encoding="utf-8")

    def job(self, name):
        return re.search(rf"^  {name}:\n(.*?)(?=^  [\w-]+:\n|\Z)", self.text, re.M | re.S)[1]

    def test_only_main_by_push_or_by_hand_with_the_switch_on_signs(self):
        job = self.job("sign-mock")
        condition = re.search(r"^    if: (.*)$", job, re.M)[1]
        self.assertEqual(
            condition,
            "(github.event_name == 'push' || github.event_name == "
            "'workflow_dispatch') && github.ref == 'refs/heads/main' "
            "&& vars.MOCK_SIGNING == 'on'",
        )
        # The expression, read as Python, for every kind of run.
        python = condition.replace("||", "or").replace("&&", "and")
        for name in ("github.event_name", "github.ref", "vars.MOCK_SIGNING"):
            python = python.replace(name, name.replace(".", "_"))
        main, other = "refs/heads/main", "refs/heads/feature"
        for event, ref, switch, signs in (
            ("push", main, "on", True),
            ("workflow_dispatch", main, "on", True),
            ("workflow_dispatch", other, "on", False),
            ("workflow_dispatch", "refs/tags/main", "on", False),
            ("workflow_dispatch", main, "", False),
            ("push", other, "on", False),
            ("pull_request", "refs/pull/1/merge", "on", False),
            ("pull_request", main, "on", False),
        ):
            values = {
                "github_event_name": event,
                "github_ref": ref,
                "vars_MOCK_SIGNING": switch,
            }
            self.assertEqual(eval(python, {}, values), signs, (event, ref, switch))
        # By hand: offered, with nothing to type in.
        self.assertRegex(self.text, r"(?m)^  workflow_dispatch:\n(?=\S)")
        self.assertIn("needs: [apk, emulator, upgrade-rehearsal]", job)
        self.assertIn("environment: mock-signing", job)
        for trigger in ("pull_request_target", "workflow_run", "inputs:"):
            self.assertNotIn(trigger, self.text)

    def test_nothing_is_built_or_cached_where_the_secrets_are(self):
        code = re.sub(r"^\s*#.*$", "", self.job("sign-mock"), flags=re.M)
        self.assertNotRegex(code, r"(?i)gradle|flutter|pip |npm|actions/cache|set -x")
        for action in re.findall(r"uses: (\S+)", code):
            self.assertRegex(action, r"@[0-9a-f]{40}$")

    def test_the_secrets_are_in_one_step_of_one_job(self):
        self.assertEqual(len(re.findall(r"secrets\.[A-Z]", self.text)), 2)
        steps = self.job("sign-mock").split("\n      - ")
        self.assertEqual(sum("secrets.MOCK_" in step for step in steps), 1)

    def test_the_rehearsal_runs_on_pull_requests_without_secrets(self):
        job = self.job("upgrade-rehearsal")
        for banned in ("secrets.", "environment:", "vars.", "\n    if:", "GH_TOKEN"):
            self.assertNotIn(banned, job)
        self.assertIn("    needs: apk\n", job)
        self.assertIn("permissions:\n      contents: read\n    strategy:", job)
        self.assertIn("tool/start_emulator.sh 27 ", job)
        self.assertIn('upgrade_check.py run --rehearsal --flavor "$FLAVOR"', job)
        self.assertIn(
            "fail-fast: false\n      matrix:\n        flavor: [mock, bazaar, myket]\n",
            job,
        )
        # The key is gone when the signing step ends, before the emulator.
        self.assertIn('trap \'rm -rf "$work"\' EXIT', job)
        self.assertLess(job.index("make_mock_key.sh"), job.index("start_emulator.sh"))
        uploads = re.sub(r"(?m)^\s*#.*$", "", job).split("actions/upload-artifact")[1:]
        self.assertEqual(len(uploads), 1)
        self.assertIn("!**/*.apk", uploads[0])
        self.assertNotIn("signed", uploads[0])

    def test_no_download_pattern_takes_the_rehearsal_artifacts(self):
        names = re.findall(r"name: (rehearsal-\S+?)-\$\{\{", self.text)
        patterns = re.findall(r"pattern: (\S+?)-\$\{\{", self.text)
        self.assertEqual(len(patterns), 2)
        self.assertIn("rehearsal-apk", " ".join(names))
        for name in names:
            for pattern in patterns:
                self.assertFalse(fnmatch.fnmatch(f"{name}-x", f"{pattern}-x"), name)

    def test_no_store_apk_leaves_the_jobs_that_sign(self):
        # The real signing job and the update of its APKs stay mock only.
        for name in ("sign-mock", "upgrade"):
            job = self.job(name)
            for banned in ("--flavor", "--rehearsal", "bazaar", "myket", "matrix.flavor"):
                self.assertNotIn(banned, job)
        self.assertIn("name: owner-apk-mock-${{", self.job("sign-mock"))
        self.assertEqual(self.text.count("name: owner-apk-"), 2)  # up and down

    def test_every_apk_build_has_the_build_number(self):
        builds = self.text.split("flutter build apk")[1:]
        self.assertEqual(
            [
                re.search(r'--build-number="([^"]*)"', b.split("--dart-define")[0])[1]
                for b in builds
            ],
            # The last is the adtest job's.
            ["$BUILD_NUMBER", "$((BUILD_NUMBER + 1))", "$BUILD_NUMBER", "$BUILD_NUMBER"],
        )
        self.assertIn('--build-number "$BUILD_NUMBER"', self.job("private-cases"))
        self.assertIn("BUILD_NUMBER: ${{ github.run_number }}", self.text)

    def test_no_expression_inside_the_new_jobs_scripts(self):
        for job in ("sign-mock", "upgrade", "upgrade-rehearsal"):
            for block in re.findall(r"run: \|?(.*?)(?=\n      - |\Z)", self.job(job), re.S):
                self.assertNotIn("${{", block)


BUILD_TOOLS_DIR = pathlib.Path(os.environ.get("ANDROID_HOME", "/nonexistent")) / (
    f"build-tools/{sign_mock.BUILD_TOOLS}"
)
PLATFORM = BUILD_TOOLS_DIR.parent.parent / "platforms/android-36/android.jar"
MANIFEST = (
    '<manifest xmlns:android="http://schemas.android.com/apk/res/android" '
    'package="ir.gameone.game_app.mock" android:versionCode="{}" '
    'android:versionName="0.1.0"><uses-sdk android:minSdkVersion="24" '
    'android:targetSdkVersion="36"/><application android:hasCode="false">'
    '<meta-data android:name="ir.gameone.game_app.BUILD_COMMIT" '
    f'android:value="{SHA}"/>'
    '<meta-data android:name="ir.gameone.game_app.STORE_FLAVOR" '
    'android:value="mock"/></application></manifest>'
)


@unittest.skipUnless(
    all((BUILD_TOOLS_DIR / n).is_file() for n in ("apksigner", "aapt2", "zipalign"))
    and PLATFORM.is_file(),
    "needs the Android build tools and platform",
)
class RealToolsTest(unittest.TestCase):
    def test_a_throwaway_key_signs_and_verifies(self):
        with tempfile.TemporaryDirectory() as temporary:
            top = pathlib.Path(temporary)
            keys = []
            for name in ("debug", "mock"):
                subprocess.run(
                    ["bash", str(ROOT / "tool/make_mock_key.sh"), str(top / name)],
                    check=True,
                    capture_output=True,
                )
                keys.append(top / name)
            source, out, work = top / "in", top / "out", top / "work"
            source.mkdir()
            work.mkdir()
            for abi, offset in sign_mock.ABIS.items():
                manifest = top / "AndroidManifest.xml"
                manifest.write_text(MANIFEST.format(offset * 1000 + 7))
                apk = source / sign_mock.apk_name(abi)
                subprocess.run(
                    [BUILD_TOOLS_DIR / "aapt2", "link", "--manifest", manifest,
                     "-I", PLATFORM, "-o", apk],
                    check=True,
                )  # fmt: skip
                with zipfile.ZipFile(apk, "a", zipfile.ZIP_DEFLATED) as archive:
                    archive.writestr("assets/a.txt", "a" * 100)
                    archive.writestr(*library(abi))
                # Stands in for the debug signature of a real input.
                subprocess.run(
                    [BUILD_TOOLS_DIR / "apksigner", "sign", "--ks", keys[0] / "mock.p12",
                     "--ks-pass", f"file:{keys[0] / 'keystore.password'}",
                     # Else it leaves an .idsig file beside the APK.
                     "--v4-signing-enabled", "false", apk],
                    check=True,
                )  # fmt: skip
            secrets = {
                "MOCK_KEYSTORE_BASE64": (keys[1] / "keystore.base64").read_text(),
                "MOCK_KEYSTORE_PASSWORD": (keys[1] / "keystore.password").read_text(),
                "MOCK_CERT_SHA256": (keys[1] / "certificate.sha256").read_text(),
                "BUILD_NUMBER": "7",
                "BUILD_SHA": SHA,
            }
            with (
                mock.patch.dict(os.environ, secrets),
                mock.patch.object(sign_mock.check_apk_billing, "check", return_value=[]),
                mock.patch.object(sign_mock.check_apk_native, "check", return_value=[]),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                sign_mock.sign(source, out, work)
                rows = sign_mock.verify(source, out)
            self.assertEqual(len(rows), 3)
            self.rehearse(source, top / "rehearsal", work, secrets, keys[0])
            self.assertEqual(list(work.iterdir()), [])

    def rehearse(self, source, out, work, secrets, other):
        """The real keytool passes the right key and stops another one."""
        values = {
            k.replace("MOCK_", "REHEARSAL_"): v.strip() for k, v in secrets.items()
        }
        wrong = (other / "certificate.sha256").read_text().strip()
        with (
            mock.patch.dict(os.environ, values),
            mock.patch.object(sign_mock.check_apk_billing, "check", return_value=[]),
            mock.patch.object(sign_mock.check_apk_native, "check", return_value=[]),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            with (
                mock.patch.dict(os.environ, {"REHEARSAL_CERT_SHA256": wrong}),
                self.assertRaisesRegex(sign_mock.Failed, "nothing was signed"),
            ):
                sign_mock.sign(source, out, work, rehearsal=True)
            self.assertEqual(list(out.iterdir()), [])
            sign_mock.sign(source, out, work, rehearsal=True)
            self.assertEqual(len(sign_mock.verify(source, out, rehearsal=True)), 3)


if __name__ == "__main__":
    unittest.main()
