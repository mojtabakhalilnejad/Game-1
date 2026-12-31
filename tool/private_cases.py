#!/usr/bin/env python3
"""Tests a private checkout of cases against this repository, unchanged.

Usage: private_cases.py PRIVATE_DIR [--apk] [--target-platform PLATFORM]
                        [--build-number NUMBER]
       private_cases.py PRIVATE_DIR --store {bazaar|myket} --build-number NUMBER
                        --out DIR [--compare DIR] [--private-folder-checked]

PRIVATE_DIR is laid out as tools/private-cases-template/, with this repository
checked out in PRIVATE_DIR/engine at the commit named in engine.sha. If there are
save sets in PRIVATE_DIR/saves, they are restored on the current cases
(app/test/upgrade_saves_test.dart). The private side is data only: anything else
is refused before any tool reads it. Needs git,
flutter and dart on PATH and tools/validator/requirements.txt installed.
The APK of --apk is a private test build, with the id
ir.gameone.game_app.mock.privatetest: it installs next to the public mock app.
--target-platform (android-arm, android-arm64 or android-x64) builds one APK
in place of three.

--store builds the arm64-v8a and armeabi-v7a release APKs of a store flavor, as
.github/workflows/android.yml builds them, debug-signed, and runs its checks on
them. It needs PRIVATE_DIR committed, published.py check passing on cases/, and
no locked case unless the flavor has a real ad provider. --out, which must not
exist, gets the APKs, sums.txt and symbols/: it is --in and --checksums of
tool/sign_release.py --private. --compare names the --out of the other store:
both must hold the same cases, files and version codes. app/pubspec.lock and the
override are put back. --out is made readable by its owner only, and refused in
a git, synced or shared folder or through a symlink (tool/private_output.py); on
Windows it needs --private-folder-checked (docs/private-cases.md).

PRIVATE_DIR/ads.properties, optional and committed, names the ad ids of each
store: bazaar.app=ID, bazaar.rewarded=ID and the same for myket. Without them a
store build holds a placeholder that never reaches the ad SDK. No id is printed.

Exit codes: 0 passed, 1 failed, 2 usage or IO problem.

The output names private cases. Never run this where logs are public.
"""

import argparse
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

import check_apk_ads
import private_output

OVERRIDES = "app/pubspec_overrides.yaml"
LOCK = "app/pubspec.lock"
LIST_PACKAGE = "bundled_cases"
# The only override there is. Written here; a private one is never read.
OVERRIDE_TEXT = """dependency_overrides:
  bundled_cases:
    path: ../../bundled_cases
"""
CASE_ONE = ("case_nilan_folio", "../engine/scenarios/nilan-folio")
FOLDER = r"[a-z0-9]+([_-][a-z0-9]+)*"
# One part of a file or asset path: no leading dot, space, '%' or backslash.
PART = r"[A-Za-z0-9_-][A-Za-z0-9._-]*"
# The suffixes of SIGNATURES in tools/validator/validate.py, in lower case only.
MEDIA = (".webp", ".png", ".jpg", ".jpeg")
# Gives the APK its own id and label (app/android/app/build.gradle.kts).
PRIVATE_TEST = "gameone.privateTest=true"
STORES = ("bazaar", "myket")
# ABI -> flutter's name of the platform, for a store build.
STORE_ABIS = {"armeabi-v7a": "android-arm", "arm64-v8a": "android-arm64"}
# The APK checks of android.yml on a store flavor (checked by the test), each
# with its options before the APKs.
STORE_CHECKS = (
    ("check_apk_billing.py", ("--ad-sdk",)),
    ("check_apk_manifest.py", ("{flavor}", "--commit", "{commit}")),
    ("check_apk_launcher.py", ("{flavor}",)),
    ("check_apk_cases.py", ("{cases}",)),
    ("check_apk_stand_in.py", ("{flavor}",)),
    ("check_apk_ads.py", ("{flavor}", "{ids}")),
    ("check_apk_native.py", ("--libs", "compressed")),
)
# The ad ids of the stores, in the private folder; optional (read_ids).
ADS = "ads.properties"
# app/android/app/build.gradle.kts takes "app:rewarded" from this (checked by the
# test).
ADS_ENV = "GAMEONE_AD_IDS_{}"
# Bytes of one APK file, as .github/workflows/android.yml.
DOWNLOAD_LIMIT = 20_000_000


