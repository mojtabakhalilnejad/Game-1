import io
import contextlib
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

import check_apk_ads
import private_cases

ROOT = pathlib.Path(__file__).resolve().parent.parent


TEMPLATE = ROOT / "tools/private-cases-template"


def lock(packages, sdk="3.14.4"):
    text = "# Generated\npackages:\n"
    for name, (source, path) in packages.items():
        text += f'  {name}:\n    dependency: transitive\n    description:\n      path: "{path}"\n'
        text += f"      relative: true\n    source: {source}\n"
    return text + f'sdks:\n  dart: "{sdk}"\n'


BASE = {
    "bundled_cases": ("path", "../packages/bundled_cases"),
    "detective_engine": ("path", "../packages/engine"),
    "other": ("hosted", "other"),
}


class LockTest(unittest.TestCase):
    def problems(self, **changes):
        new = {
            **BASE,
            "bundled_cases": ("path", "../../bundled_cases"),
            "case_x": ("path", "../../cases/x"),
            **changes,
        }
        new = {k: v for k, v in new.items() if v is not None}
        return private_cases.lock_problems(lock(BASE), lock(new), {"case_x": "x"})

    def test_exactly_the_cases_are_added(self):
        self.assertEqual(self.problems(), [])

    def test_anything_else_is_refused(self):
        for changes in (
            {"added": ("hosted", "added")},
            {"added": ("path", "../../cases/added")},
            {"other": ("path", "../../other")},
            {"other": None},
            {"detective_engine": ("path", "../../engine_copy")},
            {"case_x": ("path", "../../elsewhere/x")},
            {"case_x": ("hosted", "../../cases/x")},
            {"case_x": None},
            {"bundled_cases": ("path", "../packages/bundled_cases")},
        ):
            self.assertEqual(len(self.problems(**changes)), 1, changes)
        self.assertTrue(
            private_cases.lock_problems(lock(BASE), lock(BASE, sdk="9.0.0"), {})
        )


class TreeTest(unittest.TestCase):
    def test_only_allowed_files_may_change(self):
        with tempfile.TemporaryDirectory() as temporary:
            tree = pathlib.Path(temporary)
            subprocess.run(["git", "init", "-q", str(tree)], check=True)
            private_cases.check_tree(tree)
            (tree / "allowed").write_text("x")
            private_cases.check_tree(tree, ("allowed",))
            (tree / "new").write_text("x")
            with self.assertRaises(private_cases.Failed):
                private_cases.check_tree(tree, ("allowed",))


# Records each call; "pub get" in app/ writes the lock a real one would.
FAKE_TOOL = """#!{python}
import os, pathlib, shutil, sys
with open({log!r}, "a") as log:
    log.write(" ".join([{tool!r}, *sys.argv[1:]]) + "\\n")
if "test/upgrade_saves_test.dart" in sys.argv:
    with open({log!r}, "a") as log:
        log.write(f"saves {{os.environ['CASES_DIR']}} {{os.environ['SAVES_DIR']}}\\n")
if {tool!r} == "git":
    os.execv({git!r}, ["git", *sys.argv[1:]])
if {tool!r} == "flutter" and sys.argv[1:3] == ["pub", "get"]:
    shutil.copyfile({new_lock!r}, "pubspec.lock")
flavor = sys.argv[sys.argv.index("--flavor") + 1] if "--flavor" in sys.argv else ""
if {tool!r} == "flutter" and sys.argv[1] == "build" and flavor != "mock":
    out = pathlib.Path("build/app/outputs/flutter-apk")
    out.mkdir(parents=True)
    with open({log!r}, "a") as log:
        log.write(f"uncompressed={{os.environ.get('UNCOMPRESSED_NATIVE_LIBS')}}\\n")
        for store in ("BAZAAR", "MYKET"):
            ids = os.environ.get(f"GAMEONE_AD_IDS_{{store}}")
            log.write(f"ids {{store}}={{ids}}\\n")
    where = pathlib.Path(
        next(a for a in sys.argv if a.startswith("--split-debug-info=")).split("=", 1)[1]
    )
    where.mkdir(parents=True)
    for abi, name in (("armeabi-v7a", "arm"), ("arm64-v8a", "arm64")):
        with open(out / f"app-{{abi}}-{{flavor}}-release.apk", "wb") as apk:
            apk.truncate(int(os.environ["APK_BYTES"]))
        if name != os.environ.get("NO_SYMBOLS"):
            (where / f"app.android-{{name}}.symbols").write_text(name)
    if os.environ.get("OPEN_FOLDER"):
        os.chmod(os.environ["OPEN_FOLDER"], 0o777)
    if os.environ.get("EXTRA_APK"):
        (out / "app-x86_64-extra.apk").write_text("x")
elif {tool!r} == "flutter" and sys.argv[1] == "build":
    out = pathlib.Path("build/app/outputs/flutter-apk")
    out.mkdir(parents=True, exist_ok=True)
    for abi in ("a",) if "--target-platform" in sys.argv else ("a", "b", "c"):
        with open(out / f"app-{{abi}}-mock-release.apk", "wb") as apk:
            apk.truncate(int(os.environ["APK_BYTES"]))
"""


