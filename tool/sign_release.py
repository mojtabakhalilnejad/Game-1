#!/usr/bin/env python3
"""Signs the two store APKs of one CI run with the owner's release key, on the
owner's own computer (docs/release-signing.md). Never run in CI.

Usage: sign_release.py --in DIR --out DIR --keystore FILE --commit SHA
                       --package ID [--flavor {bazaar|myket}]
                       (--checksums FILE | --sha256-arm64 HEX --sha256-armv7 HEX)
                       --cert-sha256 HEX
                       [--key-alias NAME] [--password-stdin] [--sdk DIR]
                       [--private FOLDER [--private-folder-checked]]

--commit must be the build commit in the manifest of both APKs, and
--cert-sha256, the "SHA256:" line of `keytool -list -v`, the certificate of the
key. Both are compared before anything is signed.

Every case inside both APKs must be recorded as published, with exactly these
files, in scenarios/<case>/published.json of this copy of the repository
(docs/scenario-authoring.md, "Published versions"). Both APKs must hold the same
cases, those packages/bundled_cases lists and no other, and its access.json as it
is here. Every record needs its save set, saves/<case>/<version>.saves.gz, and a
store flavor without a real ad provider may lock no case. No option skips this.

Both APKs must hold the ad SDK with exactly the ids that ads.properties of the
--private folder names for the flavor, and nothing of the mock or the ad test
build. A placeholder or a test id is never signed, so a build without --private,
or of public CI, is refused.

This copy of the repository stands for the source of --commit: the ZIP of that
commit, trusted as it is, or a git checkout, which must be clean and at it. That
is no proof that a record was reviewed or merged.

--private FOLDER is for a build with private cases (docs/private-cases.md): their
registers, save sets (FOLDER/saves), case list and access.json come from FOLDER,
a committed git tree whose engine.sha is --commit. Only their case ids are
printed, and never an ad id. Its access.json must lock every case but case 1.
--out is then made readable by its owner only, and refused in a git, synced or
shared folder or through a symlink (tool/private_output.py); on Windows it needs
--private-folder-checked (docs/private-cases.md).

--in is the unzipped CI artifact; only its arm64-v8a and armeabi-v7a APKs are
taken. --out must not exist, and appears only when every check has passed.

keytool asks for the keystore password once, to read the certificate, then
apksigner once per APK: three times. The password is never on a command line,
printed or saved. --password-stdin reads it as one line from a pipe instead (a password manager's command line tool, or a test).

Nothing is uploaded or sent. Needs Python 3.11, JDK 17 and the pinned Android
build tools (--sdk or ANDROID_HOME).
"""

import argparse
import contextlib
import hashlib
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

import check_access
import check_apk_ads
import check_apk_billing
import check_apk_cases
import check_apk_manifest
import check_apk_native
import check_apk_stand_in
import private_cases
import private_output
import sign_mock
from sign_mock import Failed, keytool

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tools/validator"))
import published  # noqa: E402

# The certificate of the mock key, which CI holds. It never signs a store build.
MOCK_CERT = sign_mock.MOCK_CERT
# Version code order: armeabi-v7a is build + 1000, arm64-v8a is build + 2000.
ABIS = ("armeabi-v7a", "arm64-v8a")
FLAVORS = ("bazaar", "myket")
# The alias of the guide's keytool command.
KEY_ALIAS = "release"
# Holds the password for keytool with --password-stdin, in its environment only.
PASSWORD_ENV = "SIGN_RELEASE_STOREPASS"
PAGE_KB = "16"
CHECKSUM_LINE = re.compile(r"(?<![0-9a-fA-F])([0-9a-fA-F]{64})[ \t]+\*?(\S+\.apk)")
# The cases of the copy of the repository this script is in. Tests replace it.
SCENARIOS = published.SCENARIOS
# The package that lists the cases; it is not one and holds only this file.
CASE_LIST, ACCESS = "bundled_cases", "access.json"
SAME_RUN = "take both APKs from the same run, and the script from the ZIP of its commit"
# What a private folder gives a build; each file of it must be committed.
PRIVATE_PARTS = ("engine.sha", "cases", CASE_LIST, "saves", private_cases.ADS)


