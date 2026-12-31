#!/usr/bin/env python3
"""Signs the mock APKs of one CI run with the fixed mock-only key, and checks
the result (docs/mock-signing.md). Never a release key, and never a store flavor
except in a rehearsal with a throwaway key.

Usage: sign_mock.py sign   --in DIR --out DIR --work DIR [--rehearsal]
       sign_mock.py verify --in DIR --out DIR [--rehearsal]
       either with --rehearsal --flavor bazaar|myket

sign reads MOCK_KEYSTORE_BASE64 and MOCK_KEYSTORE_PASSWORD from the
environment; with --rehearsal it reads REHEARSAL_KEYSTORE_BASE64 and
REHEARSAL_KEYSTORE_PASSWORD instead. The keystore is written into --work, readable by this user alone,
and removed before the script ends. The password reaches apksigner through the
environment, never on a command line. Before the key is written, every input
must be a mock APK of this build: no store's billing SDK, the mock
applicationId, a manifest that check_apk_manifest.py accepts, the versionCode of BUILD_NUMBER, native libraries of its own ABI
only, BUILD_SHA inside that ABI's libapp.so and no entry name twice. A rehearsal
also reads REHEARSAL_CERT_SHA256, and before the first signature keytool reads the
certificate in the keystore: it must be that one and not the fixed mock one.

verify needs no secret. It reads MOCK_CERT_SHA256 (the expected certificate;
with --rehearsal REHEARSAL_CERT_SHA256),
BUILD_NUMBER and BUILD_SHA, checks the same identity again, and fails unless
every signed APK holds what the input APK of the same name holds, is signed
once, by that certificate, and is at most 20,000,000 bytes. With
GITHUB_STEP_SUMMARY set it adds a table there.

--rehearsal is for the CI job that signs with a key it made and throws away: the
output says REHEARSAL and never calls the result an owner APK. A rehearsal is
refused if any MOCK_KEYSTORE_* or MOCK_CERT_SHA256 variable is set, or if its
certificate is the fixed mock one; anything else is refused if a REHEARSAL_*
variable is set.

--flavor is mock unless given. A store flavor is refused without --rehearsal,
before any secret is read. Its APKs get the same checks, with the store's
applicationId; the build commit is read from the manifest alone, as a store build
does not keep it in libapp.so.

Both use apksigner, aapt2 and zipalign of the pinned build tools under
ANDROID_HOME; a rehearsal's sign also uses the JDK's keytool.
"""

import argparse
import base64
import binascii
import collections
import hashlib
import os
import pathlib
import re
import shutil
import signal
import ssl
import subprocess
import sys
import zipfile

import check_apk_billing
import check_apk_manifest
import check_apk_native

# As buildToolsVersion in app/android/app/build.gradle.kts (checked by the test).
BUILD_TOOLS = "36.0.0"
KEY_ALIAS = "mock"
MIN_SDK = 24
# The APK size limit of the app: 20 MB, with 1 MB = 1,000,000 bytes.
MAX_BYTES = 20_000_000
# What Flutter adds to the version code of a split APK, times 1000.
ABIS = {"armeabi-v7a": 1, "arm64-v8a": 2, "x86_64": 4}
SECRETS = ("MOCK_KEYSTORE_BASE64", "MOCK_KEYSTORE_PASSWORD")
REHEARSAL_SECRETS = ("REHEARSAL_KEYSTORE_BASE64", "REHEARSAL_KEYSTORE_PASSWORD")
# The certificate of the fixed mock key: public, and never a rehearsal's.
MOCK_CERT = "e6a749389b06468d9df4579c1af04c92dbf1a4c66028c22b02420b77aea12f96"
# The files of an old-style (v1) signature. Everything else must not change.
SIGNATURE_ENTRY = re.compile(r"META-INF/(MANIFEST\.MF|[^/]+\.(SF|RSA|DSA|EC))")
CERT_LINE = re.compile(r"^(.*?)\bcertificate SHA-256 digest: ([0-9a-f]{64})\s*$", re.M)
DN_LINE = re.compile(r"^(.*?)\bcertificate DN: (.*?)\s*$", re.M)


class Failed(Exception):
    pass


