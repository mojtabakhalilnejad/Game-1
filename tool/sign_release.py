#!/usr/bin/env python3
"""Signs the two store APKs of one CI run with the owner's release key, on the
owner's own computer (docs/release-signing.md). Never run in CI.

Usage: sign_release.py --in DIR --out DIR --keystore FILE --commit SHA
                       --package ID [--flavor {bazaar|myket}]
                       (--checksums FILE | --sha256-arm64 HEX --sha256-armv7 HEX)
                       --cert-sha256 HEX
                       [--key-alias NAME] [--password-stdin] [--sdk DIR]

--commit must be the build commit in the manifest of both APKs, and
--cert-sha256, the "SHA256:" line of `keytool -list -v`, the certificate of the
key. Both are compared before anything is signed.

--in is the unzipped CI artifact; only its arm64-v8a and armeabi-v7a APKs are
taken. --out must not exist, and appears only when every check has passed.

keytool asks for the keystore password once, to read the certificate, then
apksigner once per APK: three times. The password is never on a command line,
printed or saved. --password-stdin reads it as one line from a pipe instead (a password manager's command line tool, or a test).

Nothing is uploaded or sent. Needs Python 3.11, JDK 17 and the pinned Android
build tools (--sdk or ANDROID_HOME).
"""

import argparse
import hashlib
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

import check_apk_billing
import check_apk_manifest
import check_apk_native
import sign_mock
from sign_mock import Failed

# The certificate of the mock key, which CI holds. It never signs a store build.
MOCK_CERT = "e6a749389b06468d9df4579c1af04c92dbf1a4c66028c22b02420b77aea12f96"
# Version code order: armeabi-v7a is build + 1000, arm64-v8a is build + 2000.
ABIS = ("armeabi-v7a", "arm64-v8a")
FLAVORS = ("bazaar", "myket")
# The alias of the guide's keytool command.
KEY_ALIAS = "release"
# Holds the password for keytool with --password-stdin, in its environment only.
PASSWORD_ENV = "SIGN_RELEASE_STOREPASS"
PAGE_KB = "16"
CHECKSUM_LINE = re.compile(r"(?<![0-9a-fA-F])([0-9a-fA-F]{64})[ \t]+\*?(\S+\.apk)")


def apk_name(abi, flavor):
    return f"app-{abi}-{flavor}-release.apk"


def fingerprint(value, what):
    """64 lowercase hex digits; keytool's colons and capitals are accepted."""
    found = value.strip().replace(":", "").lower()
    if not re.fullmatch(r"[0-9a-f]{64}", found):
        raise Failed(f"{what} is not a SHA-256 value (64 hex digits)")
    return found


def expected_checksums(args):
    """{abi: SHA-256} that the owner gave for the inputs."""
    given = {"arm64-v8a": args.sha256_arm64, "armeabi-v7a": args.sha256_armv7}
    if not args.checksums:
        if not all(given.values()):
            raise Failed("give --checksums, or both --sha256-arm64 and --sha256-armv7")
        return {abi: fingerprint(v, f"the {abi} checksum") for abi, v in given.items()}
    if any(given.values()):
        raise Failed("give --checksums or the --sha256 options, not both")
    # Lines copied from a CI log carry a time and a folder in front.
    text = pathlib.Path(args.checksums).read_text(encoding="utf-8-sig")
    found = {}
    for digest, path in CHECKSUM_LINE.findall(text):
        name = re.split(r"[/\\]", path)[-1]
        if found.setdefault(name, digest.lower()) != digest.lower():
            raise Failed(f"{args.checksums}: two different checksums for {name}")
    missing = [apk_name(a, args.flavor) for a in ABIS]
    missing = [n for n in missing if n not in found]
    if missing:
        raise Failed(f"{args.checksums}: no checksum for {', '.join(missing)}")
    return {abi: found[apk_name(abi, args.flavor)] for abi in ABIS}


def sha256(path):
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def check_keystore(path):
    path = pathlib.Path(path).resolve()
    if not path.is_file():
        raise Failed(f"no keystore file at {path}")
    if any((folder / ".git").exists() for folder in path.parents):
        raise Failed("the keystore is inside a git folder: move it out of it")
    return path


def keytool():
    home = os.environ.get("JAVA_HOME")
    found = shutil.which("keytool", path=os.path.join(home, "bin") if home else None)
    if not found:
        raise Failed("no keytool: install JDK 17 and set JAVA_HOME")
    return found