class Safe(Failed):
    """A message that names nothing private."""


@contextlib.contextmanager
def withheld(private, what):
    """With [private], an error that may quote private files is not shown."""
    try:
        yield
    except Safe:
        raise
    except Exception:
        if not private:
            raise
        raise Safe(
            f"{what} failed. The details are not shown, as they can name private "
            "files: run tool/private_cases.py and published.py check on the folder"
        ) from None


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


def apk_cases(apk):
    """({package: {path: bytes}} of the cases in [apk], its access.json or None).
    A case package is one named case_* or holding any case.json."""
    packages = {}
    with zipfile.ZipFile(apk) as archive:
        for name, package, rest, info in check_apk_cases.package_entries(archive):
            files = packages.setdefault(package, {})
            if rest in files:
                raise Failed(f"{apk.name}: twice in the APK: {name}")
            files[rest] = info
        listing = packages.pop(CASE_LIST, {})
        extra = sorted(listing.keys() - {ACCESS})
        if extra:
            raise Failed(f"{apk.name}: {CASE_LIST} holds more than {ACCESS}: {extra}")
        access = archive.read(listing[ACCESS]) if ACCESS in listing else None
        cases = {
            package: {path: archive.read(info) for path, info in files.items()}
            for package, files in sorted(packages.items())
            if package.startswith("case_")
            or any(path.endswith("case.json") for path in files)
        }
        return cases, access


def case_folders():
    """{pubspec name: folder} of the cases under SCENARIOS."""
    found = {}
    for folder in sorted(SCENARIOS.iterdir()):
        if folder.is_symlink() or not (folder / "pubspec.yaml").is_file():
            continue
        name = check_apk_cases.package_name(folder)
        if found.setdefault(name, folder) != folder:
            raise Failed(f"two cases under {SCENARIOS} are named {name}")
    return found


def publication_problem(folder, files, secret):
    """Why the case with these APK [files] may not be released, or None. Its
    last record in [folder] must be for its version, with exactly these files,
    and the save set of every record must be beside it. A [secret] case is named
    by its id only."""
    what = f"case {private_cases.case_id(folder) if secret else folder.name}"
    again = "merge, then build again and sign the new build"

    def said(why, detail):
        return f"{what}: {why}" + ("" if secret else detail)

    try:
        if "case.json" not in files:
            return f"{what}: its package has no case.json"
        case = published.parse_json(files["case.json"], "case.json")
        try:
            version = case["case"]["version"]
        except (KeyError, TypeError):
            return f"{what}: case.json in the APK has no version"
        number = published.version_of(version)
        what += f", version {version}"
        records = published.read_register(folder)
        if not records:
            return f"{what} is not recorded as published: record it, {again}"
        last = records[-1]
        if last["version"] != version:
            if published.version_of(last["version"]) < number:
                todo = f"record {version}, {again}"
            else:
                todo = "this build is older: sign a build of the current main"
            return f"{what}: the last record is version {last['version']}; {todo}"
    except published.Refused as error:
        if secret:
            return f"{what}: it cannot be checked"
        return f"{what}: {error}. Correct it, record the version, {again}"
    before = last["files"]
    now = {path: published.sha256(data) for path, data in files.items()}
    differs = [
        f"{path!a} "
        + ("is not in the record" if path not in before else
           "is not in the APK" if path not in now else "changed")
        for path in sorted(before.keys() | now.keys())
        if before.get(path) != now.get(path)
    ]  # fmt: skip
    if differs:
        return said(
            "not the files that were recorded",
            f" ({', '.join(differs)}). A published version never changes: raise "
            f"case.version, merge, record it, {again}",
        )
    saves = published.saves_of(folder.parent, None)
    if sets := [
        problem
        for record in records
        for problem in published.check_record_set(saves, folder.name, record)
    ]:
        return said(
            "the save set in the same commit's ZIP does not match the record",
            f": {'; '.join(sets)}",
        )
    # CI runs this on the public cases; nothing else does on private ones.
    if secret and published.check_case(folder, saves):
        return said("published.py check fails for it: run it on the folder", "")
    return None


