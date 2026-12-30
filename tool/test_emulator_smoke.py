import contextlib
import io
import pathlib
import subprocess
import tempfile
import unittest
from unittest import mock

import emulator_smoke as smoke

SHA = "0123456789abcdef0123456789abcdef01234567"


def line(message, tag="flutter", level="I", pid=100):
    return f"12-29 10:00:00.000  {pid}  {pid} {level} {tag:<8}: {message}"


def report(result="NOT ELIGIBLE", commit=SHA):
    return [
        "Benchmark report (one run)",
        f"Commit: {commit}",
        "",
        f"Result of this run: {result}",
        "  - emulator",
    ]


def log_of(lines, end=True):
    out = [line(f"BENCH| {text}") for text in lines]
    return "\n".join(out + ([line("BENCH| END")] if end else []))


class ReportTest(unittest.TestCase):
    def test_reads_the_report_between_other_lines(self):
        log = line("noise") + "\n" + log_of(report()) + "\n" + line("x", "art")
        self.assertEqual(smoke.report_from_log(log), "\n".join(report()))

    def test_unfinished_report_is_none(self):
        self.assertIsNone(smoke.report_from_log(log_of(report(), end=False)))

    def test_empty_line_without_trailing_space(self):
        log = log_of(report()).replace("BENCH| \n", "BENCH|\n")
        self.assertEqual(smoke.report_from_log(log), "\n".join(report()))

    def test_accepted_results(self):
        for result in ("NOT ELIGIBLE", "INVALID"):
            self.assertEqual(smoke.report_problems("\n".join(report(result)), SHA), [])

    def test_other_results_and_commits_fail(self):
        for result in ("PASS", "FAIL", "N/A"):
            text = "\n".join(report(result))
            self.assertEqual(len(smoke.report_problems(text, SHA)), 1, result)
        text = "\n".join(report(commit="unavailable"))
        self.assertEqual(len(smoke.report_problems(text, SHA)), 1)


class CrashTest(unittest.TestCase):
    def test_our_crashes_and_flutter_errors_are_found(self):
        for bad in (
            line(f"Process: {smoke.PACKAGE}, PID: 100", "AndroidRuntime", "E"),
            line(f"pid: 100  >>> {smoke.PACKAGE} <<<", "DEBUG", "F"),
            line("Fatal signal 11 (SIGSEGV)", "libc", "F"),
            line("[ERROR:flutter/runtime/x.cc(1)] Unhandled Exception: no", level="E"),
            line("Another exception was thrown: no"),
        ):
            self.assertEqual(smoke.crash_lines(bad, {100}), [bad])

    def test_a_store_apps_native_crashes_are_found(self):
        package = smoke.PACKAGES["bazaar"]
        for signal in ("7 (SIGBUS)", "6 (SIGABRT)", "11 (SIGSEGV)"):
            for bad in (
                line(f"Fatal signal {signal}", "libc", "F"),
                line(f"pid: 100  >>> {package} <<<", "DEBUG", "F"),
            ):
                self.assertEqual(smoke.crash_lines(bad, {100}, package), [bad])

    def test_other_processes_and_report_lines_are_ignored(self):
        log = "\n".join(
            [
                line("Process: com.android.phone, PID: 7", "AndroidRuntime", "E"),
                line("Fatal signal 6 (SIGABRT)", "libc", "F", pid=7),
                log_of(report()),
            ]
        )
        self.assertEqual(smoke.crash_lines(log, {100}), [])


def answer(stdout, code=0):
    return subprocess.CompletedProcess([], code, stdout.encode(), b"")


ALIVE = answer("100\r\npidof-exit=0\r\n")
DEAD = answer("pidof-exit=1\n")
OFFLINE = answer("", code=1)
SILENT = subprocess.TimeoutExpired("adb", 20)


