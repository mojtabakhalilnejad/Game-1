import contextlib
import functools
import io
import json
import pathlib
import subprocess
import tempfile
import unittest
from unittest import mock

import measure_install as measure


PKG = measure.smoke.PACKAGE
DATA = f"/data/data/{PKG}"


def size(installed=26_000_000, so_files=3):
    keys = ("apk", "lib", "oat", "code_dir", "data", "all")
    return {**dict.fromkeys(keys, 1), "installed": installed, "so_files": so_files}


def result(**kwargs):
    look = {"left_bytes": 0, "held_bytes": None}
    install = {
        "peak": 2,
        "kept": 1,
        "kept_settled": 0,
        "stable": "yes",
        "settle_seconds": 3.0,
        "look_right_after": look,
        "look_settled": look,
        "samples": 9,
        "seconds": 1.5,
        "after_seconds": 0.4,
        "after_late": False,
    }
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


def verified():
    """As after smoke.use_emulator(), which adb command lines need."""
    return mock.patch.object(measure.smoke, "_serial", "emulator-5554")


def done(stdout="", code=0, stderr=""):
    return subprocess.CompletedProcess([], code, stdout.encode(), stderr.encode())


class VerifiedCase(unittest.TestCase):
    def setUp(self):
        patch = verified()
        patch.start()
        self.addCleanup(patch.stop)


class ParseTest(VerifiedCase):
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
        with mock.patch.object(measure.subprocess, "run", return_value=done(f"4\t{DATA}")):
            self.assertEqual(measure.du(DATA), 4096)
        for bad in ("", "4\t/b", f"4\t{DATA}\n4\t{DATA}"):
            with mock.patch.object(measure.subprocess, "run", return_value=done(bad)):
                with self.assertRaises(measure.smoke.SmokeFailure):
                    measure.du(DATA)

    def test_pm_path(self):
        folder = "/data/app/ir.baazistudio.lastvisit-Ab_c-d=="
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
        # The mock one, and those of a private test build and of adtest (never
        # measured here).
        self.assertEqual(gradle.count("applicationIdSuffix"), 3)
        self.assertEqual(measure.package_of("mock"), measure.smoke.PACKAGE)


CODE = "/data/app/ir.baazistudio.lastvisit-1"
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


class UnpackedLibrariesTest(VerifiedCase):
    def sizes(self, lib_du, find):
        """sizes() with adb answering as the emulator does."""

        def adb(args, **kwargs):
            command = " ".join(args[4:])
            if command == f"pm path {PKG}":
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
            found = measure.sizes(PKG, problems, "size")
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