def listed_cases():
    """The case packages this copy bundles: the dependencies of bundled_cases."""
    pubspec = SCENARIOS.parent / "packages" / CASE_LIST / "pubspec.yaml"
    try:
        data = private_cases.read_yaml(pubspec)
    except private_cases.Failed as error:
        raise Failed(str(error))
    dependencies = data.get("dependencies")
    if not (
        data.get("name") == CASE_LIST
        and isinstance(dependencies, dict)
        and data.get("flutter") == {"assets": [ACCESS]}
    ):
        raise Failed(
            f"{pubspec}: it must be {CASE_LIST}, list the cases as dependencies and "
            f"declare {ACCESS} as its only asset"
        )
    return set(dependencies)


def check_copy(commit, allowed):
    """Fails if this copy of the repository is known not to be [commit]. A git
    checkout must be at it, with no change but to [allowed]; GitHub names the
    folder of a ZIP after its commit."""
    top = SCENARIOS.parent
    named = re.search(r"-([0-9a-f]{40})$", top.name)
    if named and named[1] != commit:
        raise Failed(f"{top} is the ZIP of commit {named[1]}, not of --commit")
    if not os.path.lexists(top / ".git"):
        return
    try:
        if published.git(top, "rev-parse", "HEAD").decode().strip() != commit:
            raise Failed(f"{top} is not at --commit: use the ZIP of that commit")
        private_cases.check_tree(top, allowed)
    except (published.Refused, private_cases.Failed,
            subprocess.CalledProcessError) as error:  # fmt: skip
        raise Failed(f"{top} is not the source of --commit: {error}")


def check_committed(private):
    """Fails unless what the build takes from [private] is what its HEAD holds."""
    committed = {
        path: ident
        for path, (_, ident) in published.tree(private, "HEAD").items()
        if path.split("/")[0] in PRIVATE_PARTS
    }
    present = {}
    for part in PRIVATE_PARTS:
        path = private / part
        if path.is_dir() and not path.is_symlink():
            for name, file in private_cases.data_files(path, f"{part}/").items():
                if not name.endswith("/"):
                    present[name] = pathlib.Path(file)
        elif os.path.lexists(path):
            present[part] = path
    # Byte for byte, so ignored files and line end conversion are seen too.
    if present.keys() != committed.keys() or any(
        path.is_symlink()
        or published.git(private, "cat-file", "blob", committed[name])
        != path.read_bytes()
        for name, path in present.items()
    ):
        raise Safe("the private folder is not as committed: commit it first")


def build_sources(private, args):
    """Where the cases of the build come from: the folder of each case package,
    the packages the build lists, its access.json and the private packages."""
    if private is None:
        source = SCENARIOS.parent / "packages" / CASE_LIST / ACCESS
        return argparse.Namespace(
            folders=case_folders(), listed=listed_cases(), access=source,
            secret=set(), flavor=args.flavor, ad_ids=None,
        )  # fmt: skip
    with withheld(private, "reading the private folder"):
        cases = private_cases.check_data(private)
        if (private / "engine.sha").read_text(encoding="utf-8").strip() != args.commit:
            raise Safe("engine.sha of the private folder is not --commit")
        check_committed(private)
        one = private_cases.CASE_ONE[0]
        folders = {one: case_folders()[one], **cases}
        return argparse.Namespace(
            folders=folders, listed=set(folders),
            access=private / CASE_LIST / ACCESS,
            secret=set(cases), flavor=args.flavor,
            ad_ids=private_cases.read_ad_ids(private).get(args.flavor),
        )  # fmt: skip