def apk_name(abi, flavor="mock"):
    return f"app-{abi}-{flavor}-release.apk"


def require_rehearsal(flavor, rehearsal):
    """A store APK is signed or checked only with a throwaway key."""
    if flavor != "mock" and not rehearsal:
        raise Failed(f"a {flavor} APK is signed in a rehearsal only")


def check_environment(rehearsal):
    """A rehearsal and the fixed mock key never share an environment."""
    if rehearsal:
        found = sorted(
            n for n in os.environ
            if n.startswith("MOCK_KEYSTORE_") or n == "MOCK_CERT_SHA256"
        )  # fmt: skip
    else:
        found = sorted(n for n in os.environ if n.startswith("REHEARSAL_"))
    if found:
        what = "a rehearsal" if rehearsal else "a run without --rehearsal"
        raise Failed(f"{what} refuses to run with {', '.join(found)} set")


def build_tool(name):
    home = os.environ.get("ANDROID_HOME")
    # On Windows the tools are programs (.exe) or batch files (.bat).
    if os.name == "nt":
        name += ".bat" if name == "apksigner" else ".exe"
    path = pathlib.Path(home or "") / "build-tools" / BUILD_TOOLS / name
    if not home or not path.is_file():
        raise Failed(f"no {name} of build tools {BUILD_TOOLS} under ANDROID_HOME")
    return str(path)


def apksigner_command():
    """How to start apksigner. On Windows its jar is run directly: arguments to
    a batch file are read again by cmd.exe, which breaks on & or ^ in a path."""
    if os.name != "nt":
        return [build_tool("apksigner")]
    jar = pathlib.Path(build_tool("apksigner")).parent / "lib/apksigner.jar"
    home = os.environ.get("JAVA_HOME")
    java = shutil.which("java", path=os.path.join(home, "bin") if home else None)
    if not java or not jar.is_file():
        raise Failed("no java or no apksigner.jar: install JDK 17 and set JAVA_HOME")
    return [java, "-jar", str(jar)]


def clean_environment():
    """This environment without the secrets."""
    return {k: v for k, v in os.environ.items() if k not in SECRETS + REHEARSAL_SECRETS}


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
        for key in (SECRETS[1], REHEARSAL_SECRETS[1]):
            password = (env or {}).get(key)
            if password:
                said = said.replace(password, "***")
        name = pathlib.Path(args[0]).name
        raise Failed(f"{name} {args[1]} failed, exit {done.returncode}: {said}")
    return done.stdout


def inputs(folder, flavor="mock"):
    """The three APKs of the flavor, and nothing else, of a folder."""
    expected = sorted(apk_name(abi, flavor) for abi in ABIS)
    found = sorted(p.name for p in pathlib.Path(folder).iterdir())
    if found != expected:
        raise Failed(f"{folder} must hold exactly {expected}, it holds {found}")
    return {abi: pathlib.Path(folder) / apk_name(abi, flavor) for abi in ABIS}


def signer(apk, schemes=("v2",)):
    """(certificate SHA-256, DNs) of an APK that verifies for minSdk, carries
    a signature of every scheme named, and has exactly one signer."""
    said = run(
        [*apksigner_command(), "verify", "--verbose", "--print-certs",
         "--min-sdk-version", str(MIN_SDK), str(apk)]
    )  # fmt: skip
    lines = said.splitlines()
    for scheme in schemes:
        pattern = rf"Verified using {scheme} scheme \(.*\): true"
        if not any(re.fullmatch(pattern, line) for line in lines):
            raise Failed(f"{apk.name}: no {scheme} signature")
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


def build_sha():
    value = os.environ.get("BUILD_SHA", "")
    if not re.fullmatch(r"[0-9a-f]{40}", value):
        raise Failed("BUILD_SHA is not set to 40 lowercase hex digits")
    return value


def entries(apk, archive):
    """The entries of an open APK; no name may be there twice."""
    found = archive.infolist()
    counts = collections.Counter(i.filename for i in found)
    repeated = sorted(name for name, count in counts.items() if count > 1)
    if repeated:
        raise Failed(f"{apk.name}: duplicate ZIP entries: {repeated[:3]}")
    return found


