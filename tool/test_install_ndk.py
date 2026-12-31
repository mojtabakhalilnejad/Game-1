"""tool/install_ndk.sh with a small archive and a fake curl."""

import hashlib
import io
import os
import pathlib
import re
import subprocess
import tempfile
import unittest
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "tool/install_ndk.sh"
TEXT = SCRIPT.read_text(encoding="utf-8")
VERSION = re.search(r"^version=(\S+)", TEXT, re.M)[1]
TOP = re.search(r"^top=(\S+)", TEXT, re.M)[1]


BIN = "toolchains/llvm/prebuilt/linux-x86_64/bin"
TOOLS = ("ndk-build", f"{BIN}/clang", f"{BIN}/llvm-strip")


def archive(revision=VERSION, without=None, mode=0o755, changed=None):
    """The same bytes every time: a ZipInfo has a fixed date, a plain name gets
    the clock's. without: a tool that is missing. changed: the one that gets mode."""
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as file:
        properties = zipfile.ZipInfo(f"{TOP}/source.properties")
        file.writestr(properties, f"Pkg.Revision = {revision}\n")
        for tool in TOOLS:
            if tool != without:
                info = zipfile.ZipInfo(f"{TOP}/{tool}")
                info.create_system = 3  # Unix, for the mode
                info.external_attr = (mode if tool == changed else 0o755) << 16
                file.writestr(info, "#!/bin/sh\n")
    return data.getvalue()


class InstallNdkTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = pathlib.Path(folder.name)
        self.sdk = self.dir / "sdk"
        self.sdk.mkdir()
        self.target = self.sdk / "ndk" / VERSION

    def install(self, answers, pinned=None):
        """Runs the script, pinned to the archive given (else the good one). Each
        answer is what one curl writes; None: it fails half way."""
        pinned = archive() if pinned is None else pinned
        text = TEXT
        for name, value in (
            ("size", len(pinned)),
            ("sha1", hashlib.sha1(pinned).hexdigest()),
            ("sha256", hashlib.sha256(pinned).hexdigest()),
        ):
            text, count = re.subn(rf"(?m)^{name}=\S+", f"{name}={value}", text)
            self.assertEqual(count, 1)
        script = self.dir / "install_ndk.sh"
        script.write_text(text)
        tools = self.dir / "tools"
        tools.mkdir(exist_ok=True)
        calls = self.dir / "calls"
        calls.write_text("")
        for number, answer in enumerate(answers, 1):
            (self.dir / f"answer{number}").write_bytes(b"PK half" if answer is None else answer)
            (self.dir / f"code{number}").write_text("18" if answer is None else "0")
        curl = tools / "curl"
        curl.write_text(
            "#!/bin/bash\n"
            f'cd "{self.dir}"; echo "$*" >>calls; n=$(wc -l <calls)\n'
            'while [ "$1" != -o ]; do shift; done\n'
            'cp "answer$n" "$2"; exit "$(cat "code$n")"\n'
        )
        curl.chmod(0o755)
        done = subprocess.run(
            ["bash", str(script)],
            env={
                **os.environ,
                "PATH": f"{tools}:{os.environ['PATH']}",
                "ANDROID_HOME": str(self.sdk),
                "NDK_RETRY_SECONDS": "0",
            },
            capture_output=True,
            text=True,
        )
        self.assertEqual(list(self.sdk.glob(".ndk-staging-*")), [])
        return done, len(calls.read_text().splitlines())

    def test_a_good_archive_is_installed_and_then_left_alone(self):
        done, calls = self.install([archive()])
        self.assertEqual((done.returncode, calls), (0, 1), done.stderr)
        self.assertTrue((self.target / "ndk-build").is_file())
        done, calls = self.install([])
        self.assertEqual((done.returncode, calls), (0, 0), done.stderr)
        self.assertIn("already", done.stdout)

    def test_a_broken_download_is_fetched_again_from_the_start(self):
        whole = archive()
        for bad in (None, whole[:-20], whole[:-1] + b"x", b""):
            with self.subTest(bad=bad):
                done, calls = self.install([bad, whole])
                self.assertEqual((done.returncode, calls), (0, 2), done.stderr)
                subprocess.run(["rm", "-r", str(self.target)], check=True)

    def test_three_bad_downloads_stop_it_and_install_nothing(self):
        done, calls = self.install([None, b"PK", None])
        self.assertEqual((done.returncode, calls), (1, 3), done.stderr)
        self.assertFalse(self.target.exists())

    def test_an_archive_of_another_version_is_not_installed(self):
        other = archive("28.1.1")
        done, _ = self.install([other], pinned=other)
        self.assertNotEqual(done.returncode, 0)
        self.assertFalse(self.target.exists())

    def test_an_archive_without_a_tool_that_runs_is_not_installed(self):
        for tool in TOOLS:
            for bad in (archive(without=tool), archive(changed=tool, mode=0o644)):
                with self.subTest(tool=tool):
                    done, _ = self.install([bad], pinned=bad)
                    self.assertNotEqual(done.returncode, 0)
                    self.assertIn("missing or cannot run", done.stderr)
                    self.assertFalse(self.target.exists())

    def test_an_incomplete_install_in_its_place_fails_and_is_kept(self):
        def missing(path):
            path.unlink()

        def empty(path):
            path.write_text("")

        def not_executable(path):
            path.chmod(0o644)

        def broken_link(path):
            path.unlink()
            path.symlink_to("nowhere")

        for tool in TOOLS:
            for spoil in (missing, empty, not_executable, broken_link):
                with self.subTest(tool=tool, spoil=spoil.__name__):
                    done, _ = self.install([archive()])
                    self.assertEqual(done.returncode, 0, done.stderr)
                    spoil(self.target / tool)
                    before = sorted(self.target.rglob("*"))
                    done, calls = self.install([])
                    self.assertEqual((done.returncode, calls), (1, 0), done.stdout)
                    self.assertIn("missing or cannot run", done.stderr)
                    self.assertEqual(sorted(self.target.rglob("*")), before)
                    subprocess.run(["rm", "-r", str(self.target)], check=True)

    def test_a_link_in_its_place_is_refused(self):
        self.assertEqual(self.install([archive()])[0].returncode, 0)
        real = self.dir / "elsewhere"
        self.target.rename(real)
        for goal in (real, self.dir / "nowhere"):
            with self.subTest(goal=goal.name):
                self.target.symlink_to(goal)
                done, calls = self.install([])
                self.assertEqual((done.returncode, calls), (1, 0), done.stdout)
                self.assertIn("not a real folder", done.stderr)
                self.assertTrue(self.target.is_symlink())
                self.target.unlink()

    def test_something_else_in_its_place_is_not_touched(self):
        self.target.mkdir(parents=True)
        (self.target / "source.properties").write_text("Pkg.Revision = 1.0\n")
        done, calls = self.install([])
        self.assertEqual((done.returncode, calls), (1, 0), done.stderr)
        self.assertEqual(len(list(self.target.iterdir())), 1)


class PinTest(unittest.TestCase):
    def test_the_version_is_that_of_the_build(self):
        gradle = (ROOT / "app/android/app/build.gradle.kts").read_text()
        self.assertEqual(re.findall(r'ndkVersion = "(\S+)"', gradle), [VERSION])

    def test_every_job_that_builds_an_apk_installs_it_first(self):
        building = 0
        for path in sorted((ROOT / ".github/workflows").glob("*.yml")):
            jobs = path.read_text(encoding="utf-8").partition("\njobs:\n")[2]
            for job in re.split(r"(?m)^(?=  [\w-]+:\n)", jobs):
                build = re.search(r"flutter build apk|check_private_mechanism", job)
                if build:
                    building += 1
                    before = job[: build.start()]
                    self.assertIn("- run: tool/install_ndk.sh\n", before, path.name)
        self.assertEqual(building, 4)


if __name__ == "__main__":
    unittest.main()