def access_problem(access, cases, build):
    """Why [access], the access.json of an APK, may not be released, or None.
    [cases] are its cases, already checked against their records."""
    source = build.access
    if build.secret:
        name, of = f"the private folder's {CASE_LIST}/{ACCESS}", ""
    else:
        name, of = f"packages/{CASE_LIST}/{ACCESS}", " of this copy"
    if access is None:
        return f"there is no {CASE_LIST}/{ACCESS} in it: {SAME_RUN}"
    if not source.is_file() or access != source.read_bytes():
        return f"its {ACCESS} is not {name}{of}: {SAME_RUN}"
    try:
        ids = {
            published.parse_json(files["case.json"], "case.json")["case"]["id"]
            for files in cases.values()
        }
        # The rules of the build (tool/check_access.py).
        locked = check_access.locked_cases(source, ids)
    except (ValueError, KeyError, TypeError, RecursionError,
            published.Refused) as error:  # fmt: skip
        detail = "" if build.secret else f": {error}"
        return f"{name} is not valid{detail}. Correct it, merge, then build again"
    try:
        check_access.check_provider(build.flavor, locked, SCENARIOS.parent)
    except ValueError as error:
        return f"{name}: {error}"
    if build.secret:
        one = cases[private_cases.CASE_ONE[0]]["case.json"]
        free = published.parse_json(one, "case.json")["case"]["id"]
        others = ids - {free}
        if set(locked) != others:
            return (f"{name} must lock every case but case 1: it locks "
                    f"{len(set(locked) & others)} of {len(others)}")
    return None


def check_published(apk, cases, access, build):
    """Fails unless [cases] are those the build lists, each recorded as
    published as it is, and [access] is its access.json."""
    if not cases:
        raise Safe(f"{apk.name}: no case in it: take the APKs of the CI run")
    folders, listed, problems = build.folders, build.listed, []
    for package, files in cases.items():
        if package not in folders and build.secret:
            problems.append(
                "it holds a case package that the private folder does not list"
            )
        elif package not in folders:
            problems.append(
                "it holds a case package that is no case under scenarios/ of this copy: "
                "take the script from the ZIP of the build commit (for a build "
                "with private cases, give --private)"
            )
        elif package not in listed:
            problems.append(
                f"case package {package!a} is in it, but packages/{CASE_LIST} of this "
                f"copy does not list it: {SAME_RUN}"
            )
        elif problem := publication_problem(
            folders[package], files, package in build.secret
        ):
            problems.append(problem)
    for package in sorted(listed - cases.keys()):
        if package in build.secret:
            what = f"case {private_cases.case_id(folders[package])}"
        else:
            what = f"case package {package!a}"
        problems.append(f"{what} is missing, and {CASE_LIST} lists it: {SAME_RUN}")
    if not problems and (problem := access_problem(access, cases, build)):
        problems.append(problem)
    if problems:
        raise Safe(f"{apk.name}: {'; '.join(problems)}")


def check_releasable(apks, build):
    """Fails unless the two [apks] hold the same cases and access.json, file for
    file, and each may be released (check_published)."""
    held = {apk: apk_cases(apk) for apk in apks}
    first, second = (
        {
            f"{package}/{path}": published.sha256(data)
            for package, files in [*cases.items(), (CASE_LIST, {ACCESS: access})]
            for path, data in files.items()
            if data is not None
        }
        for cases, access in held.values()
    )
    one, other = (apk.name for apk in held)

    def shown(path):
        package = path.split("/")[0]
        if package in build.secret:
            return f"case {private_cases.case_id(build.folders[package])}"
        if package == CASE_LIST or package in build.folders.keys() - build.secret:
            return f"{path!a}"
        # Unknown, so perhaps private: nothing below the package.
        return "an unlisted case"

    differs = dict.fromkeys(
        f"{shown(path)} "
        + (f"is only in {one}" if path not in second else
           f"is only in {other}" if path not in first else "differs")
        for path in sorted(first.keys() | second.keys())
        if first.get(path) != second.get(path)
    )  # fmt: skip
    if differs:
        raise Safe(
            f"{one} and {other} do not hold the same cases ({', '.join(differs)}): "
            f"{SAME_RUN}"
        )
    for apk, (cases, access) in held.items():
        check_published(apk, cases, access, build)