def check_code(apk, abi, sha=None):
    """Native libraries of this ABI only, no entry twice and, with sha, the
    commit compiled into the app: --dart-define=GIT_SHA is a const string, kept
    as ASCII bytes in libapp.so. Only the mock app reads it; a store build drops
    it."""
    with zipfile.ZipFile(apk) as archive:
        names = [i.filename for i in entries(apk, archive)]
        abis = sorted({n.split("/")[1] for n in names if n.startswith("lib/")})
        if abis != [abi]:
            raise Failed(f"{apk.name}: native libraries for {abis}, not {[abi]}")
        library = f"lib/{abi}/libapp.so"
        if library not in names:
            raise Failed(f"{apk.name}: no {library}")
        if sha and sha.encode("ascii") not in archive.read(library):
            raise Failed(f"{apk.name}: {library} does not name BUILD_SHA {sha}")


def check_manifest(apk, flavor, sha):
    """The merged manifest: the flavor marker and, the only place for a store
    flavor, the build commit."""
    said = run(
        [build_tool("aapt2"), "dump", "xmltree",
         "--file", "AndroidManifest.xml", str(apk)]
    )  # fmt: skip
    problems = check_apk_manifest.problems_in(flavor, said, sha)
    if problems:
        raise Failed(f"{apk.name}: {'; '.join(problems)}")


def check_identity(apk, abi, number, sha, flavor="mock"):
    """(versionCode, versionName) of this build's APK of the flavor, or raises."""
    check_code(apk, abi, sha if flavor == "mock" else None)
    package, code, version = badging(apk)
    wanted_package = check_apk_manifest.PACKAGES[flavor]
    if package != wanted_package:
        raise Failed(f"{apk.name}: package {package}, not {wanted_package}")
    check_manifest(apk, flavor, sha)
    wanted = ABIS[abi] * 1000 + number
    if code != wanted:
        raise Failed(f"{apk.name}: versionCode {code}, expected {wanted}")
    return code, version


def contents(apk):
    """Every entry but the signature's: name, SHA-256 of its uncompressed bytes,
    size and how it is stored."""
    with zipfile.ZipFile(apk) as archive:
        found = []
        for info in entries(apk, archive):
            if SIGNATURE_ENTRY.fullmatch(info.filename):
                continue
            with archive.open(info) as file:
                digest = hashlib.file_digest(file, "sha256").hexdigest()
            found.append((info.filename, digest, info.file_size, info.compress_type))
    return sorted(found)


def secret(name):
    value = os.environ.get(name, "").strip()
    if not value:
        raise Failed(f"the secret {name} is not set in the environment mock-signing")
    return value


def stop(number, _frame):
    """A cancelled job: unwind, so that the keystore is removed."""
    raise Failed(f"stopped by signal {number}")


def keytool():
    home = os.environ.get("JAVA_HOME")
    found = shutil.which("keytool", path=os.path.join(home, "bin") if home else None)
    if not found:
        raise Failed("no keytool: install JDK 17 and set JAVA_HOME")
    return found


def check_rehearsal_key(keystore, expected, env):
    """Fails unless the certificate that would sign is the expected throwaway
    one. Signs nothing; keytool takes the password from env."""
    pem = run(
        [keytool(), "-exportcert", "-rfc", "-J-Duser.language=en",
         "-keystore", str(keystore), "-storetype", "PKCS12", "-alias", KEY_ALIAS,
         "-storepass:env", REHEARSAL_SECRETS[1]],
        env=env,
    )  # fmt: skip
    found = re.search(
        r"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----", pem, re.S
    )
    if not found:
        raise Failed("keytool printed no certificate")
    digest = hashlib.sha256(ssl.PEM_cert_to_DER_cert(found[0])).hexdigest()
    if digest == MOCK_CERT:
        raise Failed("a rehearsal was given the fixed mock key; nothing was signed")
    if digest != expected:
        raise Failed(
            f"the rehearsal key's certificate is {digest}, expected {expected}; "
            "nothing was signed"
        )