class Private(unittest.TestCase):
    """The template with one invented case, beside a stand-in public checkout."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.temporary = pathlib.Path(temporary.name).resolve()
        self.private = self.temporary / "private"
        shutil.copytree(TEMPLATE, self.private)
        self.case = self.private / "cases/example"
        self.write("cases/example/case.json", '{"case": {"id": "invented"}}')
        self.write("cases/example/locales/fa.json", "{}")
        self.write("cases/example/assets/images/one.png", "x")
        self.log = self.temporary / "calls"
        self.make_engine()

    def write(self, name, text):
        path = self.private / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def make_tree_clean(self):
        engine = self.private / "engine"
        private_cases.git(engine, "checkout", "app/pubspec.lock")

    def edit(self, name, old, new):
        text = (self.private / name).read_text(encoding="utf-8")
        self.assertIn(old, text)
        self.write(name, text.replace(old, new, 1))

    def make_engine(self):
        for name, text in {
            "app/pubspec.lock": lock(BASE),
            ".gitignore": "app/pubspec_overrides.yaml\nbuild/\n",
            "scenarios/nilan-folio/case.json": '{"case": {"id": "one"}}',
            "packages/engine/pubspec.yaml": "",
            # Stand-ins for the validator and the APK checks.
            **{
                name: f"open({str(self.log)!r}, 'a').write('{name}\\n')\n"
                for name in (
                    "tools/validator/validate.py",
                    "tool/check_apk_billing.py",
                    "tool/check_apk_native.py",
                    "tool/check_apk_cases.py",
                    "tool/check_apk_stand_in.py",
                )
            },
            "tool/check_apk_manifest.py":
                "import os, sys\n"
                f"open({str(self.log)!r}, 'a').write("
                "f'check_apk_manifest.py {' '.join(sys.argv[1:5])} {len(sys.argv[5:])}\\n')\n"
                "sys.exit(int(os.environ['MANIFEST_EXIT']))\n",
            "tool/check_apk_launcher.py":
                "import sys\n"
                f"open({str(self.log)!r}, 'a').write("
                "f'check_apk_launcher.py {' '.join(sys.argv[1:3])} {len(sys.argv[3:])}\\n')\n",
        }.items():
            self.write(f"engine/{name}", text)
        engine = self.private / "engine"
        for args in (["init", "-q"], ["add", "-A"],
                     ["-c", "user.name=t", "-c", "user.email=t@invalid",
                      "-c", "commit.gpgsign=false", "commit", "-qm", "t"]):
            private_cases.git(engine, *args)
        self.write("engine.sha", private_cases.git(engine, "rev-parse", "HEAD"))

    def run_script(self, *options, apk_bytes=1, manifest_exit=0, extra_env=None,
                   **lock_changes):
        """(exit code, output, the tools that were started)."""
        new_lock = self.temporary / "new.lock"
        new_lock.write_text(lock({
            **BASE,
            "bundled_cases": ("path", "../../bundled_cases"),
            "case_example": ("path", "../../cases/example"),
            **lock_changes,
        }))
        tools = self.temporary / "bin"
        tools.mkdir(exist_ok=True)
        for tool in ("git", "flutter", "dart"):
            (tools / tool).write_text(FAKE_TOOL.format(
                python=sys.executable, log=str(self.log), tool=tool,
                git=shutil.which("git"), new_lock=str(new_lock)))
            (tools / tool).chmod(0o755)
        done = subprocess.run(
            [sys.executable, ROOT / "tool/private_cases.py", self.private, *options],
            capture_output=True, text=True,
            env={**os.environ, "APK_BYTES": str(apk_bytes),
                 "MANIFEST_EXIT": str(manifest_exit), **(extra_env or {}),
                 "PATH": f"{tools}{os.pathsep}{os.environ['PATH']}"},
        )
        calls = self.log.read_text() if self.log.exists() else ""
        return done.returncode, done.stdout + done.stderr, calls


class TemplateTest(Private):
    """The positive control: refusals below are not the script always failing."""

    def test_the_template_layout_passes(self):
        code, output, calls = self.run_script()
        self.assertEqual(code, 0, output)
        for call in ("validate.py", "dart pub get", "flutter pub get", "flutter test"):
            self.assertIn(call, calls)
        self.assertEqual(
            (self.private / "engine" / private_cases.OVERRIDES).read_text(),
            private_cases.OVERRIDE_TEXT,
        )

    def test_private_save_sets_are_replayed(self):
        code, output, calls = self.run_script()
        self.assertEqual(code, 0, output)
        self.assertNotIn("upgrade_saves_test", calls)
        self.make_tree_clean()
        self.write("saves/example/1.0.0.saves.gz", "a stand-in")
        code, output, calls = self.run_script()
        self.assertEqual(code, 0, output)
        self.assertIn("flutter test --no-pub test/upgrade_saves_test.dart", calls)
        private = self.private
        self.assertIn(f"saves {private / 'cases'} {private / 'saves'}\n", calls)

    def test_the_lock_is_still_checked_after_pub_get(self):
        code, output, calls = self.run_script(extra=("path", "../../extra"))
        self.assertEqual(code, 1, output)
        self.assertIn("extra: changed, added or removed", output)
        self.assertNotIn("flutter test", calls)

    def test_the_apks_get_the_limits_of_ci(self):
        code, output, calls = self.run_script("--apk", apk_bytes=20_000_000)
        self.assertEqual(code, 0, output)
        self.assertIn("check_apk_billing.py", calls)
        self.assertIn("check_apk_native.py", calls)
        self.assertIn("check_apk_cases.py", calls)
        self.assertIn("check_apk_stand_in.py", calls)
        # The commit expected in the APKs is the public engine's, never one of
        # the private repository.
        pin = (self.private / "engine.sha").read_text().strip()
        self.assertIn(
            f"check_apk_manifest.py mock --private-test --commit {pin} 3\n", calls
        )
        self.assertIn("check_apk_launcher.py mock --private-test 3\n", calls)
        self.assertNotIn("--target-platform", calls)

    def test_the_apk_is_always_a_private_test_build(self):
        for options in (["--apk"], ["--apk", "--target-platform", "android-arm64"]):
            self.log.unlink(missing_ok=True)
            code, output, calls = self.run_script(*options)
            self.assertEqual(code, 0, output)
            builds = [x for x in calls.splitlines() if x.startswith("flutter build")]
            self.assertEqual(len(builds), 1, calls)
            self.assertIn(
                "--android-project-arg=gameone.privateTest=true", builds[0]
            )
            (self.private / "engine/app/pubspec.lock").write_text(lock(BASE))
            shutil.rmtree(self.private / "engine/app/build")
        gradle = (ROOT / "app/android/app/build.gradle.kts").read_text("utf-8")
        name = private_cases.PRIVATE_TEST.partition("=")[0]
        self.assertIn(f'gradleProperty("{name}")', gradle)

    def test_a_wrong_manifest_stops_the_run(self):
        code, output, calls = self.run_script("--apk", manifest_exit=1)
        self.assertEqual(code, 1, output)
        self.assertRegex(output, r"FAIL: .*check_apk_manifest\.py")
        self.assertNotIn("PASS", output)
        self.assertNotIn("check_apk_native.py", calls)

    def test_one_abi(self):
        code, output, calls = self.run_script(
            "--apk", "--target-platform", "android-arm64")
        self.assertEqual(code, 0, output)
        self.assertIn("--target-platform android-arm64", calls)

    def test_a_large_download_is_refused(self):
        code, output, _ = self.run_script("--apk", apk_bytes=20_000_001)
        self.assertEqual(code, 1, output)
        self.assertIn("over the download limit", output)


class StoreTest(Private):
    """--store: the release APKs of a store, for sign_release.py --private."""

    CHECKS = [script for script, _ in private_cases.STORE_CHECKS]

    def setUp(self):
        super().setUp()
        engine = self.private / "engine"
        stand_in = "import sys\nopen({log!r}, 'a').write(' '.join(['{name}', *sys.argv[1:]]) + '\\n')\n"
        for name in [f"tool/{script}" for script in self.CHECKS] + [
            "tool/check_access.py", "tools/validator/published.py",
        ]:  # fmt: skip
            self.write(
                f"engine/{name}",
                stand_in.format(log=str(self.log), name=pathlib.Path(name).name),
            )
        self.ads()
        self.commit(engine)
        self.write("engine.sha", private_cases.git(engine, "rev-parse", "HEAD"))
        self.write(".gitignore", "/engine/\n")
        self.commit(self.private)
        self.out = self.temporary / "built"

    def ads(self, real=""):
        self.write(
            "engine/app/lib/access/ads.dart",
            f"const Set<String> realAdFlavors = {{{real}}};\n",
        )

    def commit(self, where):
        if not (where / ".git").exists():
            private_cases.git(where, "init", "-q")
        for args in (["add", "-A"],
                     ["-c", "user.name=t", "-c", "user.email=t@invalid",
                      "-c", "commit.gpgsign=false", "commit", "-qm", "t",
                      "--allow-empty"]):
            private_cases.git(where, *args)

    def lock_case(self):
        self.write(
            "bundled_cases/access.json",
            '{"access_version": 1, "locked": {"invented": "rewarded_ad"}}',
        )
        self.commit(self.private)

    def build(self, *options, store="bazaar", **kwargs):
        return self.run_script(
            "--store", store, "--build-number", "7", "--out", str(self.out),
            *options, **kwargs,
        )  # fmt: skip

    def unchanged(self):
        engine = self.private / "engine"
        self.assertEqual(private_cases.git(engine, "status", "--porcelain"), "")
        self.assertFalse((engine / private_cases.OVERRIDES).exists())

    def refused(self, why, *options, built=False, **kwargs):
        self.log.unlink(missing_ok=True)
        code, output, calls = self.build(*options, **kwargs)
        self.assertNotEqual(code, 0, output)
        self.assertIn(why, output)
        self.assertFalse(self.out.exists())
        self.assertEqual(list(self.temporary.glob(".store-*")), [])
        self.assertEqual("flutter build" in calls, built, calls)
        self.unchanged()
        return output

    def test_builds_as_ci_and_writes_what_signing_takes(self):
        code, output, calls = self.build(
            extra_env={"UNCOMPRESSED_NATIVE_LIBS": "1"}
        )
        self.assertEqual(code, 0, output)
        pin = (self.private / "engine.sha").read_text().strip()
        (built,) = [x for x in calls.splitlines() if x.startswith("flutter build")]
        symbols = self.private / "engine/app/build/symbols"
        self.assertEqual(
            built,
            "flutter build apk --release --no-pub --flavor bazaar --split-per-abi "
            "--target-platform=android-arm,android-arm64 --build-number=7 "
            f"--split-debug-info={symbols} --dart-define=GIT_SHA={pin}",
        )
        self.assertIn("uncompressed=None", calls)
        names = [f"app-{abi}-bazaar-release.apk"
                 for abi in ("armeabi-v7a", "arm64-v8a")]
        self.assertEqual(
            sorted(p.name for p in self.out.iterdir()),
            sorted([*names, "sums.txt", "symbols"]),
        )
        self.assertEqual(len(list((self.out / "symbols").iterdir())), 2)
        self.assertEqual(
            (self.out / "sums.txt").read_text(),
            "".join(
                f"{hashlib.sha256((self.out / n).read_bytes()).hexdigest()}  {n}\n"
                for n in names
            ),
        )
        ran = calls.splitlines()
        for wanted in (
            f"published.py check {self.private / 'cases'}",
            "check_access.py bazaar",
        ):
            self.assertIn(wanted, ran)
        for script in self.CHECKS:
            self.assertTrue(any(x.startswith(script) for x in ran), script)
        (cases,) = [x for x in ran if x.startswith("check_apk_cases.py")]
        self.assertIn(f"--case {self.case} ", cases)
        self.assertIn("--access", cases)
        self.assertIn(f"check_apk_manifest.py bazaar --commit {pin} ", calls)
        self.assertIn("check_apk_launcher.py bazaar ", calls)
        self.unchanged()

    def test_a_locked_case_needs_a_real_provider_of_the_flavor(self):
        self.lock_case()
        for store in ("bazaar", "myket"):
            said = self.refused(f"{store} locks invented", store=store)
            self.assertIn("Nothing was built", said)
            self.assertIn("realAdFlavors", said)
        engine = self.private / "engine"
        self.ads("'myket'")
        self.commit(engine)
        self.write("engine.sha", private_cases.git(engine, "rev-parse", "HEAD"))
        self.commit(self.private)
        self.refused("bazaar locks invented")
        code, output, _ = self.build(store="myket")
        self.assertEqual(code, 0, output)

    IDS = ("11111111-2222-3333-4444-555555555555",
           "66666666-7777-8888-9999-000000000000")

    def properties(self, *stores, ids=IDS):
        self.write("ads.properties", "".join(
            f"{s}.app={ids[0]}\n{s}.rewarded={ids[1]}\n" for s in stores))
        self.commit(self.private)

    def test_the_ids_go_to_gradle_and_the_check_and_are_never_printed(self):
        self.properties("bazaar")
        code, output, calls = self.build(extra_env={
            "GAMEONE_AD_IDS_BAZAAR": "from:the-shell",
            "GAMEONE_AD_IDS_MYKET": "from:the-shell",
        })
        self.assertEqual(code, 0, output)
        ran = calls.splitlines()
        self.assertIn(f"ids BAZAAR={':'.join(self.IDS)}", ran)
        self.assertIn("ids MYKET=None", ran)
        (ads,) = [x for x in ran if x.startswith("check_apk_ads.py")]
        self.assertIn(
            f"check_apk_ads.py bazaar --ids {self.private / 'ads.properties'} ", ads)
        self.assertIn("check_apk_billing.py --ad-sdk ", calls)
        self.assertNotIn("placeholder", output)
        for value in self.IDS:
            self.assertNotIn(value, output)

    def test_without_ids_of_the_store_it_is_the_placeholder(self):
        for stores in ((), ("myket",)):
            if stores:
                self.properties(*stores)
            shutil.rmtree(self.out, ignore_errors=True)
            code, output, calls = self.build(
                extra_env={"GAMEONE_AD_IDS_BAZAAR": "from:the-shell"})
            self.assertEqual(code, 0, output)
            self.assertIn("ids BAZAAR=None", calls.splitlines())
            self.assertIn("the APKs get the placeholder", output)

    def test_a_bad_ids_file_stops_before_any_tool(self):
        for ids, why in (
            (("NO-AD-ID", self.IDS[1]), "not an id"),
            ((check_apk_ads.TEST_IDS[0], self.IDS[1]), "a test id"),
        ):
            self.properties("bazaar", ids=ids)
            self.log.unlink(missing_ok=True)
            code, output, calls = self.build()
            self.assertEqual((code, calls), (1, ""), output)
            self.assertIn(why, output)
            self.assertNotIn(ids[0], output)

    def test_the_folder_is_committed_with_its_access_file(self):
        self.write("cases/example/locales/fa.json", '{"a": "b"}')
        self.refused("not as committed")
        (self.private / "bundled_cases/access.json").unlink()
        self.edit("bundled_cases/pubspec.yaml", "flutter:\n  assets:\n    - access.json\n", "")
        self.commit(self.private)
        self.refused("is needed for a store build")

    def test_a_failing_check_leaves_nothing(self):
        for script in self.CHECKS + ["published.py"]:
            folder = "tools/validator" if script == "published.py" else "tool"
            good = (self.private / f"engine/{folder}/{script}").read_text()
            self.write(f"engine/{folder}/{script}", "raise SystemExit(1)\n")
            self.commit(self.private / "engine")
            self.write(
                "engine.sha",
                private_cases.git(self.private / "engine", "rev-parse", "HEAD"),
            )
            self.commit(self.private)
            self.refused(f"{script}' failed", built=script != "published.py")
            self.write(f"engine/{folder}/{script}", good)

    def test_exactly_the_two_apks_within_the_limit(self):
        self.refused("over the download limit", built=True, apk_bytes=20_000_001)
        self.refused("expected exactly", built=True, extra_env={"EXTRA_APK": "1"})

    def test_nothing_of_an_earlier_build_is_kept(self):
        app = self.private / "engine/app"
        # Ignored by the real repository's .gitignore.
        exclude = self.private / "engine/.git/info/exclude"
        exclude.write_text(".dart_tool/\nbuild/\n")
        stale = [app / "build/app/intermediates/x", app / ".dart_tool/flutter_build/x"]
        for path in stale:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("x")
        code, output, _ = self.build()
        self.assertEqual(code, 0, output)
        for path in stale:
            self.assertFalse(path.exists(), path)

    def test_every_apk_has_its_symbols(self):
        self.refused("expected 2 symbol files, found 1", built=True,
                     extra_env={"NO_SYMBOLS": "arm64"})

    def test_the_place_is_checked_again_after_the_build(self):
        parent = self.temporary / "parent"
        parent.mkdir()
        self.out = parent / "out"
        self.refused("others can write", built=True,
                     extra_env={"OPEN_FOLDER": str(parent)})
        self.assertEqual(list(parent.iterdir()), [])

    def test_compare_runs_before_anything_is_written(self):
        other = self.temporary / "other"
        other.mkdir()
        self.refused("--compare: no app-armeabi-v7a-myket-release.apk",
                     "--compare", str(other), built=True)

    def test_out_is_new_and_outside(self):
        for out in (self.private / "engine/x", self.private / "cases/x",
                    self.private / "saves/x", self.private / "bundled_cases/x"):
            self.out = out
            self.refused("--out may not be in")
        # The private folder itself, another repository, and a worktree of one.
        public = self.temporary / "public"
        (public / ".git").mkdir(parents=True)
        worktree = self.temporary / "worktree"
        worktree.mkdir()
        (worktree / ".git").write_text("gitdir: elsewhere", encoding="utf-8")
        for out in (self.private / "x", public / "a/b", worktree / "x"):
            self.out = out
            self.refused("--out may not be in a git folder")
            self.assertFalse(out.exists())
        self.out = self.temporary
        code, output, calls = self.build()
        self.assertEqual(code, 1, output)
        self.assertIn("already exists", output)
        self.assertNotIn("flutter build", calls)

    @unittest.skipIf(os.name == "nt", "Unix permissions")
    def test_the_output_is_the_owners_alone(self):
        before = os.umask(0)
        self.addCleanup(os.umask, before)
        code, output, _ = self.build()
        self.assertEqual(code, 0, output)
        found = [self.out, *self.out.rglob("*")]
        self.assertGreater(len(found), 5)
        for path in found:
            self.assertEqual(
                path.stat().st_mode & 0o777, 0o700 if path.is_dir() else 0o600, path
            )

    @unittest.skipIf(os.name == "nt", "symlinks")
    def test_no_synced_folder_and_no_link(self):
        self.out = self.temporary / "Dropbox/built"
        self.refused("synced or shared")
        (self.temporary / "real").mkdir()
        (self.temporary / "link").symlink_to(self.temporary / "real")
        self.out = self.temporary / "link/built"
        self.refused("through a symlink")

    def test_on_windows_only_with_the_owners_word(self):
        out = self.temporary / "built"
        with mock.patch.object(private_cases.private_output, "windows",
                               return_value=True):
            with self.assertRaisesRegex(private_cases.Failed, "folder-checked"):
                private_cases.check_out(self.private, out)
            self.assertEqual(private_cases.check_out(self.private, out, True),
                             out.resolve())
        passed = []
        with mock.patch.object(private_cases, "verify",
                               side_effect=lambda *a: passed.append(a)), \
                contextlib.redirect_stdout(io.StringIO()):
            for options in ([], ["--private-folder-checked"]):
                private_cases.main(["x", "--store", "bazaar", "--build-number", "1",
                                    "--out", "y", *options])
        self.assertEqual([a[-1] for a in passed], [False, True])
        # And verify() hands it on to the check of --out.
        stop = private_cases.Failed("stop")
        names = ("check_data", "check_pin", "check_tree", "check_access_file")
        with mock.patch.multiple(private_cases,
                                 **{name: mock.DEFAULT for name in names}), \
                mock.patch.object(private_cases, "check_out",
                                  side_effect=stop) as checks:
            for checked in (False, True):
                with self.assertRaisesRegex(private_cases.Failed, "stop"):
                    private_cases.verify(self.private, store="bazaar", number=1,
                                         out=out, checked=checked)
        self.assertEqual([c.args[2] for c in checks.call_args_list], [False, True])

    def test_the_options(self):
        for options in (
            ["--private-folder-checked"],
            ["--store", "bazaar", "--out", "x"],
            ["--store", "bazaar", "--build-number", "1"],
            ["--store", "bazaar", "--build-number", "1", "--out", "x", "--apk"],
            ["--store", "mock", "--build-number", "1", "--out", "x"],
            ["--out", "x"],
            ["--compare", "x"],
        ):
            code, output, calls = self.run_script(*options)
            self.assertEqual(code, 2, options)
            self.assertEqual(calls, "", options)

    def test_the_checks_are_those_of_ci_on_a_store_flavor(self):
        workflow = (ROOT / ".github/workflows/android.yml").read_text("utf-8")
        step = workflow.split("name: Check sizes, store SDKs and checksums")[1]
        step = step.split("- uses:")[0]
        self.assertEqual(
            re.findall(r"tool/(check_apk_\w+\.py)", step), self.CHECKS
        )
        self.assertNotIn("--obfuscate", workflow)
        self.assertNotIn("--store ", workflow)


class CompareTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.top = pathlib.Path(temporary.name)
        self.built, self.other = self.top / "bazaar", self.top / "myket"
        for folder, flavor in ((self.built, "bazaar"), (self.other, "myket")):
            folder.mkdir()
            for abi in private_cases.STORE_ABIS:
                self.apk(folder, abi, flavor)
        import sign_mock

        def badging(apk):
            with zipfile.ZipFile(apk) as archive:
                return tuple(json.loads(archive.read("meta.json")))

        patch = mock.patch.object(sign_mock, "badging", badging)
        patch.start()
        self.addCleanup(patch.stop)

    def apk(self, folder, abi, flavor, code=7, text=b"a", access=b"{}"):
        packages = "assets/flutter_assets/packages/"
        with zipfile.ZipFile(folder / f"app-{abi}-{flavor}-release.apk", "w") as apk:
            apk.writestr("meta.json", json.dumps(["ir.x", code, "1.0"]))
            apk.writestr(f"{packages}case_x/case.json", b"{}")
            apk.writestr(f"{packages}case_x/locales/fa.json", text)
            apk.writestr(f"{packages}bundled_cases/access.json", access)

    def compare(self):
        private_cases.compare_stores(self.built, "bazaar", self.other)

    def test_the_same_build(self):
        self.compare()

    def test_what_differs_is_refused(self):
        for why, change in (
            ("id or version differs", {"code": 8}),
            ("differ from the myket build", {"text": b"b"}),
            ("differ from the myket build", {"access": b" {}"}),
        ):
            for abi in private_cases.STORE_ABIS:
                self.apk(self.other, abi, "myket", **change)
                with self.assertRaisesRegex(private_cases.Failed, why):
                    self.compare()
                self.apk(self.other, abi, "myket")
        (self.other / "app-arm64-v8a-myket-release.apk").unlink()
        with self.assertRaisesRegex(private_cases.Failed, "no app-arm64-v8a-myket"):
            self.compare()


class RefusalTest(Private):
    def refused(self, why):
        code, output, calls = self.run_script()
        self.assertEqual(code, 1, output)
        self.assertIn(why, output)
        self.assertEqual(calls, "", "a tool ran on refused content")

    def pubspec(self, old, new):
        self.edit("cases/example/pubspec.yaml", old, new)

    def listing(self, old, new):
        self.edit("bundled_cases/pubspec.yaml", old, new)

    def test_a_private_override(self):
        for text in (
            private_cases.OVERRIDE_TEXT + "  detective_engine:\n    path: ../x\n",
            "dependency_overrides:\n  bundled_cases:\n    path: ../../other\n",
        ):
            self.write("pubspec_overrides.yaml", text)
            self.refused("writes the override itself")

    def test_nested_overrides(self):
        for folder, why in (
            ("bundled_cases", "writes the override itself"),
            ("cases/example", "not case data"),
        ):
            self.write(f"{folder}/pubspec_overrides.yaml", "dependency_overrides:\n")
            self.refused(why)
            (self.private / folder / "pubspec_overrides.yaml").unlink()

    def test_a_path_outside_cases(self):
        self.listing("../cases/example", "../outside")
        self.refused("wrong: case_example")

    def test_an_added_outside_package(self):
        self.listing("dependencies:", "dependencies:\n  extra:\n    path: ../extra")
        self.refused("wrong: extra")

    def test_hosted_git_and_sdk_dependencies(self):
        original = (self.private / "bundled_cases/pubspec.yaml").read_text()
        for dependency in (
            "  extra: 1.0.0",
            "  extra: any",
            "  extra:\n    git: ../repository",
            "  extra:\n    hosted: example\n    version: 1.0.0",
            "  extra:\n    sdk: flutter",
        ):
            self.write("bundled_cases/pubspec.yaml",
                       original.replace("dependencies:", f"dependencies:\n{dependency}"))
            self.refused("wrong: extra")

    def test_other_sections(self):
        for name in ("bundled_cases/pubspec.yaml", "cases/example/pubspec.yaml"):
            original = (self.private / name).read_text()
            for section in ("dev_dependencies", "dependency_overrides",
                            "executables", "hooks"):
                self.write(name, f"{original}\n{section}:\n  extra: any\n")
                self.refused("keys not allowed")
            self.write(name, original)

    def test_a_flutter_section_in_the_list(self):
        with (self.private / "bundled_cases/pubspec.yaml").open("a") as pubspec:
            pubspec.write("flutter:\n  assets:\n    - a\n")
        self.refused("repeated")

    def test_another_asset_in_the_list(self):
        self.edit("bundled_cases/pubspec.yaml", "- access.json", "- other.json")
        self.refused("exactly access.json")

    def test_the_access_file(self):
        def lock(case):
            self.write("bundled_cases/access.json",
                       '{"access_version": 1, "locked": {"%s": "rewarded_ad"}}' % case)

        lock("invented")
        code, output, _ = self.run_script()
        self.assertEqual(code, 0, output)
        self.make_tree_clean()
        lock("nobody")
        code, output, _ = self.run_script()
        self.assertEqual(code, 1, output)
        self.assertIn("not a bundled case", output)

    def test_no_access_file_as_before(self):
        (self.private / "bundled_cases/access.json").unlink()
        text = (self.private / "bundled_cases/pubspec.yaml").read_text()
        self.write("bundled_cases/pubspec.yaml", text.replace("flutter:\n  assets:\n    - access.json\n", ""))
        code, output, _ = self.run_script()
        self.assertEqual(code, 0, output)

    def test_dependencies_of_a_case(self):
        self.pubspec("flutter:", "dependencies:\n  extra: any\nflutter:")
        self.refused("keys not allowed")

    def test_flutter_extras(self):
        original = (self.case / "pubspec.yaml").read_text()
        for extra in ("plugin:\n    platforms: x", "fonts:\n    - x",
                      "shaders:\n    - a", "deferred-components:\n    - a"):
            key = extra.split(":")[0].replace("-", "_")
            self.write("cases/example/pubspec.yaml", original.replace(
                "flutter:", "flutter:\n  " + extra.replace("deferred-components", key)))
            self.refused("only a list of assets")

    def test_an_asset_transformer(self):
        self.pubspec("- case.json", "- path: case.json\n      transformers: x")
        self.refused("not a plain value")

    def test_asset_paths(self):
        original = (self.case / "pubspec.yaml").read_text()
        for asset in ("../other/case.json", "assets/../../x", "/etc/hostname",
                      "assets/%2e%2e/x", "packages/x/y", "pubspec.yaml",
                      "assets/missing.png", "./case.json"):
            self.write("cases/example/pubspec.yaml",
                       original.replace("- case.json", f"- {asset}"))
            self.refused("is not a data path")

    def test_a_register_is_data_but_not_an_asset(self):
        self.write("cases/example/published.json", "{}")
        private_cases.check_case(self.case)
        original = (self.case / "pubspec.yaml").read_text()
        self.write("cases/example/pubspec.yaml",
                   original.replace("- case.json", "- published.json"))
        self.refused("is not a data path")

    def test_files_that_are_not_data(self):
        for name in ("lib/a.dart", "assets/a.dart", "hook/build.dart",
                     "android/build.gradle", "build.yaml", "analysis_options.yaml",
                     "assets/.hidden/a.png", "locales/deep/fa.json", "extra.json"):
            self.write(f"cases/example/{name}", "x")
            self.refused("not case data")
            top = self.case / name.split("/")[0]
            if name.startswith(("assets/", "locales/")):
                top = self.case / "/".join(name.split("/")[:2])
            shutil.rmtree(top) if top.is_dir() else top.unlink()

    def test_another_file_beside_the_list(self):
        self.write("bundled_cases/lib/a.dart", "x")
        self.refused("only pubspec.yaml")

    def test_symlinks(self):
        outside = self.temporary / "outside"
        outside.mkdir()
        (outside / "a.png").write_text("x")
        for name, target in (
            ("cases/example/assets/a.png", outside / "a.png"),
            ("cases/example/assets/linked", outside),
            ("cases/linked", self.case),
        ):
            (self.private / name).symlink_to(target)
            self.refused("linked" if name.startswith("cases/linked") else "symlink")
            (self.private / name).unlink()
        for name in ("bundled_cases", "cases"):
            (self.private / name).rename(outside / name)
            (self.private / name).symlink_to(outside / name)
            self.refused("is not a folder")
            (self.private / name).unlink()
            (outside / name).rename(self.private / name)

    def test_an_unlisted_case_folder(self):
        shutil.copytree(self.case, self.private / "cases/second")
        self.edit("cases/second/pubspec.yaml", "case_example", "case_second")
        self.refused("wrong: case_second")

    def test_a_listed_but_missing_case(self):
        with (self.private / "bundled_cases/pubspec.yaml").open("a") as pubspec:
            pubspec.write("  case_gone:\n    path: ../cases/gone\n")
        self.refused("wrong: case_gone")

    def test_a_folder_without_a_case(self):
        (self.case / "case.json").unlink()
        self.refused("no case.json")

    def test_package_names(self):
        self.pubspec("name: case_example", "name: case_nilan_folio")
        self.refused("the name must be case_example")

    def test_a_name_already_taken(self):
        for folder in ("a-b", "a_b"):
            shutil.copytree(self.case, self.private / "cases" / folder)
            self.edit(f"cases/{folder}/pubspec.yaml", "case_example", "case_a_b")
        self.refused("is taken")

    def test_yaml_that_could_be_read_two_ways(self):
        original = (self.case / "pubspec.yaml").read_text()
        for old, new, why in (
            ("publish_to: none", "publish_to: none\npublish_to: none", "repeated"),
            ("flutter:", "flutter: {}\nflutter:", "not a plain value"),
            ("name: case_example", "name: &a case_example", "not a plain value"),
            ("name: case_example", 'name: "case_example"', "not a plain value"),
            ("publish_to: none", "<<: *a", "not 'key: value'"),
            ("publish_to: none", "publish_to: none\n  more", "unexpected line"),
            ("publish_to: none", "publish_to:\tnone", "printable ASCII"),
        ):
            self.write("cases/example/pubspec.yaml", original.replace(old, new))
            self.refused(why)


class SameAsElsewhereTest(unittest.TestCase):
    def test_media_suffixes_are_the_validators(self):
        source = (ROOT / "tools/validator/validate.py").read_text(encoding="utf-8")
        table = source.split("SIGNATURES = {")[1].split("\n}")[0]
        self.assertEqual(
            tuple(re.findall(r'"(\.\w+)":', table)), private_cases.MEDIA
        )

    def test_media_names_match_the_shared_examples(self):
        fixture = ROOT / "packages/engine/test/fixtures/packages.json"
        checked = 0
        for case in json.loads(fixture.read_text(encoding="utf-8"))["cases"]:
            if not case["name"].startswith("media: "):
                continue
            asset = case["ops"][0][2]
            # A leading dot is refused here whatever follows it.
            hidden = asset["path"].rsplit("/", 1)[-1].startswith(".")
            if asset["kind"] == "image" and asset["status"] == "final" and not hidden:
                with self.subTest(asset["path"]):
                    checked += 1
                    self.assertEqual(private_cases.allowed_in_case(asset["path"]),
                                     case["engine"] == "ok")
        self.assertGreater(checked, 8)

    def test_the_download_limit_is_that_of_ci(self):
        workflow = (ROOT / ".github/workflows/android.yml").read_text(encoding="utf-8")
        self.assertIn(f"-gt {private_cases.DOWNLOAD_LIMIT} ]", workflow)


class PublicTreeTest(unittest.TestCase):
    """A lock file from a private build names private cases."""

    def test_the_committed_lock_names_no_other_case(self):
        packages, _ = private_cases.lock_parts(
            (ROOT / private_cases.LOCK).read_text(encoding="utf-8")
        )
        local = {name for name, lines in packages.items() if "source: path" in lines}
        # Add a new package of this repository here.
        self.assertLessEqual(
            local, {"bundled_cases", "case_nilan_folio", "detective_billing",
                    "detective_engine"}
        )


if __name__ == "__main__":
    unittest.main()