class Failed(Exception):
    pass


def run(args, cwd, env=None):
    print(f"$ {' '.join(map(str, args))}", flush=True)
    if subprocess.run(args, cwd=cwd, env=env).returncode != 0:
        raise Failed(f"'{args[0]} {args[1]}' failed")


def git(engine, *args):
    return subprocess.run(
        ["git", "-C", str(engine), *args], check=True, capture_output=True, text=True
    ).stdout


def read_yaml(path):
    """A pubspec.yaml written in a small part of YAML, or Failed.

    Only nested mappings, lists of plain scalars, plain scalars and comments:
    no quotes, flow collections, anchors, aliases, tags, multiline values or
    repeated keys. So there is nothing Dart could read differently.
    """
    def refuse(why):
        raise Failed(f"{path}: {why}")

    text = path.read_bytes().decode("ascii", "replace")
    if re.search(r"[^\n\r\x20-\x7e]", text):
        refuse("only printable ASCII is allowed")
    lines = []
    for line in text.splitlines():
        line = re.sub(r"(^| )#.*", "", line).rstrip()
        if line:
            lines.append((len(line) - len(line.lstrip()), line.lstrip()))

    def scalar(value):
        if not re.fullmatch(r"[A-Za-z0-9^./][^:#]*", value):
            refuse(f"not a plain value: {value}")
        return value

    def block(at, indent):
        """The mapping or list starting at line [at], and the line after it."""
        items = lines[at][1].startswith("- ")
        result = [] if items else {}
        while at < len(lines) and lines[at][0] >= indent:
            depth, line = lines[at]
            at += 1
            if depth != indent or line.startswith("- ") != items:
                refuse(f"unexpected line: {line}")
            if items:
                result.append(scalar(line[2:].strip()))
                continue
            match = re.fullmatch(r"([A-Za-z0-9_]+):( +(.*))?", line)
            if not match:
                refuse(f"not 'key: value': {line}")
            key, value = match[1], match[3]
            if key in result:
                refuse(f"key '{key}' is repeated")
            if value:
                result[key] = scalar(value)
            elif at < len(lines) and lines[at][0] > indent:
                result[key], at = block(at, lines[at][0])
            else:
                refuse(f"key '{key}' has no value")
        return result, at

    if not lines:
        refuse("empty")
    result, end = block(0, 0)
    if end != len(lines) or not isinstance(result, dict):
        refuse("not a mapping")
    return result


def data_files(folder, under=""):
    """Every file and folder in [folder], as relative paths. No symlinks."""
    found = {}
    for entry in sorted(os.scandir(folder), key=lambda e: e.name):
        name = under + entry.name
        if entry.is_symlink():
            raise Failed(f"{entry.path} is a symlink")
        if entry.is_dir():
            found[name + "/"] = entry.path
            found.update(data_files(entry.path, name + "/"))
        elif entry.is_file():
            found[name] = entry.path
        else:
            raise Failed(f"{entry.path} is not a file or folder")
    return found


def allowed_in_case(name):
    """Whether a case folder may hold [name]; a folder's name ends in '/'."""
    if name in ("pubspec.yaml", "case.json", "published.json", "locales/", "assets/"):
        return True
    if re.fullmatch(r"locales/[A-Za-z0-9_-]+\.json", name):
        return True
    if not re.fullmatch(rf"assets/({PART}/)*({PART})?", name):
        return False
    return name.endswith("/") or name.endswith(MEDIA)


def check_keys(path, data, required, optional=()):
    extra = sorted(data.keys() - set(required) - set(optional))
    missing = sorted(set(required) - data.keys())
    if extra or missing:
        raise Failed(f"{path}: keys not allowed {extra}, missing {missing}")