def sign(source, out, work, flavor="mock", rehearsal=False):
    require_rehearsal(flavor, rehearsal)
    check_environment(rehearsal)
    expected = expected_certificate(True) if rehearsal else None
    names = REHEARSAL_SECRETS if rehearsal else SECRETS
    encoded, password = secret(names[0]), secret(names[1])
    apks = inputs(source, flavor)
    apksigner = build_tool("apksigner")
    number, sha = build_number(), build_sha()
    for abi, apk in apks.items():
        check_apk_billing_of(apk, flavor)
        check_identity(apk, abi, number, sha, flavor)
    try:
        key = base64.b64decode("".join(encoded.split()), validate=True)
    except (binascii.Error, ValueError):
        raise Failed(f"{names[0]} is not base64")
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
            env = {**clean_environment(), names[1]: password}
            if rehearsal:
                check_rehearsal_key(keystore, expected, env)
            for apk in apks.values():
                run(
                    [apksigner, "sign",
                     "--ks", str(keystore), "--ks-type", "PKCS12",
                     "--ks-key-alias", KEY_ALIAS,
                     "--ks-pass", f"env:{names[1]}",
                     "--key-pass", f"env:{names[1]}",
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


def check_apk_billing_of(apk, flavor):
    """Only an APK without any store's billing SDK is ever signed. The ad SDK of
    a store flavor names the two store apps (check_apk_billing.py)."""
    problems = check_apk_billing.check(str(apk), flavor != "mock")
    if problems:
        raise Failed(f"{apk.name}: {'; '.join(problems)}")


def expected_certificate(rehearsal=False):
    check_environment(rehearsal)
    if rehearsal:
        value = os.environ.get("REHEARSAL_CERT_SHA256", "").strip()
        if not re.fullmatch(r"[0-9a-f]{64}", value):
            raise Failed("REHEARSAL_CERT_SHA256 is unset or not 64 lowercase hex digits")
        if value == MOCK_CERT:
            raise Failed("a rehearsal must not use the fixed mock certificate")
        return value
    value = os.environ.get("MOCK_CERT_SHA256", "").strip()
    if not re.fullmatch(r"[0-9a-f]{64}", value):
        raise Failed(
            "the repository variable MOCK_CERT_SHA256 is unset or not 64 lowercase "
            "hex digits, as tool/make_mock_key.sh prints it"
        )
    return value


def verify(source, out, flavor="mock", rehearsal=False):
    """Returns one row per APK, or raises at the first thing that is wrong."""
    require_rehearsal(flavor, rehearsal)
    expected = expected_certificate(rehearsal)
    number, sha = build_number(), build_sha()
    sources, results = inputs(source, flavor), inputs(out, flavor)
    rows = []
    for abi, apk in results.items():
        digest, names = signer(apk)
        if any("CN=Android Debug" in name for name in names):
            raise Failed(f"{apk.name}: signed with a debug certificate")
        if digest == signer(sources[abi])[0]:
            raise Failed(f"{apk.name}: still the certificate of the debug-signed input")
        if digest != expected:
            raise Failed(
                f"{apk.name}: certificate {digest}, expected {expected}"
            )
        code, version = check_identity(apk, abi, number, sha, flavor)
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


# The artifact is uploaded before the job upgrade has run.
HAND_OUT = (
    "Not yet checked by the job upgrade. Hand this APK out only if the whole run "
    'is green and upgrade says PASS, not "NOT checked". The first run, and the '
    "first after a key change, are bootstrap only (docs/mock-signing.md)."
)


def summary(rows, rehearsal=False):
    title = "Owner test APK (signed with the mock-only key)"
    if rehearsal:
        title = (
            "REHEARSAL: signed with a throwaway key, not an owner APK, not uploaded"
        )
    lines = [
        f"### {title}",
        "",
        *([] if rehearsal else [HAND_OUT, ""]),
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
    parser.add_argument("--flavor", choices=tuple(check_apk_manifest.PACKAGES),
                        default="mock", help="a store flavor needs --rehearsal")
    args = parser.parse_args(argv)
    if args.action == "sign" and not args.work:
        parser.error("sign needs --work")
    try:
        if args.action == "sign":
            if args.rehearsal:
                print("REHEARSAL: signing with a throwaway key")
            sign(args.source, args.out, args.work, args.flavor, args.rehearsal)
        else:
            rows = verify(args.source, args.out, args.flavor, args.rehearsal)
            text = summary(rows, args.rehearsal)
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