def check_certificate(keystore, alias, password, expected, folder):
    """Fails unless the key that will sign is the one the owner named. Signs
    nothing. password None: keytool asks for it on the terminal."""
    exported = pathlib.Path(folder, "certificate.der")
    command = [
        keytool(), "-J-Duser.language=en", "-exportcert",
        "-keystore", str(keystore), "-alias", alias, "-file", str(exported),
        *(["-storepass:env", PASSWORD_ENV] if password is not None else []),
    ]  # fmt: skip
    if password is None:
        done = subprocess.run(command)
    else:
        done = subprocess.run(
            command,
            env={**os.environ, PASSWORD_ENV: password},
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=300,
        )
    if done.returncode != 0 or not exported.is_file():
        said = "see above"
        if password is not None:
            said = (done.stdout + done.stderr)[-2000:].replace(password, "***")
        raise Failed(f"keytool could not read the key '{alias}': {said}")
    digest = sha256(exported)
    if digest == MOCK_CERT:
        raise Failed("this is the MOCK key. Never use it for a store")
    said = sign_mock.run(
        [keytool(), "-J-Duser.language=en", "-printcert", "-file", str(exported)]
    )
    if "CN=Android Debug" in said:
        raise Failed("this is an Android debug key. Never use it for a store")
    if digest != expected:
        raise Failed(f"the key's certificate is {digest}, expected {expected}")


def check_input(apk, abi, args):
    """(versionCode, versionName) of a store APK that may be signed."""
    sign_mock.check_code(apk, abi)
    package, code, version = sign_mock.badging(apk)
    if package != args.package:
        raise Failed(f"{apk.name}: package {package}, not {args.package}")
    problems = (
        check_apk_manifest.check(args.flavor, apk, args.commit)
        + check_apk_billing.check(str(apk))
        + check_apk_native.check(str(apk), "compressed")
    )
    if problems:
        raise Failed(f"{apk.name}: {'; '.join(problems)}")
    return code, version


def check_versions(found):
    """One build of one commit: same name, arm64 exactly 1000 above armv7."""
    (old_code, old_name), (new_code, new_name) = (found[abi] for abi in ABIS)
    if old_name != new_name:
        raise Failed(f"versionName differs: {old_name} and {new_name}")
    if new_code - old_code != 1000:
        raise Failed(
            f"versionCode of arm64-v8a ({new_code}) must be that of armeabi-v7a "
            f"({old_code}) plus 1000: take both files from the same run"
        )


def aligned(apk):
    done = subprocess.run(
        [sign_mock.build_tool("zipalign"), "-c", "-P", PAGE_KB, "4", str(apk)],
        capture_output=True,
        timeout=300,
    )
    return done.returncode == 0


def sign_one(source, target, keystore, alias, password):
    """password None: apksigner asks for it on the terminal."""
    command = [
        *sign_mock.apksigner_command(), "sign",
        "--ks", str(keystore),
        "--ks-key-alias", alias,
        *(["--ks-pass", "stdin"] if password is not None else []),
        "--min-sdk-version", str(sign_mock.MIN_SDK),
        "--v1-signing-enabled", "false",
        "--v2-signing-enabled", "true",
        "--v3-signing-enabled", "true",
        "--v4-signing-enabled", "false",
        "--out", str(target), str(source),
    ]  # fmt: skip
    if password is None:
        # The terminal is apksigner's: its prompt and errors show as they are.
        if subprocess.run(command).returncode != 0:
            raise Failed(f"apksigner could not sign {source.name} (see above)")
        return
    done = subprocess.run(
        command,
        input=password + "\n",
        capture_output=True,
        text=True,
        errors="replace",
        timeout=300,
    )
    if done.returncode != 0:
        said = (done.stdout + done.stderr)[-2000:]
        if password:
            said = said.replace(password, "***")
        raise Failed(f"apksigner could not sign {source.name}: {said}")


def check_output(apk, source, expected):
    """The certificate of a signed APK that is safe to publish."""
    digest, names = sign_mock.signer(apk, schemes=("v2", "v3"))
    if digest == MOCK_CERT:
        raise Failed(f"{apk.name}: signed with the MOCK key. Never use it for a store")
    if any("CN=Android Debug" in name for name in names):
        raise Failed(f"{apk.name}: signed with an Android debug key")
    if digest != expected:
        raise Failed(f"{apk.name}: certificate {digest}, expected {expected}")
    if sign_mock.contents(apk) != sign_mock.contents(source):
        raise Failed(f"{apk.name}: the contents differ from the input APK's")
    if not aligned(apk):
        raise Failed(f"{apk.name}: not aligned (zipalign -c)")
    if apk.stat().st_size > sign_mock.MAX_BYTES:
        raise Failed(f"{apk.name}: over {sign_mock.MAX_BYTES} bytes")
    return digest


def report(rows, args):
    lines = [
        f"Commit (read from both APKs): {args.commit}",
        f"Package: {args.package} ({args.flavor})",
        "",
        "| File | Bytes | versionCode | versionName | SHA-256 before | SHA-256 after |",
        "|---|---|---|---|---|---|",
    ]
    lines += [
        "| {file} | {bytes} | {code} | {version} | {before} | {after} |".format(**r)
        for r in rows
    ]
    lines += ["", f"Certificate SHA-256: {rows[0]['certificate']}"]
    return "\n".join(lines) + "\n"


