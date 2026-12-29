import contextlib
import io
import json
import pathlib
import subprocess
import tempfile
import unittest
from unittest import mock

import measure_install as measure


def size(installed=26_000_000, so_files=3):
    keys = ("apk", "lib", "oat", "code_dir", "data", "all")
    return {**dict.fromkeys(keys, 1), "installed": installed, "so_files": so_files}


def result(**kwargs):
    install = {"peak": 2, "kept": 1, "samples": 9, "seconds": 1.5}
    return {
        "download": 10,
        "install": install,
        "update": install,
        "size": size(**kwargs),
        "size_after_update": size(**kwargs),
        "cold_start_ms": [5, 4, 3, 2, 1],
        "cold_start_median_ms": 3,
    }


# The whole output of `df -k /data` on the CI emulators.
DF_24 = """\
Filesystem     1K-blocks   Used Available Use% Mounted on
/dev/block/vdc   6197728 105584   6092144   2% /data/var/run/netns
"""
DF_27 = """\
Filesystem      1K-blocks   Used Available Use% Mounted on
/dev/block/dm-0   6197728 101632   6096096   2% /data/var/run/netns
"""
HEADER, ROW = DF_24.splitlines()


def done(stdout="", code=0, stderr=""):
    return subprocess.CompletedProcess([], code, stdout.encode(), stderr.encode())


class ParseTest(unittest.TestCase):
    def test_df_of_the_emulators(self):
        for output, device, free in (
            (DF_24, "/dev/block/vdc", 6092144),
            (DF_27, "/dev/block/dm-0", 6096096),
        ):
            self.assertEqual(measure.df_free_bytes(output, device), free * 1024)
            crlf = output.replace("\n", "\r\n")
            self.assertEqual(measure.df_free_bytes(crlf, device), free * 1024)

    def test_bad_df(self):
        for bad in (
            "",
            HEADER,
            ROW,
            f"{HEADER}\n{ROW}\n{ROW}",
            f"{HEADER}\n{ROW.replace('6092144', 'unknown')}",
            f"{HEADER}\n{ROW.replace('105584', '-')}",
            f"{HEADER}\n{ROW.replace('vdc', 'vdb')}",
            f"{HEADER}\n{ROW} extra",
            f"{HEADER}\ndf: /data: Permission denied",
        ):
            self.assertIsNone(measure.df_free_bytes(bad, "/dev/block/vdc"), bad)

    def test_device_of_data(self):
        mounts = (
            "rootfs / rootfs ro 0 0\n"
            "/dev/block/vdc /data ext4 rw 0 0\n"
            "/dev/block/vdc /data/var/run/netns ext4 rw 0 0\n"
        )
        self.assertEqual(measure.device_of_data(mounts), "/dev/block/vdc")
        self.assertIsNone(measure.device_of_data("rootfs / rootfs ro 0 0"))

    def test_du(self):
        rows = measure.du_rows("12\t/a\n8\t/b\n")
        self.assertEqual(rows, [(12 * 1024, "/a"), (8 * 1024, "/b")])
        self.assertEqual(measure.du_rows(""), [])
        self.assertIsNone(measure.du_rows("du: /a: No such file"))
        with mock.patch.object(measure.subprocess, "run", return_value=done("4\t/a")):
            self.assertEqual(measure.du("/a"), 4096)
        for bad in ("", "4\t/b", "4\t/a\n4\t/a"):
            with mock.patch.object(measure.subprocess, "run", return_value=done(bad)):
                with self.assertRaises(measure.smoke.SmokeFailure):
                    measure.du("/a")

    def test_pm_path(self):
        folder = "/data/app/ir.gameone.game_app-Ab_c-d=="
        answer = f"package:{folder}/base.apk\n"
        self.assertEqual(measure.apk_folder(answer), folder)
        for bad in ("", answer + answer, f"{folder}/base.apk", "Error: no package"):
            self.assertIsNone(measure.apk_folder(bad), bad)

    def test_total_time(self):
        answer = "Status: ok\nThisTime: 7\nTotalTime: 410\nWaitTime: 500"
        self.assertEqual(measure.total_time(answer), 410)
        for bad in ("Status: ok", "TotalTime: 4", answer + "\nError: x"):
            self.assertIsNone(measure.total_time(bad), bad)

    def test_a_failure_shows_the_raw_output(self):
        with mock.patch.object(
            measure.subprocess, "run", return_value=done("odd", 1, "why")
        ):
            with self.assertRaisesRegex(
                measure.smoke.SmokeFailure, "exit 1, stdout 'odd', stderr 'why'"
            ):
                measure.ask(str, "id", "-u")

    def test_home_label_is_the_apps(self):
        root = pathlib.Path(__file__).resolve().parent.parent
        strings = (root / "app/lib/ui/strings.dart").read_text(encoding="utf-8")
        self.assertIn(f"startCase = '{measure.HOME_LABEL}'", strings)

    def test_application_ids_match_gradle(self):
        root = pathlib.Path(__file__).resolve().parent.parent
        gradle = (root / "app/android/app/build.gradle.kts").read_text()
        self.assertIn(f'applicationId = "{measure.package_of("bazaar")}"', gradle)
        self.assertEqual(gradle.count("applicationIdSuffix"), 1)
        self.assertEqual(measure.package_of("mock"), measure.smoke.PACKAGE)