def check_pubspec(path, name, own_key, optional=()):
    """The parts every private pubspec.yaml has; returns the value of [own_key]."""
    data = read_yaml(path)
    check_keys(path, data, ("name", "publish_to", "environment", own_key),
               ("description", *optional))
    if data["name"] != name:
        raise Failed(f"{path}: the name must be {name}")
    if data["publish_to"] != "none":
        raise Failed(f"{path}: publish_to must be none")
    environment = data["environment"]
    if not (isinstance(environment, dict) and environment.keys() == {"sdk"}
            and isinstance(environment["sdk"], str)
            and re.fullmatch(r"\^\d+\.\d+\.\d+", environment["sdk"])):
        raise Failed(f"{path}: environment must be only 'sdk: ^x.y.z'")
    return data[own_key]


def check_case(folder):
    """Fails unless [folder] is a data-only package; returns its name."""
    if not re.fullmatch(FOLDER, folder.name):
        raise Failed(f"{folder}: not a valid case folder name")
    name = "case_" + folder.name.replace("-", "_")
    found = data_files(folder)
    for entry in found:
        if not allowed_in_case(entry):
            raise Failed(f"{folder / entry}: not case data")
    for needed in ("pubspec.yaml", "case.json"):
        if needed not in found:
            raise Failed(f"{folder}: no {needed}")
    flutter = check_pubspec(folder / "pubspec.yaml", name, "flutter")
    if not (isinstance(flutter, dict) and flutter.keys() == {"assets"}
            and isinstance(flutter["assets"], list)):
        raise Failed(f"{folder}: flutter must hold only a list of assets")
    for asset in flutter["assets"]:
        # A key of [found] is inside the package and spelled as on disk.
        if asset in ("pubspec.yaml", "published.json") or asset not in found:
            raise Failed(f"{folder}: asset '{asset}' is not a data path of the case")
    return name


def check_data(private):
    """Fails unless the private side is data only; returns name -> case folder.

    Reads files and starts nothing, so it comes before any tool.
    """
    for name in ("engine", "cases", "bundled_cases"):
        if (private / name).is_symlink() or not (private / name).is_dir():
            raise Failed(f"{name}/ is not a folder")
    for folder in (private, private / "bundled_cases"):
        if os.path.lexists(folder / "pubspec_overrides.yaml"):
            raise Failed(f"{folder / 'pubspec_overrides.yaml'}: not allowed; "
                         "the script writes the override itself")
    cases = {}
    for folder in sorted((private / "cases").iterdir()):
        if folder.is_symlink() or not folder.is_dir():
            raise Failed(f"{folder}: cases/ holds only case folders")
        name = check_case(folder)
        if name in cases or name == CASE_ONE[0]:
            raise Failed(f"{folder}: the package name {name} is taken")
        cases[name] = folder
    if not cases:
        raise Failed("no case in cases/")
    read_ad_ids(private)

    listed = private / "bundled_cases"
    files = list(data_files(listed))
    if files not in (["pubspec.yaml"], ["access.json", "pubspec.yaml"]):
        raise Failed("bundled_cases/ must hold only pubspec.yaml and access.json")
    dependencies = check_pubspec(listed / "pubspec.yaml", LIST_PACKAGE,
                                 "dependencies", ("flutter",))
    # Without the asset entry the app would not see the file and lock nothing.
    flutter = read_yaml(listed / "pubspec.yaml").get("flutter")
    if flutter != ({"assets": ["access.json"]} if "access.json" in files else None):
        raise Failed("bundled_cases: keys not allowed; 'flutter' must list "
                     "exactly access.json, and only if that file is there")
    expected = {CASE_ONE[0]: {"path": CASE_ONE[1]}}
    for name, folder in cases.items():
        expected[name] = {"path": f"../cases/{folder.name}"}
    if dependencies != expected:
        if not isinstance(dependencies, dict):
            raise Failed("bundled_cases: dependencies is not a mapping")
        wrong = sorted(
            n for n in expected.keys() | dependencies.keys()
            if expected.get(n) != dependencies.get(n)
        )
        raise Failed(f"bundled_cases must list case 1 and every folder of cases/, "
                     f"each by its path; wrong: {', '.join(wrong)}")
    return cases