def check_input(apk, abi, args, ad_ids):
    """(versionCode, versionName) of a store APK that may be signed."""
    sign_mock.check_code(apk, abi)
    package, code, version = sign_mock.badging(apk)
    if package != args.package:
        raise Safe(f"{apk.name}: package {package}, not {args.package}")
    # The manifest holds nothing of a case.
    if problems := check_apk_manifest.check(args.flavor, apk, args.commit):
        raise Safe(f"{apk.name}: {'; '.join(problems)}")
    problems = (
        check_apk_billing.check(str(apk), True)
        + check_apk_native.check(str(apk), "compressed")
    )
    if problems:
        raise Failed(f"{apk.name}: {'; '.join(problems)}")
    # These name no case and no id.
    texts = check_apk_stand_in.markers(SCENARIOS.parent)
    if problems := (
        check_apk_ads.check(args.flavor, apk, ad_ids, signing=True)
        + check_apk_stand_in.check(texts, apk, mock=False)
    ):
        raise Safe(f"{apk.name}: {'; '.join(problems)}")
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
    # Also ir.gameone.game_app.mock.privatetest (tool/private_cases.py) and
    # ir.gameone.game_app.adtest, the test build of the ad SDK.
    if {"mock", "privatetest", "adtest"} & set(args.package.split(".")):
        raise Failed("a .mock package or an .adtest one is a test build: "
                     "never sign it for a store")
    store_id = check_apk_manifest.PACKAGES[args.flavor]
    if args.package != store_id:
        raise Failed(f"--package is not the application id of {args.flavor}, {store_id}")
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
    private = pathlib.Path(args.private).resolve() if args.private else None
    keystore = check_keystore(args.keystore)
    # tool/private_cases.py leaves the lock file of its checkout changed.
    check_copy(args.commit, (private_cases.LOCK,) if private else ())
    if private:
        out = private_output.check(args.out, args.private_folder_checked)
    else:
        out = pathlib.Path(args.out).resolve()
    if os.path.lexists(out):
        raise Failed(f"{out} already exists: nothing is overwritten, name a new one")
    if args.password_stdin and sys.stdin.isatty():
        raise Failed("--password-stdin would show what you type: leave it out")
    if not args.password_stdin and not sys.stdin.isatty():
        raise Failed("no terminal to ask for the password (on Windows use PowerShell)")
    if not private:
        out.parent.mkdir(parents=True, exist_ok=True)
    # With private cases nothing made here is for other users.
    with private_output.owner_only() if private else contextlib.nullcontext():
        if private:
            private_output.check(out, args.private_folder_checked)
        return sign_into(args, out, private, keystore, wanted, expected)


def sign_into(args, out, private, keystore, wanted, expected):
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
        build = build_sources(private, args)
        for abi, apk in apks.items():
            with withheld(private, f"checking {apk.name}"):
                versions[abi] = check_input(apk, abi, args, build.ad_ids)
        check_versions(versions)
        with withheld(private, "checking the cases of the APKs"):
            check_releasable(apks.values(), build)

        password = None
        if args.password_stdin:
            password = sys.stdin.readline().rstrip("\r\n")
            if not password:
                raise Failed("--password-stdin: no password on standard input")
        check_certificate(keystore, args.key_alias, password, expected, folder)
        rows = []
        with withheld(private, "signing"):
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
        if private:
            private_output.publish(signed, out)
        elif os.path.lexists(out):
            raise Failed(f"{out} appeared meanwhile: nothing is overwritten")
        else:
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
    found.add_argument("--private")
    found.add_argument(private_output.OPTION, action="store_true")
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
    except (Failed, private_output.Refused, OSError, ValueError, zipfile.BadZipFile,
            subprocess.TimeoutExpired) as error:  # fmt: skip
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    print()
    print(text, end="")
    print(f"\nSigned files and this table are in {pathlib.Path(args.out).resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