class AliveTest(unittest.TestCase):
    def setUp(self):
        verified = mock.patch.object(smoke, "_serial", "emulator-5554")
        verified.start()
        self.addCleanup(verified.stop)
        self.phone = smoke.Phone(pathlib.Path("unused"))
        self.phone.new_launch()

    def check(self, *answers):
        """Runs check_alive; returns the failure text and the number of calls."""
        with (
            mock.patch.object(
                smoke.subprocess, "run", side_effect=list(answers)
            ) as run,
            mock.patch.object(smoke.time, "sleep"),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            try:
                self.phone.check_alive()
            except smoke.SmokeFailure as failure:
                return str(failure), run.call_count
        return None, run.call_count

    def test_reads_only_definite_answers(self):
        self.assertEqual(smoke.read_pidof("7 8\npidof-exit=0"), {7, 8})
        self.assertEqual(smoke.read_pidof("pidof-exit=1"), set())
        for unclear in (
            "",
            "100",
            "pidof-exit=0",
            "pidof-exit=127",
            "error: closed\npidof-exit=1",
        ):
            self.assertIsNone(smoke.read_pidof(unclear), unclear)

    def test_a_missing_process_fails_at_once(self):
        self.assertEqual(self.check(DEAD, ALIVE), ("the app process died", 1))

    def test_no_answer_is_asked_again(self):
        self.assertEqual(self.check(OFFLINE, SILENT, ALIVE), (None, 3))
        self.assertEqual(self.phone.pids, {100})

    def test_a_death_after_no_answer_still_fails(self):
        self.assertEqual(self.check(SILENT, DEAD), ("the app process died", 2))

    def test_lasting_silence_blames_adb_not_the_app(self):
        for silence in (OFFLINE, SILENT, answer("")):
            text, calls = self.check(*[silence] * smoke.ADB_ATTEMPTS)
            self.assertTrue(text.startswith("adb gave no answer"), text)
            self.assertNotIn("died", text)
            self.assertEqual(calls, smoke.ADB_ATTEMPTS)

    def test_a_new_pid_within_a_launch_fails(self):
        restarted = answer("200\npidof-exit=0\n")
        self.assertIsNone(self.check(ALIVE)[0])
        self.assertIn("restarted on its own", self.check(restarted)[0])
        self.phone.new_launch()
        self.assertIsNone(self.check(restarted)[0])


def lost():
    """A command adb lost: exit 255, nothing printed."""
    return subprocess.CompletedProcess([], 255, b"", b"")


DATA = f"/data/data/{smoke.PACKAGE}"
SAVE = f"{DATA}/no_backup/saves/case.json"
APK = f"/data/app/~~a-_1==/{smoke.PACKAGE}-b2==/base.apk"


class ReadAgainTest(unittest.TestCase):
    def setUp(self):
        for target, name, value in (
            (smoke, "_serial", "emulator-5554"),
            (smoke, "retries", 0),
            (smoke, "unanswered", []),
            (smoke.time, "sleep", mock.DEFAULT),
            (smoke, "use_emulator", mock.DEFAULT),
        ):
            args = () if value is mock.DEFAULT else (value,)
            patch = mock.patch.object(target, name, *args)
            patched = patch.start()
            self.addCleanup(patch.stop)
            if name == "use_emulator":
                self.verify, self.patched_use_emulator = patched, patch

    def run_adb(self, answers, action):
        """(value or failure, adb commands, printed) of action()."""
        printed = io.StringIO()
        with (
            mock.patch.object(smoke.subprocess, "run", side_effect=answers) as run,
            contextlib.redirect_stdout(printed),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            try:
                value = action()
            except smoke.SmokeFailure as failure:
                value = failure
        ran = [" ".join(call.args[0][3:]) for call in run.call_args_list]
        return value, ran, printed.getvalue()

    def read(self):
        return smoke.shell_read("dumpsys", "package", smoke.PACKAGE)

    def test_silent_once_then_an_answer(self):
        value, ran, printed = self.run_adb([lost(), answer("said\n")], self.read)
        self.assertEqual(value, "said")
        self.assertEqual(ran, [f"shell dumpsys package {smoke.PACKAGE}"] * 2)
        self.assertEqual(
            printed,
            f"ADB-RETRY adb shell dumpsys package {smoke.PACKAGE}: exit 255 and no output, "
            "asking again (2 of 3)\n",
        )
        self.verify.assert_called_once_with("emulator-5554")

    def test_silent_every_time_fails_naming_command_and_count(self):
        value, ran, _ = self.run_adb([lost()] * 4, self.read)
        self.assertRegex(
            str(value), f"adb shell dumpsys package {smoke.PACKAGE} failed, exit 255: , asked 3 times"
        )
        self.assertEqual(len(ran), 3)

    def test_anything_else_is_not_asked_again(self):
        for found in (
            subprocess.CompletedProcess([], 255, b"", b"error: closed"),
            subprocess.CompletedProcess([], 255, b"part", b"error: closed"),
            answer("", 1),
            subprocess.TimeoutExpired("adb", 60),
        ):
            value, ran, printed = self.run_adb([found, answer("x")], self.read)
            self.assertIsInstance(value, smoke.SmokeFailure, found)
            self.assertEqual((len(ran), printed), (1, ""), found)
        self.verify.assert_not_called()

    def test_output_with_255_is_thrown_away_and_asked_again(self):
        for part in (b"said\n", b"sa"):
            cut = subprocess.CompletedProcess([], 255, part, b"")
            value, ran, printed = self.run_adb([cut, answer("said\n")], self.read)
            self.assertEqual((value, len(ran)), ("said", 2), part)
            self.assertIn("no stderr, output thrown away", printed)

    def test_lost_three_times_names_the_first_cause(self):
        cut = subprocess.CompletedProcess([], 255, b"first", b"")
        value, ran, _ = self.run_adb([cut, lost(), lost(), answer("x")], self.read)
        self.assertIn("exit 255: first, asked 3 times", str(value))
        self.assertEqual(len(ran), 3)

    def test_not_verified_again_sends_nothing_more(self):
        def refuse(serial):
            smoke._serial = None  # As use_emulator() leaves it.
            raise smoke.NotVerified(f"{serial} is not ready")

        self.verify.side_effect = refuse
        value, ran, _ = self.run_adb([lost(), answer("x")], self.read)
        self.assertIn("exit 255", str(value))
        self.assertIn("could not be verified again", str(value))
        later, more, _ = self.run_adb([answer("x")], self.read)
        self.assertEqual((len(ran), more), (1, []))
        self.assertIsInstance(later, smoke.NotVerified)

    def test_every_allowed_read_is_sent(self):
        allowed = (
            ("wait-for-device",),
            ("shell", "getprop", "ro.build.version.sdk"),
            ("shell", "head", "-n", "1", "/proc/meminfo"),
            ("shell", "dumpsys", "package", smoke.PACKAGE),
            ("shell", "dumpsys", "input_method"),
            ("shell", "pm", "path", smoke.PACKAGE),
            ("shell", "find", f"{DATA}/no_backup/saves", "-type", "f"),
            ("shell", "ls", "-d", "-i", DATA),
            ("exec-out", "cat", SAVE),
            ("pull", APK, "out dir/installed.apk"),
        )
        self.assertEqual(len(allowed), len(smoke.READS))
        for command in allowed:
            _, ran, _ = self.run_adb([answer("x")], lambda: smoke.adb_read(*command))
            self.assertEqual(ran, [" ".join(command)])

    def test_anything_else_is_refused_and_nothing_is_sent(self):
        saves = f"{DATA}/no_backup/saves"
        refused = [
            ("shell", *line.split())
            for line in (
                "pm install a.apk",
                f"pm uninstall {smoke.PACKAGE}",
                f"am start -n {smoke.PACKAGE}/.MainActivity",
                f"am force-stop {smoke.PACKAGE}",
                "input tap 1 2",
                f"rm -rf {saves}",
                "settings put global a 0",
                f"find {saves} -type f -delete",
                f"find {saves} -type f -exec rm {{}} +",
                f"find {DATA} -type f",
                "find /sdcard -type f",
                f"ls -d -i {DATA}/..",
                "getprop ro.serialno",
                "dumpsys package other.app",
                "dumpsys input_method --reset",
                "cat /proc/mounts",
            )
        ]
        refused += [
            ("install", "a.apk"),
            ("uninstall", smoke.PACKAGE),
            ("shell",),
            ("exec-out", "cat", "/data/data/other/no_backup/saves/s"),
            ("exec-out", "cat", f"{saves}/../../shared_prefs/x"),
            ("pull", APK, "installed.apk; rm y"),
            ("pull", APK, "a.apk"),
            ("pull", "/data/app/other-1/base.apk", "installed.apk"),
            ("push", "a", "b"),
        ]
        refused += [
            ("exec-out", "cat", f"{saves}/x{bad}")
            for bad in ("; rm y", ";", "|", "&", ">y", "$y", "`y`", "\n", "\nrm y")
        ]
        for command in refused:
            with self.assertRaisesRegex(ValueError, "nothing was sent", msg=command):
                self.run_adb([], lambda: smoke.adb_read(*command))
        with mock.patch.object(smoke.subprocess, "run") as run:
            for command in refused:
                with self.assertRaises(ValueError):
                    smoke.adb_read(*command)
                with self.assertRaises(ValueError):
                    smoke.ask_again(smoke.adb, command)
                if command[0] == "shell":
                    with self.assertRaises(ValueError):
                        smoke.shell_read(*command[1:])
        run.assert_not_called()

    def test_binary_output_is_unchanged(self):
        data = b"\x00\xff\r\n  save \n"
        full = subprocess.CompletedProcess([], 0, data, b"")
        value, _, _ = self.run_adb(
            [lost(), full], lambda: smoke.adb_read("exec-out", "cat", SAVE)
        )
        self.assertEqual(value, data)

    def test_an_invalid_device_is_sent_nothing_but_the_questions(self):
        self.patched_use_emulator.stop()
        listed = answer("List of devices attached\nemulator-5554\tdevice\n")
        value, ran, _ = self.run_adb(
            [lost(), answer(""), listed, answer(""), answer("")], self.read
        )
        self.assertIn("exit 255", str(value))
        self.assertIn("does not say it is an emulator", str(value))
        self.assertEqual(
            ran[1:],
            [
                "wait-for-device",
                "",
                "shell getprop ro.kernel.qemu",
                "shell getprop ro.boot.qemu",
            ][: len(ran) - 1],
        )
        self.assertEqual(sum("dumpsys" in line for line in ran), 1)

    def test_one_read_stays_within_the_stated_time(self):
        self.patched_use_emulator.stop()
        clock = [0.0]

        def adb(args, timeout, **kwargs):
            if "dumpsys" in args:
                clock[0] += timeout
                return lost()
            # The emulator stays silent until just before the bound is over.
            if clock[0] - started[0] < smoke.VERIFY_BOUND - 1:
                clock[0] += timeout
                raise subprocess.TimeoutExpired(args, timeout)
            if args[1] == "devices":
                return answer("List of devices attached\nemulator-5554\tdevice\n")
            return answer("1\n")

        started = [0.0]
        verify = smoke.use_emulator

        def timed(serial):
            started[0] = clock[0]
            return verify(serial)

        def sleep(seconds):
            clock[0] += seconds

        with (
            mock.patch.object(smoke, "use_emulator", timed),
            mock.patch.object(smoke.time, "sleep", sleep),
            mock.patch.object(smoke.time, "monotonic", lambda: clock[0]),
            mock.patch.dict(smoke.os.environ, {smoke.BOUND_VARIABLE: ""}),
        ):
            value, ran, _ = self.run_adb(adb, self.read)
        self.assertIn("asked 3 times", str(value))
        self.assertGreater(clock[0], 3 * 60 + 2 * smoke.VERIFY_BOUND - 2)
        self.assertLessEqual(clock[0], 871)

    def test_commands_that_change_something_are_sent_once(self):
        phone = smoke.Phone(pathlib.Path("."))
        for send in (
            lambda: smoke.adb("install", "-r", "a.apk"),
            lambda: phone.tap((1, 2)),
        ):
            value, ran, printed = self.run_adb([lost(), answer("")], send)
            self.assertIn("exit 255", str(value))
            self.assertEqual((len(ran), printed), (1, ""), ran)

        def adb(args, **kwargs):
            if args[4:6] == ["am", "start"]:
                return lost()
            return answer("2026-01-01_00:00:00\n")

        with mock.patch.object(smoke, "collect_start_failure"):
            value, ran, printed = self.run_adb(
                adb, lambda: smoke.start_app(phone, "launch")
            )
        self.assertIn("exit 255", str(value))
        self.assertEqual(sum(c.startswith("shell am start") for c in ran), 1)
        self.assertNotIn("RETRY", printed)


class DiagnosticsTest(unittest.TestCase):
    def test_prints_the_apps_lines_and_the_deaths(self):
        with tempfile.TemporaryDirectory() as out:
            phone = smoke.Phone(pathlib.Path(out))
            phone.pids, phone.launches = {100}, [{100}]
            killed = line(
                f"Process {smoke.PACKAGE} (pid 100) has died", "ActivityManager"
            )
            lmk = line("Killing 'x' (7)", "lowmemorykiller", pid=7)
            phone.log.write_text(
                "\n".join(
                    [line(f"own {i}") for i in range(200)]
                    + [line("unrelated", "art", pid=7), killed, lmk]
                )
            )
            with (
                mock.patch.object(smoke, "_serial", "emulator-5554"),
                mock.patch.object(smoke.subprocess, "run", side_effect=SILENT),
            ):
                text = smoke.diagnostics(phone)
        for expected in ("[[100]]", killed, lmk, "own 199", "(no answer)"):
            self.assertIn(expected, text)
        self.assertNotIn("unrelated", text)
        self.assertNotIn("own 100\n", text)
        self.assertLess(len(text.splitlines()), 200)

    def test_a_failed_run_prints_them(self):
        stderr = io.StringIO()
        with (
            tempfile.TemporaryDirectory() as out,
            mock.patch.object(
                smoke.sys, "argv", ["x", "--apk", "a", "--sha", SHA, "--out", out]
            ),
            mock.patch.object(smoke, "use_emulator"),
            mock.patch.object(smoke, "_serial", "emulator-5554"),
            mock.patch.object(smoke.Phone, "wait_for_boot"),
            mock.patch.object(smoke, "adb", return_value=b""),
            mock.patch.object(smoke.subprocess, "Popen"),
            mock.patch.object(smoke, "drive", side_effect=smoke.SmokeFailure("broken")),
            mock.patch.object(smoke.time, "sleep"),
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(stderr),
        ):
            self.assertEqual(smoke.main(), 1)
        self.assertIn("--- pids seen, per launch ---", stderr.getvalue())
        self.assertIn("FAILED: broken", stderr.getvalue())


class UiTest(unittest.TestCase):
    def test_finds_the_center_of_a_labelled_node(self):
        xml = (
            "<hierarchy><node text='' content-desc='' bounds='[0,0][720,1280]'>"
            f"<node text='' content-desc='{smoke.OPEN_CHAT}' "
            "bounds='[100,200][300,260]'/></node></hierarchy>"
        )
        self.assertEqual(smoke.find_center(xml, smoke.OPEN_CHAT), (200, 230))
        self.assertIsNone(smoke.find_center(xml, smoke.COPY_REPORT))
        self.assertIsNone(smoke.find_center("", smoke.OPEN_CHAT))

    def test_labels_match_the_app(self):
        root = pathlib.Path(__file__).resolve().parent.parent
        strings = (root / "app/lib/ui/strings.dart").read_text(encoding="utf-8")
        for label in (
            smoke.DEVELOPER_TOOLS,
            smoke.OPEN_CHAT,
            smoke.START_BENCHMARK,
            smoke.COPY_REPORT,
        ):
            self.assertIn(f"'{label}'", strings)
        report_dart = (root / "app/lib/proof/report.dart").read_text(encoding="utf-8")
        self.assertIn(f"'{smoke.PREFIX.strip()}'", report_dart)


class RootTest(unittest.TestCase):
    """become_root() against scripted answers and a clock that only sleep() and
    a hanging command move."""

    OK = (0, b"restarting adbd as root\n")
    CLOSED = (1, b"adb: unable to connect for root: closed\n")
    GONE = (1, b"adb: device 'emulator-5554' not found\n")
    ROOT, SHELL, HANG = (0, b"0\n"), (0, b"2000\n"), None
    LISTED = (0, b"List of devices attached\nemulator-5554\tdevice\n")
    EMULATOR, PHONE = (0, b"1\n"), (0, b"\n")
    UNREADABLE = (1, b"error: closed")

    def setUp(self):
        self.now, self.calls, self.answers = 0.0, [], {}
        for patch in (
            mock.patch.object(smoke, "_serial", "emulator-5554"),
            mock.patch.object(smoke.time, "monotonic", lambda: self.now),
            mock.patch.object(smoke.time, "sleep", self.sleep),
            mock.patch.object(smoke.subprocess, "run", self.run_adb),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def sleep(self, seconds):
        self.now += seconds

    def run_adb(self, line, timeout, **_):
        if line == ["adb", "devices"]:
            name = "devices"
        else:
            self.assertEqual(line[:3], ["adb", "-s", "emulator-5554"])
            name = "getprop" if line[3:5] == ["shell", "getprop"] else line[3]
        self.calls.append(name)
        answers = self.answers[name]
        answer = answers.pop(0) if len(answers) > 1 else answers[0]
        if answer is self.HANG:
            self.now += timeout
            raise smoke.subprocess.TimeoutExpired(line, timeout)
        out, err = answer[1], b""
        if answer[0]:
            out, err = err, out
        return smoke.subprocess.CompletedProcess(line, answer[0], out, err)

    def become_root(self, root, shell, wait=((0, b""),), prop=None):
        self.answers = {
            "root": list(root), "shell": list(shell), "wait-for-device": list(wait),
            "devices": [self.LISTED], "getprop": list(prop or [self.EMULATOR]),
        }  # fmt: skip
        self.out = io.StringIO()
        with contextlib.redirect_stdout(self.out):
            said = smoke.become_root()
        return said, self.out.getvalue().splitlines()

    def retry_lines(self, lines):
        return [x for x in lines if x.startswith("ROOT-RETRY")]

    def test_works_the_first_time_and_says_nothing(self):
        said, lines = self.become_root([self.OK], [self.ROOT])
        self.assertEqual((said, lines), ("restarting adbd as root", []))
        self.assertEqual(self.calls, ["root", "wait-for-device", "shell"])

    def test_closed_at_first(self):
        _, lines = self.become_root([self.CLOSED, self.OK], [self.GONE, self.ROOT])
        self.assertEqual(self.calls.count("root"), 2)
        self.assertEqual(len(lines), 1)
        self.assertIn("after 2 tries", lines[0])
        self.assertIn("unable to connect for root: closed", lines[0])

    def test_still_the_shell_user_at_first(self):
        _, lines = self.become_root([self.OK], [self.SHELL, self.ROOT])
        self.assertEqual(len(lines), 1)
        self.assertIn("id -u answered '2000'", lines[0])

    def test_never_works(self):
        for root, shell, wait, reason in (
            (self.CLOSED, self.SHELL, (0, b""), "root: closed"),
            (self.OK, self.SHELL, (0, b""), "id -u answered '2000'"),
            (self.GONE, self.GONE, self.GONE, "not found"),
            (self.HANG, self.HANG, self.HANG, "no answer in"),
            (self.OK, self.HANG, (0, b""), "no answer in"),
        ):
            with self.subTest(reason=reason, root=root, shell=shell):
                self.now = 0.0
                with (
                    mock.patch.object(smoke, "_serial", "emulator-5554"),
                    contextlib.redirect_stderr(io.StringIO()),
                    self.assertRaisesRegex(smoke.SmokeFailure, reason),
                ):
                    self.become_root([root], [shell], [wait])
                self.assertEqual(self.now, smoke.ROOT_SECONDS)

    def test_a_real_device_after_closed_is_refused_at_once(self):
        for shell in (self.ROOT, self.SHELL, self.GONE):
            with self.subTest(shell=shell), mock.patch.object(
                smoke, "_serial", "emulator-5554"
            ):
                self.now, self.calls = 0.0, []
                with self.assertRaisesRegex(
                    smoke.SmokeFailure, "does not say it is an emulator"
                ):
                    self.become_root([self.CLOSED], [shell], prop=[self.PHONE])
                self.assertEqual(self.calls.count("root"), 1)
                self.assertEqual(self.calls[-1], "getprop")
                self.assertEqual(self.now, smoke.ROOT_PAUSE)
                with self.assertRaises(smoke.NotVerified):
                    smoke.command("uninstall", "x")

    def test_unreadable_for_a_while_after_closed(self):
        unreadable = [self.UNREADABLE, self.HANG, self.UNREADABLE, self.EMULATOR]
        _, lines = self.become_root(
            [self.CLOSED, self.OK], [self.GONE, self.ROOT], prop=unreadable
        )
        self.assertEqual(self.calls.count("root"), 2)
        second = [i for i, name in enumerate(self.calls) if name == "root"][1]
        self.assertGreaterEqual(self.calls[:second].count("getprop"), 4)
        self.assertEqual(len(self.retry_lines(lines)), 1)
        self.assertIn("after 2 tries", lines[-1])
        self.assertEqual(smoke.command("x")[2], "emulator-5554")

    def test_unreadable_to_the_end(self):
        for answer in (self.UNREADABLE, self.HANG):
            with self.subTest(answer=answer), mock.patch.object(
                smoke, "_serial", "emulator-5554"
            ):
                self.now, self.calls = 0.0, []
                with self.assertRaisesRegex(smoke.SmokeFailure, "verified again"):
                    self.become_root([self.CLOSED], [self.ROOT], prop=[answer])
                self.assertEqual(self.now, smoke.ROOT_SECONDS)
                self.assertEqual(self.calls.count("root"), 1)
                self.assertEqual(self.retry_lines(self.out.getvalue().split("\n")), [])
                with self.assertRaises(smoke.NotVerified):
                    smoke.command("uninstall", "x")

    def test_first_root_error_but_already_root_is_logged(self):
        said, lines = self.become_root([self.CLOSED], [self.ROOT])
        self.assertEqual((said, len(lines)), ("", 1))
        self.assertIn("after 1 try, before:", lines[0])
        self.assertIn("unable to connect for root: closed", lines[0])
        self.assertEqual(self.calls.count("root"), 1)
        self.assertIn("getprop", self.calls)

    def test_nothing_is_run_without_a_verified_emulator(self):
        with mock.patch.object(smoke, "_serial", None):
            with self.assertRaises(smoke.NotVerified):
                self.become_root([self.OK], [self.ROOT])
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