def sign(args):
    """Signs into --out and returns the report, or raises and leaves no --out."""
    if args.sdk:
        os.environ["ANDROID_HOME"] = args.sdk
    # Also ir.gameone.game_app.mock.privatetest (tool/private_cases.py).
    if {"mock", "privatetest"} & set(args.package.split(".")):
        raise Failed("a .mock package is a test build: never sign it for a store")
    args.commit = args.commit.strip().lower()
    if not re.fullmatch(r"[0-9a-f]{40}", args.commit):
        raise Failed("--commit is the full 40-character commit of the CI run")
    wanted = expected_checksums(args)
    expected = fingerprint(args.cert_sha256, "--cert-sha256")
    if expected == MOCK_CERT:
        raise Failed("--cert-sha256 is the MOCK certificate: never for a store")
    for name in ("apksigner", "aapt2", "zipalign"):
        sign_mock.build_tool(name)
    keytool()
    keystore = check_keystore(args.keystore)
    out = pathlib.Path(args.out).resolve()
    if os.path.lexists(out):
        raise Failed(f"{out} already exists: nothing is overwritten, name a new one")
    if args.password_stdin and sys.stdin.isatty():
        raise Failed("--password-stdin would show what you type: leave it out")
    if not args.password_stdin and not sys.stdin.isatty():
        raise Failed("no terminal to ask for the password (on Windows use PowerShell)")
    out.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix=".signing-", dir=out.parent) as folder:
        inputs, signed = pathlib.Path(folder, "in"), pathlib.Path(folder, "signed")
        inputs.mkdir()
        signed.mkdir()
        apks, versions = {}, {}
        # Copies, so that what was checked is what gets signed.
        for abi in ABIS:
            name = apk_name(abi, args.flavor)
            original = pathlib.Path(args.source) / name
            if not original.is_file():
                raise Failed(f"no {name} in {args.source}")
            apks[abi] = inputs / name
            shutil.copyfile(original, apks[abi])
            if sha256(apks[abi]) != wanted[abi]:
                raise Failed(f"{name}: SHA-256 is not the one you gave. Download again")
        for abi, apk in apks.items():
            versions[abi] = check_input(apk, abi, args)
        check_versions(versions)

        password = None
        if args.password_stdin:
            password = sys.stdin.readline().rstrip("\r\n")
            if not password:
                raise Failed("--password-stdin: no password on standard input")
        check_certificate(keystore, args.key_alias, password, expected, folder)
        rows = []
        for abi, apk in apks.items():
            ready = apk
            if not aligned(apk):
                ready = inputs / f"aligned-{apk.name}"
                sign_mock.run(
                    [sign_mock.build_tool("zipalign"), "-P", PAGE_KB, "4",
                     str(apk), str(ready)]
                )  # fmt: skip
            target = signed / apk.name
            print(f"Signing {apk.name}", flush=True)
            sign_one(ready, target, keystore, args.key_alias, password)
            certificate = check_output(target, apk, expected)
            if rows and certificate != rows[0]["certificate"]:
                raise Failed("the two APKs have different certificates")
            code, version = versions[abi]
            rows.append(
                {
                    "file": apk.name,
                    "bytes": target.stat().st_size,
                    "code": code,
                    "version": version,
                    "before": wanted[abi],
                    "after": sha256(target),
                    "certificate": certificate,
                }
            )
        text = report(rows, args)
        (signed / "release-checksums.txt").write_text(text, encoding="utf-8")
        if os.path.lexists(out):
            raise Failed(f"{out} appeared meanwhile: nothing is overwritten")
        signed.rename(out)
    return text


def parser():
    found = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    found.add_argument("--in", dest="source", required=True)
    found.add_argument("--out", required=True)
    found.add_argument("--keystore", required=True)
    found.add_argument("--commit", required=True)
    found.add_argument("--package", required=True)
    found.add_argument("--flavor", choices=FLAVORS, default="bazaar")
    found.add_argument("--checksums")
    found.add_argument("--sha256-arm64")
    found.add_argument("--sha256-armv7")
    found.add_argument("--cert-sha256", required=True)
    found.add_argument("--key-alias", default=KEY_ALIAS)
    found.add_argument("--password-stdin", action="store_true")
    found.add_argument("--sdk")
    return found


def main(argv=None):
    if sys.version_info < (3, 11):
        print("FAIL: Python 3.11 or newer is needed", file=sys.stderr)
        return 1
    args = parser().parse_args(argv)
    try:
        text = sign(args)
    except KeyboardInterrupt:
        print("\nStopped. Nothing was written.", file=sys.stderr)
        return 1
    except (Failed, OSError, ValueError, zipfile.BadZipFile,
            subprocess.TimeoutExpired) as error:  # fmt: skip
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    print()
    print(text, end="")
    print(f"\nSigned files and this table are in {pathlib.Path(args.out).resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