class InstallTest(VerifiedCase):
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
            mock.patch.object(measure, "repeat_safe_change"),
            mock.patch.object(measure, "remove_files"),
            mock.patch.object(measure, "ask", return_value=True),
            mock.patch.object(measure, "read_free", side_effect=free),
            mock.patch.object(measure, "settle", return_value=(900 * 1024, True, 3)),
            mock.patch.object(measure, "look", return_value={}),
            mock.patch.object(measure.subprocess, "Popen", side_effect=popen),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            found = measure.install(
                "a.apk", pathlib.Path(out), self.DEVICE, "p", problems, update=True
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
        self.assertEqual(found["kept_settled"], 100 * 1024)
        self.assertEqual(found["stable"], "yes")
        self.assertEqual(found["samples"], 2)

    def test_a_bad_sample_fails_but_the_app_stays_installed(self):
        found, problems = self.install(self.row(900) + "junk\n", [1024, 1024])
        self.assertIsNone(found["peak"])
        self.assertEqual(found["kept"], 0)
        self.assertEqual(len(problems), 1)
        self.assertIn("junk", problems[0])


class ReadAfterTest(VerifiedCase):
    def install(self, delay, repeats=0, fails=False):
        """install() whose reading after pm install takes delay seconds."""
        clock = [100.0]
        reads = []

        def pm_install(*args, **kwargs):
            clock[0] += 30  # Not part of the delay.
            return True

        def read_free(device):
            reads.append(device)
            if len(reads) == 2:
                clock[0] += delay
                measure.smoke.retries += repeats
                if fails:
                    raise measure.smoke.SmokeFailure("no df")
            return 1000

        def popen(args, stdout):
            stdout.write(b"/dev/a 9 1 500 1% /data\n")
            stdout.flush()
            return mock.Mock(**{"poll.return_value": 0})

        printed = io.StringIO()
        with (
            tempfile.TemporaryDirectory() as out,
            mock.patch.object(measure.smoke, "retries", 2),  # Earlier ones do not count.
            mock.patch.object(measure.time, "monotonic", lambda: clock[0]),
            mock.patch.object(measure.smoke, "adb"),
            mock.patch.object(measure, "repeat_safe_change"),
            mock.patch.object(measure, "remove_files"),
            mock.patch.object(measure, "ask", side_effect=pm_install),
            mock.patch.object(measure, "read_free", side_effect=read_free),
            mock.patch.object(measure, "settle", return_value=(900, True, 3)),
            mock.patch.object(measure, "look", return_value={}),
            mock.patch.object(measure.subprocess, "Popen", side_effect=popen),
            contextlib.redirect_stdout(printed),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            found = measure.install("a", pathlib.Path(out), "/dev/a", "p", [])
        text = measure.table("27", {"myket": {"compressed": {"install": found}}})
        rows = {
            title: line.partition(title)[2].split()
            for line in text.splitlines()
            for title in ("install: kept, right after", "install: read after, seconds")
            if title in line
        }
        return found, printed.getvalue(), list(rows.values())

    def test_normal(self):
        found, printed, rows = self.install(measure.LATE_SECONDS)
        self.assertEqual(found["after_seconds"], measure.LATE_SECONDS)
        self.assertFalse(found["after_late"])
        self.assertNotIn("late", printed)
        self.assertEqual(rows, [["failed", "0"], ["failed", "5.0"]])

    def test_late_by_repeat(self):
        found, printed, rows = self.install(1, repeats=1)
        self.assertTrue(found["after_late"])
        self.assertEqual(found["kept"], 0)
        self.assertIn("late: free space was read 1.0 s", printed)
        self.assertIn("1 repeats", printed)
        self.assertEqual(rows, [["failed", "late"], ["failed", "1.0", "late"]])

    def test_late_by_time(self):
        found, printed, rows = self.install(200)
        self.assertEqual(found["after_seconds"], 200)
        self.assertTrue(found["after_late"])
        self.assertIn("200.0 s after pm install ended, 0 repeats", printed)
        self.assertEqual(rows, [["failed", "late"], ["failed", "200.0", "late"]])

    def test_a_failed_reading(self):
        found, printed, rows = self.install(200, repeats=2, fails=True)
        self.assertIsNone(found["after_seconds"])
        self.assertFalse(found["after_late"])
        self.assertNotIn("late", printed)
        self.assertEqual(rows, [["failed", "failed"]] * 2)


class SettleTest(unittest.TestCase):
    def settle(self, readings):
        clock = [0]

        def sleep(seconds):
            clock[0] += seconds

        with (
            mock.patch.object(measure.time, "sleep", side_effect=sleep),
            mock.patch.object(measure.time, "monotonic", lambda: clock[0]),
            mock.patch.object(measure, "read_free", side_effect=readings),
        ):
            return measure.settle("/dev/a", 0)

    def test_waits_for_readings_that_stay_together(self):
        step = 10 * measure.STABLE_BYTES
        self.assertEqual(self.settle([step, step, step, step]), (step, True, 4))

    def test_gives_up_at_the_limit(self):
        readings = [n * 1_000_000 for n in range(1, 30)]
        free, stable, waited = self.settle(readings)
        self.assertFalse(stable)
        self.assertEqual((free, waited), (15_000_000, measure.SETTLE_LIMIT))


OLD = f"{measure.APPS}/p-1/base.apk"
# What LOOK prints: two processes hold the old base.apk, one of them twice.
LOOKED = f"""\
17000\t{CODE}
8\t/data/app/vmdl7.tmp
FD-OK
F 600 42 1000 {OLD} (deleted)
N 600 system_server\0\0
MAPS-OK
M 600 42 ? {OLD} (deleted)
N 600 system_server\0\0
M 900 42 ? {OLD} (deleted)
N 900 com.android.launcher3\0
M 900 42 ? {OLD} (deleted)
N 900 com.android.launcher3\0
END
"""


class LookTest(VerifiedCase):
    def look(self, stdout, stderr="", code=CODE):
        def adb(args, **kwargs):
            if args[4:6] == ["pm", "path"]:
                return done(f"package:{code}/base.apk\n")
            return done(stdout, 0, stderr)

        printed = io.StringIO()
        with (
            mock.patch.object(measure.subprocess, "run", side_effect=adb),
            contextlib.redirect_stdout(printed),
        ):
            found = measure.look(PKG, "x")
        return found, printed.getvalue()

    def test_leftovers_and_held_files_with_their_process(self):
        gone = "ls: /proc/77/fd: No such file or directory\n"
        found, printed = self.look(LOOKED, gone)
        self.assertEqual(found["left"], [(8192, "/data/app/vmdl7.tmp")])
        self.assertEqual(found["left_bytes"], 8192)
        # One inode, counted once.
        self.assertEqual(found["held_bytes"], 1000)
        self.assertEqual(
            [(e["process"], e["how"], e["bytes"]) for e in found["held"]],
            [
                ("system_server", "open", 1000),
                ("system_server", "mapped", None),
                ("com.android.launcher3", "mapped", None),
            ],
        )
        self.assertIn("by com.android.launcher3 (pid 900", printed)

    def test_nothing_found_is_zero(self):
        found, _ = self.look(f"4\t{CODE}\nFD-OK\nMAPS-OK\nEND\n")
        self.assertEqual((found["left_bytes"], found["held_bytes"]), (0, 0))

    def test_unreadable_is_unknown_not_zero(self):
        denied = "ls: /proc/600/fd: Permission denied\n"
        for stdout, stderr in (
            ("", ""),
            ("END\n", ""),
            (f"4\t{CODE}\nMAPS-OK\nEND\n", ""),
            (f"4\t{CODE}\nFD-OK\nMAPS-OK\n", ""),
            (f"4\t{CODE}\nFD-OK\nMAPS-OK\nEND\n", denied),
        ):
            found, printed = self.look(stdout, stderr)
            self.assertIsNone(found["held_bytes"], stdout)
            self.assertIn("deleted but open or mapped: unknown", printed)
        # The current code folder must be listed.
        found, printed = self.look("FD-OK\nMAPS-OK\nEND\n")
        self.assertIsNone(found["left_bytes"])
        self.assertIn("left in /data/app: unknown", printed)

    def test_a_held_file_of_unknown_size_is_not_zero(self):
        only_mapped = f"FD-OK\nMAPS-OK\nM 9 42 ? {OLD} (deleted)\nN 9 x\nEND\n"
        found, _ = self.look(only_mapped)
        self.assertEqual(len(found["held"]), 1)
        self.assertIsNone(found["held_bytes"])

    def test_adb_timeout_is_unknown(self):
        expired = subprocess.TimeoutExpired("adb", 60)
        with (
            mock.patch.object(measure.subprocess, "run", side_effect=expired),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            found = measure.look(PKG, "x")
        self.assertEqual((found["left"], found["held"]), (None, None))


class NewOnlyTest(VerifiedCase):
    OTHERS = "8\t/data/app/SmokeTest\n"

    def test_entries_from_before_the_first_install_are_listed_once(self):
        listing = f"{self.OTHERS}4\t/data/app/ir.baazistudio.lastvisit-1\nEND\n"
        printed = io.StringIO()
        with (
            mock.patch.object(measure.subprocess, "run", return_value=done(listing)),
            contextlib.redirect_stdout(printed),
        ):
            found = measure.list_preexisting()
        # Ours is printed but not remembered: its name can be used again.
        self.assertEqual(found, {"/data/app/SmokeTest"})
        self.assertIn("2 entries", printed.getvalue())

    def test_only_new_entries_are_listed_later(self):
        output = f"4\t{CODE}\n{self.OTHERS}8\t/data/app/vmdl7.tmp\n"
        output += "FD-OK\nMAPS-OK\nEND\n"
        printed = io.StringIO()

        def adb(args, **kwargs):
            if args[4:6] == ["pm", "path"]:
                return done(f"package:{CODE}/base.apk\n")
            return done(output)

        with (
            mock.patch.object(measure, "preexisting", {"/data/app/SmokeTest"}),
            mock.patch.object(measure.subprocess, "run", side_effect=adb),
            contextlib.redirect_stdout(printed),
        ):
            found = measure.look(PKG, "x")
        self.assertEqual(found["left"], [(8192, "/data/app/vmdl7.tmp")])
        self.assertNotIn("SmokeTest", printed.getvalue())

    def test_an_unreadable_listing_is_unknown(self):
        for bad in (done(""), done("", 1, "denied"), done("du: no\nEND\n")):
            with (
                mock.patch.object(measure.subprocess, "run", return_value=bad),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                self.assertIsNone(measure.list_preexisting(), bad)


class ReleasedTest(VerifiedCase):
    def held(self, path, inode, size):
        return {"path": path, "inode": inode, "bytes": size}

    def test_released(self):
        big = self.held("/a", 1, 10_000_000)
        self.assertEqual(
            measure.released([big], []), {"files": 1, "bytes": 10_000_000}
        )
        unsized = self.held("/b", None, None)
        self.assertEqual(
            measure.released([unsized], []), {"files": 1, "bytes": None}
        )
        for before, after in (
            ([big], [big]),
            ([], [big]),
            (None, []),
            ([big], None),
            ([self.held("/c", 3, 4096)], []),
        ):
            self.assertIsNone(measure.released(before, after), (before, after))

    def test_a_distorted_kept_says_so(self):
        looks = [{"held": [self.held("/a", 1, 138_000_000)]}, {"held": []}]

        def popen(args, stdout):
            stdout.write(b"/dev/a 9 1 500 1% /data\n")
            stdout.flush()
            return mock.Mock(**{"poll.return_value": 0})

        printed = io.StringIO()
        with (
            tempfile.TemporaryDirectory() as out,
            mock.patch.object(measure.smoke, "adb"),
            mock.patch.object(measure, "repeat_safe_change"),
            mock.patch.object(measure, "remove_files"),
            mock.patch.object(measure, "ask", return_value=True),
            mock.patch.object(measure, "read_free", side_effect=[1000, 139_000_000]),
            mock.patch.object(measure, "settle", return_value=(2000, True, 3)),
            mock.patch.object(measure, "look", side_effect=[*looks, looks[1]]),
            mock.patch.object(measure.subprocess, "Popen", side_effect=popen),
            contextlib.redirect_stdout(printed),
        ):
            found = measure.install("a", pathlib.Path(out), "/dev/a", "p", [])
        self.assertEqual(found["kept"], 1000 - 139_000_000)
        self.assertIn("kept is distorted", printed.getvalue())
        whole = {**result(), "update": found}
        text = measure.table("27", {"myket": {"compressed": whole}})
        rows = [x for x in text.splitlines() if "update: kept" in x]
        self.assertEqual([x.split()[-1] for x in rows], ["distorted"] * 2)
        self.assertNotIn(str(found["kept"]), text)


SILENT = done(code=255)


class RetryTest(VerifiedCase):
    def setUp(self):
        super().setUp()
        for module, name, value in (
            (measure.smoke, "retries", 0),
            (measure, "preexisting", None),
            (measure.smoke, "unanswered", []),
        ):
            patch = mock.patch.object(module, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        patch = mock.patch.object(measure.time, "sleep")
        self.sleep = patch.start()
        self.addCleanup(patch.stop)
        patch = mock.patch.object(measure.smoke, "use_emulator")
        self.verify = patch.start()
        self.addCleanup(patch.stop)

    def run_adb(self, answers, action):
        """(value or failure, adb command lines, printed) of action()."""
        printed = io.StringIO()
        with (
            mock.patch.object(measure.subprocess, "run", side_effect=answers) as run,
            contextlib.redirect_stdout(printed),
        ):
            try:
                value = action()
            except measure.smoke.SmokeFailure as failure:
                value = failure
        return value, [call.args[0] for call in run.call_args_list], printed.getvalue()

    def df(self):
        return measure.read_free("/dev/block/vdc")

    def test_silent_once_then_answered(self):
        answers = [done(), SILENT, done(DF_24)]  # sync, df, df
        value, ran, printed = self.run_adb(answers, self.df)
        self.assertEqual(value, 6092144 * 1024)
        self.assertEqual(len(ran), 3)
        self.assertEqual(ran[1], ran[2])
        self.assertEqual(
            printed,
            "MEASURE-RETRY df -k /data: exit 255 and no output, asking again "
            "(2 of 3)\n",
        )
        self.assertEqual(measure.smoke.retries, 1)
        self.sleep.assert_called_once_with(0.5)
        self.verify.assert_called_once_with("emulator-5554")
        self.assertIn("probes asked again: 1", measure.table("27", {}))

    def test_silent_every_time_fails(self):
        value, ran, printed = self.run_adb(
            [SILENT] * 4, lambda: measure.du(DATA)
        )
        self.assertIsInstance(value, measure.smoke.SmokeFailure)
        self.assertRegex(str(value), "exit 255, stdout '', stderr '', asked 3 times")
        self.assertEqual(len(ran), 3)
        self.assertEqual(printed.count("MEASURE-RETRY"), 2)
        self.assertIn("(3 of 3)", printed)
        self.assertEqual(measure.smoke.retries, 2)

    def test_the_same_serial_is_verified_before_every_repeat(self):
        events = []

        def adb(args, **kwargs):
            events.append(("probe", args[2]))
            return SILENT

        self.sleep.side_effect = lambda seconds: events.append("pause")
        self.verify.side_effect = lambda serial: events.append(("verify", serial))
        with mock.patch.dict(measure.smoke.os.environ, ANDROID_SERIAL="emulator-1"):
            self.run_adb(adb, lambda: measure.du(DATA))
        probe = ("probe", "emulator-5554")
        again = ["pause", ("verify", "emulator-5554"), probe]
        self.assertEqual(events, [probe, *again, *again])

    def test_a_failed_verification_sends_nothing_more(self):
        def refuse(serial):
            measure.smoke._serial = None  # As use_emulator() leaves it.
            raise measure.smoke.NotVerified(f"{serial} is not ready")

        self.verify.side_effect = refuse
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors):
            value, ran, printed = self.run_adb(
                [SILENT, done(f"4\t{DATA}")], lambda: measure.du(DATA)
            )
            later, more, _ = self.run_adb([done()], lambda: measure.du(DATA))
        self.assertIs(type(value), measure.smoke.SmokeFailure)
        for text in (str(value), errors.getvalue(), measure.smoke.unanswered[0]):
            self.assertIn("exit 255, stdout '', stderr ''", text)
            self.assertIn("emulator-5554 is not ready", text)
        self.assertEqual((len(ran), printed, measure.smoke.retries), (1, "", 0))
        self.assertIsInstance(later, measure.smoke.NotVerified)
        self.assertEqual(more, [])

    def test_other_failures_are_not_asked_again(self):
        for answer in (
            done(code=255, stderr="error: closed"),
            done(code=255, stderr="\n"),
            done(f"4\t{DATA}", 255, stderr="error: closed"),
            done(code=1),
            done(code=254),
            done(code=-9),
            done(),
            done("odd"),
            subprocess.TimeoutExpired("adb", 60),
        ):
            value, ran, printed = self.run_adb(
                [answer, done(f"4\t{DATA}")], lambda: measure.du(DATA)
            )
            self.assertIsInstance(value, measure.smoke.SmokeFailure, answer)
            self.assertEqual((len(ran), printed), (1, ""), answer)
        self.assertEqual(measure.smoke.retries, 0)
        self.verify.assert_not_called()

    def test_ask_read_refuses_other_commands(self):
        for command in (
            ("pm", "install", "a.apk"),
            ("am", "start", PKG),
            ("input", "tap", "1", "2"),
            ("rm", "-f", measure.STOP),
            ("settings", "put", "global", "a", "0"),
            ("du", "-s", "-k", "/sdcard"),
            ("du", "-s", "-k", f"{DATA}/.."),
            ("find", "/data/app", "-type", "f"),
            (f"find {DATA} -delete",),
            (f"find {DATA} -exec rm {{}} \\;",),
            ("cat /proc/mounts; rm y",),
            ("if [ -e /a ]; then echo present; else echo absent; fi",),
        ):
            with self.assertRaisesRegex(ValueError, "nothing was sent", msg=command):
                self.run_adb([], lambda: measure.ask_read(str, *command))
            with mock.patch.object(measure.subprocess, "run") as run:
                with self.assertRaises(ValueError):
                    measure.ask_read(str, *command)
            run.assert_not_called()

    def test_ask_does_not_repeat(self):
        value, ran, _ = self.run_adb(
            [SILENT] * 3, lambda: measure.ask(str, "pm", "install", "a.apk")
        )
        self.assertIsInstance(value, measure.smoke.SmokeFailure)
        self.assertEqual(len(ran), 1)

    def test_a_silent_pm_install_runs_once(self):
        def adb(args, **kwargs):
            return SILENT if args[4:6] == ["pm", "install"] else done()

        def popen(args, stdout):
            return mock.Mock(**{"poll.return_value": 0})

        with (
            tempfile.TemporaryDirectory() as out,
            mock.patch.object(measure, "read_free", return_value=1),
            mock.patch.object(measure, "look", return_value={}),
            mock.patch.object(measure, "wait_for_sample"),
            mock.patch.object(measure.subprocess, "Popen", side_effect=popen),
        ):
            value, ran, printed = self.run_adb(
                adb,
                lambda: measure.install(
                    "a.apk", pathlib.Path(out), "/dev/a", "p", []
                ),
            )
        self.assertIsInstance(value, measure.smoke.SmokeFailure)
        self.assertIn("pm install", str(value))
        self.assertEqual(sum(a[4:6] == ["pm", "install"] for a in ran), 1)
        self.assertNotIn("MEASURE-RETRY", printed)

    def update_with_a_silent(self, silent, times):
        """An update where the command starting with silent gets no answer the
        first times. Returns (result, problems, commands run)."""
        left = [times]

        def adb(args, **kwargs):
            command = " ".join(args[4:])
            if command.startswith(silent) and left[0]:
                left[0] -= 1
                return SILENT
            return done("Success" if args[4:6] == ["pm", "install"] else "")

        def popen(args, stdout):
            stdout.write(b"/dev/a 9 1 500 1% /data\n")
            stdout.flush()
            return mock.Mock(**{"poll.return_value": 0})

        problems = []
        free = [
            mock.patch.object(measure, "read_free", return_value=600 * 1024),
            mock.patch.object(measure, "settle", return_value=(1024, True, 3)),
            mock.patch.object(measure, "look", return_value={}),
            mock.patch.object(measure.subprocess, "Popen", side_effect=popen),
        ]
        with tempfile.TemporaryDirectory() as out, contextlib.ExitStack() as stack:
            for patch in free:
                stack.enter_context(patch)
            stack.enter_context(contextlib.redirect_stderr(io.StringIO()))
            found, ran, _ = self.run_adb(
                adb,
                lambda: measure.install(
                    "a.apk", pathlib.Path(out), "/dev/a", "p", problems, update=True
                ),
            )
        return found, problems, [" ".join(args[4:]) for args in ran]

    def test_a_silent_touch_is_asked_again(self):
        found, problems, ran = self.update_with_a_silent("touch", 1)
        self.assertEqual(problems, [])
        self.assertEqual(found["peak"], 100 * 1024)
        self.assertEqual(sum(x.startswith("touch") for x in ran), 2)

    def test_a_cleanup_that_cannot_be_checked_keeps_the_numbers(self):
        cleanup = f"rm -f {measure.REMOTE_APK}"
        # The probe gets the mock's empty answer, which is not "absent".
        found, problems, ran = self.update_with_a_silent(cleanup, 1)
        self.assertEqual(found["peak"], 100 * 1024)
        self.assertEqual((found["kept"], found["samples"]), (0, 1))
        self.assertEqual(len(problems), 1)
        self.assertIn(f"update, cleanup: {cleanup}", problems[0])
        self.assertEqual(sum(x.startswith(cleanup) for x in ran), 1)
        self.assertEqual(sum(x.startswith("pm install") for x in ran), 1)

    def remove(self, *answers, paths=(measure.REMOTE_APK,)):
        """remove_files() with these adb answers, in order."""
        value, ran, printed = self.run_adb(
            list(answers), lambda: measure.remove_files(*paths)
        )
        ran = [" ".join(args[4:]) for args in ran]
        self.assertEqual(len(ran), len(answers))
        self.assertFalse([x for x in ran if "pm install" in x])
        return value, ran, printed

    def test_rm_answered(self):
        value, ran, printed = self.remove(done())
        self.assertEqual((value, printed), (None, ""))
        self.assertEqual(ran, [f"rm -f {measure.REMOTE_APK}"])
        self.verify.assert_not_called()

    def test_silent_rm_then_absent(self):
        paths = (measure.REMOTE_APK, measure.STOP)
        value, ran, printed = self.remove(
            SILENT, done("absent\n"), done("absent\r\n"), paths=paths
        )
        self.assertIsNone(value)
        self.verify.assert_called_once_with("emulator-5554")
        for path, probe in zip(paths, ran[1:]):
            self.assertIn(f"[ -e {path} ]", probe)
            self.assertIn("echo present; else echo absent", probe)
        self.assertEqual(printed.count("MEASURE-RETRY rm -f"), 1)
        self.assertIn("checked: absent", printed)

    def test_present_then_removed_on_the_second_try(self):
        events = []
        answers = iter([SILENT, done("present"), done(), done("absent")])

        def adb(args, **kwargs):
            events.append(args[4].split()[0])
            return next(answers)

        self.verify.side_effect = lambda serial: events.append("verify")
        value, _, printed = self.run_adb(
            adb, lambda: measure.remove_files(measure.STOP)
        )
        self.assertIsNone(value)
        self.assertEqual(events, ["rm", "verify", "if", "verify", "rm", "if"])
        self.assertIn("removing once more", printed)

    def test_only_the_file_still_there_is_removed_again(self):
        _, ran, _ = self.remove(
            SILENT,
            done("absent"),
            done("present"),
            done(),
            done("absent"),
            paths=(measure.REMOTE_APK, measure.STOP),
        )
        self.assertEqual(ran[3], f"rm -f {measure.STOP}")

    def test_still_present(self):
        for second in (done(), SILENT):
            value, ran, _ = self.remove(
                SILENT, done("present"), second, done("present")
            )
            self.assertIn("exit 255, stdout '', stderr ''", str(value))
            self.assertIn("still present after a second rm -f", str(value))
            self.assertEqual(sum(x.startswith("rm") for x in ran), 2)

    def test_a_silent_second_rm_is_verified_before_the_probe(self):
        value, _, _ = self.remove(SILENT, done("present"), SILENT, done("absent"))
        self.assertIsNone(value)
        self.assertEqual(self.verify.call_count, 3)

    def test_no_answer_from_the_probe(self):
        value, ran, _ = self.remove(SILENT, SILENT, SILENT, SILENT)
        self.assertRegex(str(value), "^rm -f .*; then: if .*asked 3 times")
        self.assertEqual(sum(x.startswith("rm") for x in ran), 1)
        self.assertEqual(len(measure.smoke.unanswered), 1)

    def test_odd_output_is_not_absent(self):
        for odd in (
            done(),
            done("no"),
            done("absent\nerror"),
            done("absent", 1),
            done(code=255, stderr="error: closed"),
        ):
            value, ran, printed = self.remove(SILENT, odd)
            self.assertRegex(str(value), "^rm -f .*; then: if ", odd)
            self.assertEqual(printed, "", odd)

    def test_an_rm_with_a_message_fails_at_once(self):
        failed = done(code=1, stderr="Permission denied")
        for answers in ((failed,), (SILENT, done("present"), failed)):
            value, _, _ = self.remove(*answers)
            self.assertIn("Permission denied", str(value))
        self.assertEqual(self.verify.call_count, 2)

    def test_only_the_fixed_paths_are_removed(self):
        for paths in (
            (),
            ("x",),
            ("/data/local/tmp/*",),
            (f"{measure.STOP} /data",),
            (measure.REMOTE_APK, "/data"),
        ):
            with mock.patch.object(measure.subprocess, "run") as run:
                with self.assertRaises(ValueError):
                    measure.remove_files(*paths)
            run.assert_not_called()

    def refuse(self):
        def refuse(serial):
            measure.smoke._serial = None  # As use_emulator() leaves it.
            raise measure.smoke.NotVerified("gone")

        self.verify.side_effect = refuse

    def test_not_verified_after_a_silent_rm_sends_nothing_more(self):
        self.refuse()
        for answers in ([SILENT], [SILENT, done("present"), SILENT]):
            measure.smoke._serial = "emulator-5554"
            if len(answers) > 1:  # Refused only after the second rm.
                first = [None, None]
                refuse = self.verify.side_effect
                self.verify.side_effect = lambda serial: (
                    first.pop() if first else refuse(serial)
                )
            problems = []
            with contextlib.redirect_stderr(io.StringIO()):
                _, ran, _ = self.run_adb(
                    [*answers, done("absent")],
                    lambda: [
                        measure.attempt(
                            problems, "cleanup", measure.remove_files, measure.STOP
                        ),
                        measure.attempt(problems, "later", measure.du, DATA),
                    ],
                )
            self.assertEqual(len(ran), len(answers))
            self.assertIn("exit 255", problems[0])
            self.assertIn("could not be verified again: gone", problems[0])
            self.assertIn("no verified emulator", problems[1])
        self.assertEqual(len(measure.smoke.unanswered), 2)

    def test_refused_between_the_probe_and_the_second_rm(self):
        self.refuse()
        refuse = self.verify.side_effect
        passes = [None]  # Only the verification before the probe succeeds.
        self.verify.side_effect = lambda serial: (
            passes.pop() if passes else refuse(serial)
        )
        problems = []
        with contextlib.redirect_stderr(io.StringIO()):
            _, ran, printed = self.run_adb(
                [SILENT, done("present"), done(), done("absent")],
                lambda: [
                    measure.attempt(
                        problems, "cleanup", measure.remove_files, measure.STOP
                    ),
                    measure.attempt(problems, "later", measure.du, DATA),
                ],
            )
        self.assertEqual(len(ran), 2)  # The first rm and the probe.
        self.assertEqual(sum(args[4].startswith("rm") for args in ran), 1)
        self.assertEqual(printed, "")
        self.assertEqual(problems[0].count("exit 255"), 1)
        self.assertIn("could not be verified again: gone", problems[0])
        self.assertIn("no verified emulator", problems[1])
        self.assertEqual(len(measure.smoke.unanswered), 1)

    def assert_refused(self, function, commands):
        for command in commands:
            with mock.patch.object(measure.subprocess, "run") as run:
                with self.assertRaises(ValueError, msg=command):
                    function(*command)
            run.assert_not_called()

    def test_ask_read_refuses_every_change(self):
        changes = [("touch", measure.STOP), ("sync",), ("rm", "-f", measure.STOP)]
        changes += [("pm", "install", measure.REMOTE_APK)]
        for flavor in measure.FLAVORS:
            package = measure.package_of(flavor)
            changes += [("am", "force-stop", package), ("am", "start", "-W", package)]
        self.assert_refused(functools.partial(measure.ask_read, str), changes)

    def test_repeat_safe_change_takes_only_its_fixed_commands(self):
        self.assert_refused(
            measure.repeat_safe_change,
            (
                (),
                ("df", "-k", "/data"),
                ("cat", "/proc/mounts"),
                ("getprop", "ro.build.version.sdk"),
                ("pm", "path", "ir.baazistudio.lastvisit"),
                ("du", "-s", "-k", DATA),
                (f"if [ -e {measure.STOP} ]; then echo present; else echo absent; fi",),
                ("rm", "-f", measure.STOP),
                ("pm", "install", measure.REMOTE_APK),
                ("am", "start", "-W", "ir.baazistudio.lastvisit"),
                ("am", "force-stop", "other.app"),
                ("am", "force-stop", "ir.baazistudio.lastvisit", "x"),
                ("touch", "/data/x"),
                ("sync; reboot",),
            ),
        )
        for command in measure.safe_changes():
            value, ran, _ = self.run_adb(
                [SILENT, done()], lambda: measure.repeat_safe_change(*command[1:])
            )
            self.assertIs(value, True, command)
            self.assertEqual(len(ran), 2, command)

    def test_the_two_lists_share_nothing(self):
        self.assertFalse(set(measure.safe_changes()) & set(measure.probes()))

    def test_a_change_with_output_and_255_is_not_run_again(self):
        for action in (
            lambda: measure.repeat_safe_change("sync"),
            lambda: measure.remove_files(measure.STOP),
        ):
            value, ran, printed = self.run_adb([done("x\n", 255), done()], action)
            self.assertIs(type(value), measure.smoke.Lost)
            self.assertEqual((len(ran), printed), (1, ""))
        self.verify.assert_not_called()

    def test_output_with_255_is_thrown_away_and_asked_again(self):
        for lost in ("yes\n", "ye", "no\n"):
            value, ran, printed = self.run_adb(
                [done(lost, 255), done("yes\n"), done(f"4\t{CODE}/oat")],
                lambda: measure.du_if_there(f"{CODE}/oat"),
            )
            self.assertEqual((value, len(ran)), (4096, 3), lost)
            self.assertEqual(ran[0], ran[1])
            self.assertIn("no stderr, output thrown away", printed)
        value, ran, _ = self.run_adb(
            [done(f"4\t{DATA}", 255), done(f"8\t{DATA}")], lambda: measure.du(DATA)
        )
        self.assertEqual((value, len(ran)), (8192, 2))
        self.assertEqual(self.verify.call_count, 4)

    def test_lost_three_times_names_the_first_cause(self):
        value, ran, _ = self.run_adb(
            [done(f"4\t{DATA}", 255), done("4", 255), SILENT, done(f"4\t{DATA}")],
            lambda: measure.du(DATA),
        )
        self.assertIsInstance(value, measure.smoke.SmokeFailure)
        self.assertIn(f"stdout '4\\t{DATA}', stderr '', asked 3 times", str(value))
        self.assertEqual(len(ran), 3)
        self.assertEqual(measure.smoke.unanswered, [str(value)])

    def test_not_verified_in_the_first_cleanup_stops_the_install(self):
        self.refuse()
        with contextlib.redirect_stderr(io.StringIO()):
            found, problems, ran = self.update_with_a_silent(
                f"rm -f {measure.STOP}", 1
            )
        self.assertIsInstance(found, measure.smoke.SmokeFailure)
        self.assertEqual(ran[-1], f"rm -f {measure.STOP}")
        self.assertFalse([x for x in ran if x.startswith("pm install")])

    def test_a_silent_am_start_runs_once(self):
        def adb(args, **kwargs):
            if args[4:6] == ["am", "start"]:
                return SILENT
            return done("2026-01-01_00:00:00")

        phone = mock.Mock(package="p")
        with mock.patch.object(measure.smoke, "collect_start_failure"):
            value, ran, printed = self.run_adb(adb, lambda: measure.launch(phone))
        self.assertIsInstance(value, measure.smoke.SmokeFailure)
        self.assertEqual(sum(a[4:6] == ["am", "start"] for a in ran), 1)
        self.assertNotIn("MEASURE-RETRY", printed)


class JobFailsTest(VerifiedCase):
    """main() with one probe that never gets an answer."""

    def main(self, silent, verify, **replaced):
        """(exit code, stderr, adb commands) of main()."""
        ran = []

        def adb(args, **kwargs):
            command = " ".join(args[3:])
            ran.append(command)
            if silent in command:
                return SILENT
            answers = {"shell id -u": "0", "shell cat /proc/mounts": "d /data e rw"}
            return done(answers.get(command, ""))

        errors = io.StringIO()
        with tempfile.TemporaryDirectory() as folder:
            for flavor in measure.FLAVORS:
                pathlib.Path(folder, f"app-x86_64-{flavor}-release.apk").touch()
            argv = ["x", "--compressed", folder, "--baseline", folder]
            replaced.setdefault("run_variant", mock.Mock(return_value=({}, [])))
            with (
                mock.patch.object(measure.sys, "argv", [*argv, "--out", folder]),
                mock.patch.object(measure.smoke, "use_emulator", side_effect=verify),
                mock.patch.object(measure.smoke.Phone, "wait_for_boot"),
                mock.patch.object(measure.subprocess, "run", side_effect=adb),
                mock.patch.object(measure.time, "sleep"),
                mock.patch.multiple(measure, **replaced),
                contextlib.redirect_stdout(io.StringIO()),
                contextlib.redirect_stderr(errors),
            ):
                return measure.main(), errors.getvalue(), ran

    def test_attempts_exhausted_in_a_diagnostic_step(self):
        """list_preexisting swallows its own errors; the run still fails."""
        code, errors, _ = self.main("ls /data/app", None)
        self.assertEqual(code, 1)
        self.assertIn("asked 3 times", errors)

    def test_attempts_exhausted(self):
        code, errors, ran = self.main(
            "getprop", None, list_preexisting=mock.Mock(return_value=None)
        )
        self.assertEqual(code, 1)
        self.assertIn("FAILED: API level:", errors)
        self.assertIn("asked 3 times", errors)
        self.assertEqual(sum("getprop" in x for x in ran), 3)

    def test_a_step_that_failed_fills_its_cells_and_is_reported(self):
        failed = {**result(), "install": None, "update": None}
        code, errors, _ = self.main(
            "no such command",
            None,
            list_preexisting=mock.Mock(return_value=None),
            run_variant=mock.Mock(return_value=(failed, ["update: why"])),
            FLAVORS=("mock",),
        )
        self.assertEqual(code, 1)
        self.assertIn("FAILED: mock compressed: update: why", errors)
        text = measure.table("27", {"mock": {"compressed": failed}})
        rows = [x for x in text.splitlines() if "update: " in x or "install: " in x]
        self.assertEqual(len(rows), 2 * len(measure.space_rows("update")))
        for row in rows:
            self.assertEqual(row.split()[-2:], ["failed", "failed"], row)

    def test_a_cleanup_that_never_answers_fails_the_run(self):
        def run_variant(flavor, variant, apk, out, device):
            measure.attempt([], "cleanup", measure.remove_files, measure.STOP)
            return result(), []

        code, errors, ran = self.main(
            "stop-sampling",
            None,
            list_preexisting=mock.Mock(return_value=None),
            run_variant=run_variant,
            FLAVORS=("mock",),
        )
        self.assertEqual(code, 1)
        self.assertIn("asked 3 times", errors)

    def test_a_failed_verification(self):
        # In a diagnostic step, which alone never fails a run, and then with the
        # real run_variant(), which must get through without a device.
        def verify(serial):
            if serial is None:  # main()'s own, first verification.
                return
            measure.smoke._serial = None
            raise measure.smoke.NotVerified("gone")

        code, errors, ran = self.main(
            "ls /data/app", verify, run_variant=measure.run_variant
        )
        self.assertEqual(code, 1)
        self.assertEqual(errors.count("could not be verified again: gone"), 2)
        self.assertIn("FAILED: myket compressed: uninstall:", errors)
        # The silent probe was the last thing sent to the device.
        self.assertIn("ls /data/app", ran[-1])


class ContinueTest(unittest.TestCase):
    def test_one_failed_size_leaves_the_others(self):
        def du(path):
            if path.endswith(f"/data/{PKG}"):
                raise measure.smoke.SmokeFailure("no data")
            return 10

        problems = []
        with (
            mock.patch.object(measure, "ask_read", return_value="/data/app/p-1"),
            mock.patch.object(measure, "du", side_effect=du),
            mock.patch.object(measure, "du_if_there", return_value=5),
            mock.patch.object(measure, "unpacked_libraries", return_value=3),
            mock.patch.object(measure, "dalvik_cache_bytes", return_value=0),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            found = measure.sizes(PKG, problems, "size")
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
                mock.patch.object(measure.smoke, "use_emulator"),
                mock.patch.object(measure.smoke.Phone, "wait_for_boot"),
                mock.patch.object(measure, "list_preexisting", return_value=None),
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