def read_ad_ids(private):
    """{flavor: (app, rewarded)} of the private folder's ads.properties."""
    if not os.path.lexists(private / ADS):
        return {}
    try:
        return check_apk_ads.read_ids(private / ADS)
    except ValueError as error:
        raise Failed(str(error)) from None


def check_access_file(private, cases):
    """Fails unless bundled_cases/access.json, if there is one, is good."""
    path = private / "bundled_cases/access.json"
    if not path.exists():
        return
    import check_access  # here: it imports this module

    ids = {case_id(folder) for folder in cases.values()}
    ids.add(case_id(private / "engine/scenarios/nilan-folio"))
    try:
        check_access.locked_cases(path, ids)
    except ValueError as error:
        raise Failed(f"{path}: {error}") from None


def lock_parts(text):
    """(package name -> its lines, every other line) of a pubspec.lock."""
    packages, rest, inside, name = {}, [], False, None
    for line in text.splitlines():
        if not line.startswith(" "):
            inside, name = line == "packages:", None
            rest.append(line)
        elif inside and re.fullmatch(r"  \S+:", line):
            name = line.strip()[:-1]
            packages[name] = []
        elif inside and name:
            packages[name].append(line.strip())
        else:
            rest.append(line)
    return packages, rest


def lock_problems(old, new, cases):
    """What changed in a pubspec.lock beyond adding [cases] (name -> folder)."""
    before, before_rest = lock_parts(old)
    after, after_rest = lock_parts(new)
    problems = [] if before_rest == after_rest else ["lines outside 'packages'"]
    expected = {name: f"../../cases/{folder}" for name, folder in cases.items()}
    expected[LIST_PACKAGE] = "../../bundled_cases"
    for name in sorted(before.keys() | after.keys() | expected.keys()):
        entry = after.get(name, [])
        if name not in expected:
            if before.get(name) != after.get(name):
                problems.append(f"{name}: changed, added or removed")
        elif not {f'path: "{expected[name]}"', "relative: true",
                  "source: path"} <= set(entry):
            problems.append(f"{name}: not the path package at {expected[name]}")
    return problems


def check_tree(engine, allowed=(), cases=None):
    """Fails unless the only changes in [engine] are to [allowed] files.

    With [cases], the lock file must also add exactly those.
    """
    status = git(engine, "status", "--porcelain", "--untracked-files=all")
    # "XY path"; a rename has both names and so never matches.
    changed = [line[3:] for line in status.splitlines()]
    extra = [path for path in changed if path not in allowed]
    if extra:
        raise Failed(f"the public tree has other changes: {', '.join(extra)}")
    if cases is not None:
        problems = lock_problems(
            git(engine, "show", f"HEAD:{LOCK}"),
            (engine / LOCK).read_text(encoding="utf-8"),
            cases,
        )
        if problems:
            raise Failed(f"{LOCK} changed: {'; '.join(problems)}")


def check_pin(private, engine):
    pin = (private / "engine.sha").read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"[0-9a-f]{40}", pin):
        raise Failed("engine.sha is not a full commit SHA")
    if git(engine, "rev-parse", "HEAD").strip() != pin:
        raise Failed("engine/ is not at the commit in engine.sha")
    return pin


def case_id(folder):
    case = json.loads((folder / "case.json").read_text(encoding="utf-8"))
    return case["case"]["id"]


def pub_get(command, cwd, *options):
    """From the cache if it can, so that a rerun needs no network."""
    try:
        run([command, "pub", "get", "--offline", *options], cwd)
    except Failed:
        run([command, "pub", "get", *options], cwd)


