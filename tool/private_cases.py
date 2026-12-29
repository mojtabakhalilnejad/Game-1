#!/usr/bin/env python3
"""Tests a private checkout of cases against this repository, unchanged.

Usage: private_cases.py PRIVATE_DIR [--apk]

PRIVATE_DIR is laid out as tools/private-cases-template/, with this repository
checked out in PRIVATE_DIR/engine at the commit named in engine.sha. Needs git,
flutter and dart on PATH and tools/validator/requirements.txt installed.

Exit codes: 0 passed, 1 failed, 2 usage or IO problem.

The output names private cases. Never run this where logs are public.
"""

import argparse
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys

OVERRIDES = "app/pubspec_overrides.yaml"
LOCK = "app/pubspec.lock"
LIST_PACKAGE = "bundled_cases"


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


def lock_problems(old, new):
    """What changed in a pubspec.lock beyond the path packages of cases."""
    before, before_rest = lock_parts(old)
    after, after_rest = lock_parts(new)
    problems = [] if before_rest == after_rest else ["lines outside 'packages'"]
    for name in sorted(before.keys() | after.keys()):
        entries = [e for e in (before.get(name), after.get(name)) if e is not None]
        if before.get(name) == after.get(name):
            continue
        if not all("source: path" in e for e in entries):
            problems.append(f"{name}: not a path package")
        # The engine and the other packages of this repository stay as they are.
        elif name != LIST_PACKAGE and any(
            line.startswith('path: "../packages/') for line in before.get(name, [])
        ):
            problems.append(f"{name}: a package of the public repository")
    return problems


def check_tree(engine, allowed=()):
    """Fails unless the only changes in [engine] are to [allowed] files."""
    status = git(engine, "status", "--porcelain", "--untracked-files=all")
    # "XY path"; a rename has both names and so never matches.
    changed = [line[3:] for line in status.splitlines()]
    extra = [path for path in changed if path not in allowed]
    if extra:
        raise Failed(f"the public tree has other changes: {', '.join(extra)}")
    if LOCK in changed:
        problems = lock_problems(
            git(engine, "show", f"HEAD:{LOCK}"),
            (engine / LOCK).read_text(encoding="utf-8"),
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


def verify(private, apk=False):
    private = private.resolve()
    engine = private / "engine"
    cases = sorted(p.parent for p in private.glob("cases/*/case.json"))
    if not cases:
        raise Failed("no cases/*/case.json")
    pin = check_pin(private, engine)
    check_tree(engine)
    shutil.copyfile(private / "pubspec_overrides.yaml", engine / OVERRIDES)
    allowed = (OVERRIDES, LOCK)

    env = dict(os.environ)
    if sys.prefix != sys.base_prefix:  # the engine tests call python3
        env["PATH"] = f"{os.path.dirname(sys.executable)}{os.pathsep}{env['PATH']}"
    for case in cases:
        validator = engine / "tools/validator/validate.py"
        run([sys.executable, validator, "--release", case], private, env)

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
    check_tree(engine, allowed)
    ids = [case_id(p) for p in [engine / "scenarios/nilan-folio", *cases]]
    run(
        ["flutter", "test", "--no-pub", "test/case_bundle_test.dart"],
        app,
        {**env, "EXPECTED_CASE_IDS": ",".join(ids)},
    )

    if apk:
        run(
            ["flutter", "build", "apk", "--release", "--no-pub", "--flavor", "mock",
             "--split-per-abi", f"--split-debug-info={app / 'build/symbols'}",
             f"--dart-define=GIT_SHA={pin}"],
            app,
        )
        apks = sorted(app.glob("build/app/outputs/flutter-apk/app-*-mock-release.apk"))
        if not apks:
            raise Failed("no mock APK was built")
        run([sys.executable, engine / "tool/check_apk_billing.py", "mock", *apks], app)
    check_tree(engine, allowed)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Test a private checkout of cases.")
    parser.add_argument("private", type=pathlib.Path)
    parser.add_argument("--apk", action="store_true", help="also build the mock APK")
    args = parser.parse_args(argv)
    try:
        verify(args.private, args.apk)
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
