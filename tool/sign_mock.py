#!/usr/bin/env python3
"""Signs the mock APKs of one CI run with the fixed mock-only key, and checks
the result (docs/mock-signing.md). Never a release key, never a store flavor.

Usage: sign_mock.py sign   --in DIR --out DIR --work DIR [--rehearsal]
       sign_mock.py verify --in DIR --out DIR [--rehearsal]

sign reads MOCK_KEYSTORE_BASE64 and MOCK_KEYSTORE_PASSWORD from the
environment. The keystore is written into --work, readable by this user alone,
and removed before the script ends. The password reaches apksigner through the
environment, never on a command line. Before the key is written, every input
must be a mock APK: no store's billing SDK, the mock applicationId and the
versionCode of BUILD_NUMBER.

verify needs no secret. It reads MOCK_CERT_SHA256 (the expected certificate)
and BUILD_NUMBER, and fails unless every signed APK is the input APK of the same
name, signed once, by that certificate, and at most 20,000,000 bytes. With
GITHUB_STEP_SUMMARY set it adds a table there.

--rehearsal is for the CI job that signs with a key it made and throws away: the
output says REHEARSAL and never calls the result an owner APK.

Both use apksigner, aapt2 and zipalign of the pinned build tools under
ANDROID_HOME.
"""

import argparse
import base64
import binascii
import hashlib
import os
import pathlib
import re
import signal
import subprocess
import sys
import zipfile

import check_apk_billing
import check_apk_native

# As buildToolsVersion in app/android/app/build.gradle.kts (checked by the test).
BUILD_TOOLS = "36.0.0"
PACKAGE = "ir.gameone.game_app.mock"
KEY_ALIAS = "mock"
MIN_SDK = 24
# The APK size limit of the app: 20 MB, with 1 MB = 1,000,000 bytes.
MAX_BYTES = 20_000_000
# What Flutter adds to the version code of a split APK, times 1000.
ABIS = {"armeabi-v7a": 1, "arm64-v8a": 2, "x86_64": 4}
SECRETS = ("MOCK_KEYSTORE_BASE64", "MOCK_KEYSTORE_PASSWORD")
# The files of an old-style (v1) signature. Everything else must not change.
SIGNATURE_ENTRY = re.compile(r"META-INF/(MANIFEST\.MF|[^/]+\.(SF|RSA|DSA|EC))")
CERT_LINE = re.compile(r"^(.*?)\bcertificate SHA-256 digest: ([0-9a-f]{64})\s*$", re.M)
DN_LINE = re.compile(r"^(.*?)\bcertificate DN: (.*?)\s*$", re.M)


class Failed(Exception):
    pass


def apk_name(abi):
    return f"app-{abi}-mock-release.apk"


def build_tool(name):
    home = os.environ.get("ANDROID_HOME")
    path = pathlib.Path(home or "") / "build-tools" / BUILD_TOOLS / name
    if not home or not path.is_file():
        raise Failed(f"no {name} of build tools {BUILD_TOOLS} under ANDROID_HOME")
    return str(path)


def clean_environment():
    """This environment without the secrets."""
    return {k: v for k, v in os.environ.items() if k not in SECRETS}


def run(args, env=None):
    """The output of a tool; raises with what it said if it fails."""
    done = subprocess.run(
        args,
        capture_output=True,
        text=True,
        errors="replace",
        env=clean_environment() if env is None else env,
        timeout=300,
    )
    if done.returncode != 0:
        said = (done.stdout + done.stderr)[-2000:]
        password = (env or {}).get("MOCK_KEYSTORE_PASSWORD")
        if password:
            said = said.replace(password, "***")
        name = pathlib.Path(args[0]).name
        raise Failed(f"{name} {args[1]} failed, exit {done.returncode}: {said}")
    return done.stdout


def inputs(folder):
    """The three mock APKs, and nothing else, of a folder."""
    expected = sorted(map(apk_name, ABIS))
    found = sorted(p.name for p in pathlib.Path(folder).iterdir())
    if found != expected:
        raise Failed(f"{folder} must hold exactly {expected}, it holds {found}")
    return {abi: pathlib.Path(folder) / apk_name(abi) for abi in ABIS}