def check_apks(private, app, cases, count, commit):
    """The limits and checks of the public CI, on the [count] mock APKs of a
    private test build."""
    engine = private / "engine"
    apks = sorted(app.glob("build/app/outputs/flutter-apk/app-*-mock-release.apk"))
    if len(apks) != count:
        raise Failed(f"expected {count} mock APKs, found {len(apks)}")
    for path in apks:
        size = path.stat().st_size
        print(f"{path.name}: {size} bytes, download limit {DOWNLOAD_LIMIT}")
        if size > DOWNLOAD_LIMIT:
            raise Failed(f"{path.name} is over the download limit")
    run([sys.executable, engine / "tool/check_apk_billing.py", *apks], app)
    run([sys.executable, engine / "tool/check_apk_manifest.py", "mock",
         "--private-test", "--commit", commit, *apks], app)
    run([sys.executable, engine / "tool/check_apk_launcher.py", "mock",
         "--private-test", *apks], app)
    # 16 KB page alignment and computed installed size.
    run([sys.executable, engine / "tool/check_apk_stand_in.py", "mock", *apks], app)
    run([sys.executable, engine / "tool/check_apk_native.py", "--libs", "compressed",
         *apks], app)
    # Every bundled case asset is one its case names, and none is missing.
    folders = [part for case in cases for part in ("--case", case)]
    access = private / "bundled_cases/access.json"
    if access.exists():
        folders += ["--access", access]
    run([sys.executable, engine / "tool/check_apk_cases.py", *folders, *apks], app)


def check_out(private, out, checked=False):
    """The resolved --out of a store build: new, outside what is committed and
    a place for private files (private_output.py)."""
    resolved = pathlib.Path(out).resolve()
    for part in ("engine", "cases", LIST_PACKAGE, "saves"):
        if resolved.is_relative_to(private / part):
            raise Failed(f"--out may not be in {part}/")
    try:
        return private_output.check(out, checked)
    except private_output.Refused as error:
        raise Failed(str(error)) from None


def check_store(private, engine, cases, flavor):
    """Fails unless [flavor] may be built from [private], before anything is."""
    import check_access  # here: both import this module
    import sign_release

    try:
        sign_release.check_committed(private)
    except (sign_release.Failed, sign_release.published.Refused) as error:
        raise Failed(str(error)) from None
    path = private / LIST_PACKAGE / "access.json"
    if not path.is_file():
        raise Failed(f"{path} is needed for a store build; 'locked' may be empty")
    ids = {case_id(folder) for folder in cases.values()}
    ids.add(case_id(engine / "scenarios/nilan-folio"))
    try:
        check_access.check_provider(
            flavor, check_access.locked_cases(path, ids), engine
        )
    except ValueError as error:
        raise Failed(
            f"{error}. Nothing was built: a store build with a locked case needs a "
            f"real ad provider of {flavor} (realAdFlavors, app/lib/access/ads.dart)"
        ) from None


def store_apk(folder, abi, flavor):
    return folder / f"app-{abi}-{flavor}-release.apk"


def compare_stores(built, flavor, other):
    """Fails unless [other] holds the other store's APKs of the same build: for
    each ABI the same id, version, cases, files and access.json."""
    import sign_release

    (second,) = (name for name in STORES if name != flavor)
    for abi in STORE_ABIS:
        first_apk = store_apk(built, abi, flavor)
        other_apk = store_apk(other, abi, second)
        if not other_apk.is_file():
            raise Failed(f"--compare: no {other_apk.name} in {other}")
        try:
            one, two = (
                (sign_release.sign_mock.badging(apk), sign_release.apk_cases(apk))
                for apk in (first_apk, other_apk)
            )
        except sign_release.Failed as error:
            raise Failed(str(error)) from None
        if one[0] != two[0]:
            raise Failed(f"{abi}: id or version differs from {second}: "
                         f"{one[0]} and {two[0]}")
        if one[1] != two[1]:
            raise Failed(f"{abi}: the cases, their files or access.json differ "
                         f"from the {second} build")