CODE = "/data/app/ir.gameone.game_app-1"
# `find CODE -type f`: the libraries stay in the APK, or are unpacked. The first
# also has empty lib/ and lib/x86_64/ folders, which -type f leaves out.
FIND_BASELINE = f"{CODE}/base.apk\n{CODE}/oat/x86_64/base.odex\n"
FIND_COMPRESSED = FIND_BASELINE + "".join(
    f"{CODE}/lib/x86_64/{name}\n"
    for name in ("libapp.so", "libflutter.so", "libdatastore_shared_counter.so")
)
# `du -s -k` of the lib folder: two directory blocks, or those and the libraries.
DU_LIB_BASELINE = f"8\t{CODE}/lib\n"
DU_LIB_COMPRESSED = f"17012\t{CODE}/lib\n"


class UnpackedLibrariesTest(unittest.TestCase):
    def sizes(self, lib_du, find):
        """sizes() with adb answering as the emulator does."""

        def adb(args, **kwargs):
            command = " ".join(args[2:])
            if command == "pm path p":
                return done(f"package:{CODE}/base.apk\n")
            if command.startswith("if [ -e "):
                return done("yes\n")
            if command == f"find {CODE} -type f":
                return find
            if command.startswith("find /data/dalvik-cache"):
                return done("")
            path = args[-1]
            if path == f"{CODE}/lib":
                return done(lib_du)
            return done(f"4\t{path}\n")

        problems = []
        with (
            mock.patch.object(measure.subprocess, "run", side_effect=adb),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            found = measure.sizes("p", problems, "size")
        return found, problems

    def judged(self, variant, found):
        return measure.problems_of(variant, {"size": found})

    def test_empty_lib_folders_are_not_libraries(self):
        found, problems = self.sizes(DU_LIB_BASELINE, done(FIND_BASELINE))
        self.assertEqual(problems, [])
        self.assertEqual(found["so_files"], 0)
        # The folders still count in the installed size.
        self.assertEqual((found["lib"], found["installed"]), (8192, 4096 + 8192))
        self.assertEqual(self.judged("baseline", found), [])
        self.assertEqual(
            self.judged("compressed", found), ["size: 0 unpacked .so files"]
        )

    def test_unpacked_libraries(self):
        found, problems = self.sizes(DU_LIB_COMPRESSED, done(FIND_COMPRESSED))
        self.assertEqual(problems, [])
        self.assertEqual(found["so_files"], 3)
        self.assertEqual(found["installed"], 4096 + 17012 * 1024)
        self.assertEqual(self.judged("compressed", found), [])
        self.assertEqual(
            self.judged("baseline", found), ["size: 3 unpacked .so files"]
        )

    def test_one_unpacked_library_fails_the_baseline(self):
        one = done(FIND_BASELINE + f"{CODE}/lib/x86_64/libapp.so\n")
        found, _ = self.sizes(DU_LIB_COMPRESSED, one)
        self.assertEqual(len(self.judged("baseline", found)), 1)

    def test_an_unreadable_listing_fails(self):
        denied = f"find: {CODE}/lib/x86_64: Permission denied\n"
        for bad in (
            done(FIND_BASELINE, 1, denied),
            done("", 1, denied),
            done(""),
            done(denied),
            done(FIND_BASELINE + denied),
            done(f"{CODE}/oat/x86_64/base.odex\n"),
        ):
            found, problems = self.sizes(DU_LIB_BASELINE, bad)
            self.assertIsNone(found["so_files"], bad)
            self.assertEqual(len(problems), 1, bad)
            self.assertIn("unpacked .so files", problems[0])


class InstallTest(unittest.TestCase):
    DEVICE = "/dev/block/vdc"

    def install(self, samples, free):
        def popen(args, stdout):
            stdout.write(samples.encode())
            stdout.flush()
            return mock.Mock(**{"poll.return_value": 0})

        problems = []
        with (
            tempfile.TemporaryDirectory() as out,
            mock.patch.object(measure.smoke, "adb"),
            mock.patch.object(measure.smoke, "shell"),
            mock.patch.object(measure, "ask", return_value=True),
            mock.patch.object(measure, "read_free", side_effect=free),
            mock.patch.object(measure.subprocess, "Popen", side_effect=popen),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            found = measure.install(
                "a.apk", pathlib.Path(out), self.DEVICE, problems, update=True
            )
        return found, problems

    def row(self, free):
        return f"{self.DEVICE} 9 1 {free} 1% /data/var/run/netns\n"

    def test_peak_is_the_least_free_space_seen(self):
        samples = self.row(900) + self.row(400)
        found, problems = self.install(samples, [1000 * 1024, 700 * 1024])
        self.assertEqual(problems, [])
        self.assertEqual(found["peak"], 600 * 1024)
        self.assertEqual(found["kept"], 300 * 1024)
        self.assertEqual(found["samples"], 2)

    def test_a_bad_sample_fails_but_the_app_stays_installed(self):
        found, problems = self.install(self.row(900) + "junk\n", [1024, 1024])
        self.assertIsNone(found["peak"])
        self.assertEqual(found["kept"], 0)
        self.assertEqual(len(problems), 1)
        self.assertIn("junk", problems[0])


class ContinueTest(unittest.TestCase):
    def test_one_failed_size_leaves_the_others(self):
        def du(path):
            if path.endswith("/data/p"):
                raise measure.smoke.SmokeFailure("no data")
            return 10

        problems = []
        with (
            mock.patch.object(measure, "ask", return_value="/data/app/p-1"),
            mock.patch.object(measure, "du", side_effect=du),
            mock.patch.object(measure, "du_if_there", return_value=5),
            mock.patch.object(measure, "unpacked_libraries", return_value=3),
            mock.patch.object(measure, "dalvik_cache_bytes", return_value=0),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            found = measure.sizes("p", problems, "size")
        self.assertEqual((found["installed"], found["data"], found["all"]),
                         (15, None, None))  # fmt: skip
        self.assertEqual(problems, ["size, data: no data"])
        partial = {"size": found, "cold_start_ms": [3]}
        text = measure.table("24", {"mock": {"compressed": partial}})
        self.assertIn("cold starts, compressed: [3]", text)
        self.assertEqual(measure.problems_of("compressed", partial), [])


class JudgeTest(unittest.TestCase):
    def test_limit_and_unpacked_libraries(self):
        limit = measure.check_apk_native.INSTALLED_LIMIT
        self.assertEqual(measure.problems_of("compressed", result()), [])
        over = result(installed=limit + 1)
        self.assertEqual(len(measure.problems_of("compressed", over)), 2)
        # The baseline is for comparison only, but must really be uncompressed.
        self.assertEqual(measure.problems_of("baseline", result(so_files=0)), [])
        self.assertEqual(len(measure.problems_of("baseline", result())), 2)
        none = result(so_files=0)
        self.assertEqual(len(measure.problems_of("compressed", none)), 2)

    def test_runs_every_apk_and_reports_a_failed_one(self):
        def run_variant(flavor, variant, apk, out, device):
            if (flavor, variant) == ("myket", "compressed"):
                return None, ["broken"]
            return result(), []

        stdout, stderr = io.StringIO(), io.StringIO()
        with tempfile.TemporaryDirectory() as folder:
            root = pathlib.Path(folder)
            for flavor in measure.FLAVORS:
                (root / f"app-x86_64-{flavor}-release.apk").touch()
            argv = ["x", "--compressed", folder, "--baseline", folder]
            with (
                mock.patch.object(measure.sys, "argv", [*argv, "--out", folder]),
                mock.patch.object(measure.smoke.Phone, "wait_for_boot"),
                mock.patch.object(measure, "prepare", return_value=("24", "/dev/a")),
                mock.patch.object(measure, "run_variant", side_effect=run_variant),
                contextlib.redirect_stdout(stdout),
                contextlib.redirect_stderr(stderr),
            ):
                self.assertEqual(measure.main(), 1)
            saved = json.loads((root / "results.json").read_text())
        self.assertEqual(list(saved), list(measure.FLAVORS))
        self.assertIn("MEASURE API 24", stdout.getvalue())
        self.assertIn("failed", stdout.getvalue())
        self.assertIn("FAILED: myket compressed: broken", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