def signer(apk):
    """(certificate SHA-256, DNs) of an APK that verifies with a v2 signature or
    newer for minSdk, and has exactly one signer."""
    said = run(
        [build_tool("apksigner"), "verify", "--verbose", "--print-certs",
         "--min-sdk-version", str(MIN_SDK), str(apk)]
    )  # fmt: skip
    lines = said.splitlines()
    if not any(
        re.fullmatch(r"Verified using v2 scheme \(.*\): true", line) for line in lines
    ):
        raise Failed(f"{apk.name}: no v2 signature")
    if "Number of signers: 1" not in lines:
        raise Failed(f"{apk.name}: not exactly one signer")
    # A source stamp is not the app's signer.
    digests = {d for who, d in CERT_LINE.findall(said) if "Source Stamp" not in who}
    if len(digests) != 1:
        raise Failed(f"{apk.name}: {len(digests)} signer certificates")
    names = [n for who, n in DN_LINE.findall(said) if "Source Stamp" not in who]
    if not names:
        raise Failed(f"{apk.name}: apksigner named no certificate")
    return digests.pop(), names


def badging(apk):
    """(package, versionCode, versionName) as aapt2 reads them."""
    said = run([build_tool("aapt2"), "dump", "badging", str(apk)])
    match = re.search(
        r"^package: name='([^']*)' versionCode='(\d+)' versionName='([^']*)'", said, re.M
    )
    if not match:
        raise Failed(f"{apk.name}: aapt2 names no package and version")
    return match[1], int(match[2]), match[3]


def build_number():
    value = os.environ.get("BUILD_NUMBER", "")
    if not value.isdecimal():
        raise Failed("BUILD_NUMBER is not set")
    return int(value)


def check_identity(apk, abi, number):
    """(versionCode, versionName) of a mock APK of this build, or raises."""
    package, code, version = badging(apk)
    if package != PACKAGE:
        raise Failed(f"{apk.name}: package {package}, not {PACKAGE}")
    wanted = ABIS[abi] * 1000 + number
    if code != wanted:
        raise Failed(f"{apk.name}: versionCode {code}, expected {wanted}")
    return code, version


def contents(apk):
    """Every entry but the signature's: name, CRC, size and how it is stored."""
    with zipfile.ZipFile(apk) as archive:
        return sorted(
            (i.filename, i.CRC, i.file_size, i.compress_type)
            for i in archive.infolist()
            if not SIGNATURE_ENTRY.fullmatch(i.filename)
        )


def secret(name):
    value = os.environ.get(name, "").strip()
    if not value:
        raise Failed(f"the secret {name} is not set in the environment mock-signing")
    return value


def stop(number, _frame):
    """A cancelled job: unwind, so that the keystore is removed."""
    raise Failed(f"stopped by signal {number}")