def build_store(private, app, cases, flavor, number, commit, out, compare, checked):
    """Builds, checks and writes [out]; nothing is there unless all passed."""
    engine = private / "engine"
    outputs = app / "build/app/outputs/flutter-apk"
    symbols = app / "build/symbols"
    # Nothing of an earlier build may be taken for this one. All of it goes: a
    # step that Gradle or Flutter holds to be up to date writes no symbols again.
    for stale in (app / "build", app / ".dart_tool/flutter_build"):
        shutil.rmtree(stale, ignore_errors=True)
    # The ids are those of this folder or none: never what the shell had.
    scrubbed = {"UNCOMPRESSED_NATIVE_LIBS",
                *(ADS_ENV.format(name.upper()) for name in STORES)}
    env = {k: v for k, v in os.environ.items() if k not in scrubbed}
    ids = read_ad_ids(private).get(flavor)
    if ids:
        env[ADS_ENV.format(flavor.upper())] = ":".join(ids)
    else:
        print(f"{ADS} names no ids of {flavor}: the APKs get the placeholder, "
              "which sign_release.py refuses")
    run(
        ["flutter", "build", "apk", "--release", "--no-pub", "--flavor", flavor,
         "--split-per-abi", f"--target-platform={','.join(STORE_ABIS.values())}",
         f"--build-number={number}", f"--split-debug-info={symbols}",
         f"--dart-define=GIT_SHA={commit}"],
        app,
        env,
    )
    apks = [store_apk(outputs, abi, flavor) for abi in STORE_ABIS]
    if sorted(outputs.glob("*.apk")) != sorted(apks):
        raise Failed(f"expected exactly {', '.join(a.name for a in apks)}")
    kept = sorted(symbols.glob("app.android-*.symbols"))
    if len(kept) != len(apks):
        raise Failed(f"expected {len(apks)} symbol files, found {len(kept)}")
    for path in apks:
        size = path.stat().st_size
        print(f"{path.name}: {size} bytes, download limit {DOWNLOAD_LIMIT}")
        if size > DOWNLOAD_LIMIT:
            raise Failed(f"{path.name} is over the download limit")
    bundled = [part for case in cases for part in ("--case", case)]
    bundled += ["--access", private / LIST_PACKAGE / "access.json"]
    for script, options in STORE_CHECKS:
        arguments = []
        for option in options:
            if option == "{cases}":
                arguments += bundled
            elif option == "{ids}":
                if (private / ADS).is_file():
                    arguments += ["--ids", private / ADS]
            else:
                arguments.append(option.format(flavor=flavor, commit=commit))
        run([sys.executable, engine / "tool" / script, *arguments, *apks], app)
    if compare:
        compare_stores(outputs, flavor, pathlib.Path(compare))
    with private_output.owner_only():
        # Again: the build took minutes.
        check_out(private, out, checked)
        with tempfile.TemporaryDirectory(prefix=".store-", dir=out.parent) as folder:
            made = pathlib.Path(folder, "made")
            (made / "symbols").mkdir(parents=True)
            for path in apks:
                shutil.move(path, made / path.name)
            for path in kept:
                shutil.move(path, made / "symbols" / path.name)
            sums = "".join(
                f"{hashlib.sha256((made / p.name).read_bytes()).hexdigest()}  "
                f"{p.name}\n"
                for p in apks
            )
            (made / "sums.txt").write_text(sums, encoding="utf-8")
            try:
                private_output.publish(made, out)
            except private_output.Refused as error:
                raise Failed(str(error)) from None
    print(f"{flavor}: APKs, sums.txt and symbols/ are in {out}")


def verify(private, apk=False, platform=None, number=None, store=None, out=None,
           compare=None, checked=False):
    private = private.resolve()
    engine = private / "engine"
    found = check_data(private)  # first: nothing has run on private content yet
    cases = list(found.values())
    packages = {name: folder.name for name, folder in found.items()}
    pin = check_pin(private, engine)
    check_tree(engine)
    check_access_file(private, found)
    if store:
        out = check_out(private, out, checked)
        check_store(private, engine, found, store)
    lock = (engine / LOCK).read_bytes()
    (engine / OVERRIDES).unlink(missing_ok=True)  # never write through a link
    try:
        (engine / OVERRIDES).write_text(OVERRIDE_TEXT, encoding="utf-8")
        allowed = (OVERRIDES, LOCK)

        env = dict(os.environ)
        if sys.prefix != sys.base_prefix:  # the engine tests call python3
            env["PATH"] = f"{os.path.dirname(sys.executable)}{os.pathsep}{env['PATH']}"
        for case in cases:
            validator = engine / "tools/validator/validate.py"
            run([sys.executable, validator, "--release", case], engine, env)
        if store:
            published = engine / "tools/validator/published.py"
            run([sys.executable, published, "check", private / "cases"], engine, env)
            run([sys.executable, engine / "tool/check_access.py", store], engine, env)

        # The engine plays every route of each case and reaches every ending.
        package = engine / "packages/engine"
        pub_get("dart", package, "--enforce-lockfile")
        for case in cases:
            run(
                ["dart", "test", "test/parity_play_test.dart",
                 "--plain-name", "the case has the same states"],
                package,
                {**env, "CASE_DIR": str(case)},
            )

        app = engine / "app"
        pub_get("flutter", app)
        check_tree(engine, allowed, packages)
        bundled = [engine / "scenarios/nilan-folio", *cases]
        ids = [case_id(p) for p in bundled]
        run(
            ["flutter", "test", "--no-pub", "test/case_bundle_test.dart"],
            app,
            {**env, "EXPECTED_CASE_IDS": ",".join(ids)},
        )
        saves = private / "saves"
        if any(saves.glob("*/*.saves.gz")):
            run(
                ["flutter", "test", "--no-pub", "test/upgrade_saves_test.dart"],
                app,
                {**env, "CASES_DIR": str(private / "cases"), "SAVES_DIR": str(saves)},
            )

        if apk:
            run(
                ["flutter", "build", "apk", "--release", "--no-pub", "--flavor", "mock",
                 "--split-per-abi", f"--split-debug-info={app / 'build/symbols'}",
                 f"--android-project-arg={PRIVATE_TEST}",
                 *(["--target-platform", platform] if platform else []),
                 *([f"--build-number={number}"] if number else []),
                 f"--dart-define=GIT_SHA={pin}"],
                app,
            )
            check_apks(private, app, bundled, 1 if platform else 3, pin)
        if store:
            check_tree(engine, allowed, packages)
            build_store(private, app, bundled, store, number, pin, out, compare,
                        checked)
        check_tree(engine, allowed, packages)
    finally:
        if store:
            (engine / LOCK).write_bytes(lock)
            (engine / OVERRIDES).unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Test a private checkout of cases.")
    parser.add_argument("private", type=pathlib.Path)
    parser.add_argument("--apk", action="store_true", help="also build the mock APK")
    parser.add_argument("--target-platform",
                        choices=("android-arm", "android-arm64", "android-x64"),
                        help="with --apk, build the APK of one ABI only")
    parser.add_argument("--build-number", type=int,
                        help="with --apk or --store, the version code of the build")
    parser.add_argument("--store", choices=STORES,
                        help="build the release APKs of this store")
    parser.add_argument("--out", type=pathlib.Path,
                        help="with --store, the new folder for the APKs")
    parser.add_argument("--compare", type=pathlib.Path,
                        help="with --store, the --out of the other store")
    parser.add_argument(private_output.OPTION, action="store_true",
                        help="Windows, with --store: you checked that only your "
                             "account can read the folder of --out")
    args = parser.parse_args(argv)
    if args.target_platform and not args.apk:
        parser.error("--target-platform needs --apk")
    if args.store and args.apk:
        parser.error("--store and --apk are two different builds")
    if args.store and not (args.out and args.build_number):
        parser.error("--store needs --build-number and --out")
    if (args.out or args.compare or args.private_folder_checked) and not args.store:
        parser.error(f"--out, --compare and {private_output.OPTION} need --store")
    try:
        verify(args.private, args.apk, args.target_platform, args.build_number,
               args.store, args.out, args.compare, args.private_folder_checked)
    except Failed as error:
        print(f"FAIL: {error}")
        return 1
    except (OSError, subprocess.CalledProcessError, ValueError, KeyError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