def sign(source, out, work):
    encoded, password = secret(SECRETS[0]), secret(SECRETS[1])
    apks = inputs(source)
    apksigner = build_tool("apksigner")
    number = build_number()
    for abi, apk in apks.items():
        check_apk_billing_of(apk)
        check_identity(apk, abi, number)
    try:
        key = base64.b64decode("".join(encoded.split()), validate=True)
    except (binascii.Error, ValueError):
        raise Failed(f"{SECRETS[0]} is not base64")
    out = pathlib.Path(out)
    out.mkdir(parents=True, exist_ok=True)
    keystore = pathlib.Path(work) / "mock.p12"
    old_mask = os.umask(0o077)
    handlers = {s: signal.signal(s, stop) for s in (signal.SIGINT, signal.SIGTERM)}
    try:
        # O_EXCL: never through a link or into a file that others can read.
        handle = os.open(keystore, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(handle, "wb") as file:
                file.write(key)
            env = {**clean_environment(), "MOCK_KEYSTORE_PASSWORD": password}
            for apk in apks.values():
                run(
                    [apksigner, "sign",
                     "--ks", str(keystore), "--ks-type", "PKCS12",
                     "--ks-key-alias", KEY_ALIAS,
                     "--ks-pass", "env:MOCK_KEYSTORE_PASSWORD",
                     "--key-pass", "env:MOCK_KEYSTORE_PASSWORD",
                     "--min-sdk-version", str(MIN_SDK),
                     "--v1-signing-enabled", "false",
                     "--v2-signing-enabled", "true",
                     "--v3-signing-enabled", "true",
                     "--v4-signing-enabled", "false",
                     "--out", str(out / apk.name), str(apk)],
                    env=env,
                )  # fmt: skip
                print(f"signed {apk.name}")
        finally:
            keystore.unlink(missing_ok=True)
    finally:
        os.umask(old_mask)
        for number, handler in handlers.items():
            signal.signal(number, handler)


def check_apk_billing_of(apk):
    """Only a mock APK without any store's billing SDK is ever signed."""
    problems = check_apk_billing.check("mock", str(apk))
    if problems:
        raise Failed(f"{apk.name}: {'; '.join(problems)}")


def expected_certificate():
    value = os.environ.get("MOCK_CERT_SHA256", "").strip()
    if not re.fullmatch(r"[0-9a-f]{64}", value):
        raise Failed(
            "the repository variable MOCK_CERT_SHA256 is unset or not 64 lowercase "
            "hex digits, as tool/make_mock_key.sh prints it"
        )
    return value


def verify(source, out):
    """Returns one row per APK, or raises at the first thing that is wrong."""
    expected = expected_certificate()
    number = build_number()
    sources, results = inputs(source), inputs(out)
    rows = []
    for abi, apk in results.items():
        digest, names = signer(apk)
        if any("CN=Android Debug" in name for name in names):
            raise Failed(f"{apk.name}: signed with a debug certificate")
        if digest == signer(sources[abi])[0]:
            raise Failed(f"{apk.name}: still the certificate of the debug-signed input")
        if digest != expected:
            raise Failed(
                f"{apk.name}: certificate {digest}, MOCK_CERT_SHA256 is {expected}"
            )
        code, version = check_identity(apk, abi, number)
        size = apk.stat().st_size
        if size > MAX_BYTES:
            raise Failed(f"{apk.name}: {size} bytes, over the limit of {MAX_BYTES}")
        if contents(apk) != contents(sources[abi]):
            raise Failed(f"{apk.name}: the contents differ from the input APK's")
        problems = check_apk_native.check(str(apk), "compressed")
        if problems:
            raise Failed(f"{apk.name}: {'; '.join(problems)}")
        run([build_tool("zipalign"), "-c", "4", str(apk)])
        rows.append(
            {
                "file": apk.name,
                "bytes": size,
                "sha256": hashlib.sha256(apk.read_bytes()).hexdigest(),
                "code": code,
                "version": version,
                "certificate": digest,
            }
        )
    return rows


def summary(rows, rehearsal=False):
    title = "Owner test APK (signed with the mock-only key)"
    if rehearsal:
        title = (
            "REHEARSAL: signed with a throwaway key, not an owner APK, not uploaded"
        )
    lines = [
        f"### {title}",
        "",
        f"Certificate SHA-256: {rows[0]['certificate']}",
        "",
        "| File | Bytes | versionCode | versionName | SHA-256 |",
        "|---|---|---|---|---|",
    ]
    lines += [
        f"| {r['file']} | {r['bytes']} | {r['code']} | {r['version']} | {r['sha256']} |"
        for r in rows
    ]
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("sign", "verify"))
    parser.add_argument("--in", dest="source", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--work")
    parser.add_argument("--rehearsal", action="store_true")
    args = parser.parse_args(argv)
    if args.action == "sign" and not args.work:
        parser.error("sign needs --work")
    try:
        if args.action == "sign":
            if args.rehearsal:
                print("REHEARSAL: signing with a throwaway key")
            sign(args.source, args.out, args.work)
        else:
            text = summary(verify(args.source, args.out), args.rehearsal)
            print(text, end="")
            path = os.environ.get("GITHUB_STEP_SUMMARY")
            if path:
                with open(path, "a", encoding="utf-8") as file:
                    file.write(text)
    except (Failed, OSError, ValueError, zipfile.BadZipFile,
            subprocess.TimeoutExpired) as error:  # fmt: skip
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
