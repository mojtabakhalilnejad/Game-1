"""Force stop, a failed start and what is collected then, with a fake adb."""

import contextlib
import io
import pathlib
import subprocess
import tempfile
import unittest
from unittest import mock

import emulator_play as play
import emulator_smoke as smoke
import measure_install as measure

PACKAGE = "ir.gameone.game_app"
TIMEOUT = "Status: timeout\nWaitTime: 10043\nComplete"
OK = "Status: ok\nTotalTime: 400"
LOG = f"""\
12-29 21:45:22.086  1606  7643 I ActivityManager: Start proc 11350:{PACKAGE}/u0a65 for activity x
12-29 21:45:22.200 11350 11350 I flutter : a line that does not name the package
12-29 21:45:22.300   999   999 I other   : unrelated
12-29 21:45:22.400 11350 11350 I flutter : STARTUP main 0 ms
12-29 21:45:22.500 11111 11111 I flutter : STARTUP first-frame 9 ms
"""

STACKS = """\
----- pid 11350 at 2026-12-29 21:45:32 -----
Cmd line: app

"game_app.mock" sysTid=11350
  #00 pc 1 /system/lib64/libc.so (epoll)

"Binder:1" sysTid=11351
  #00 pc 2 /system/lib64/libc.so (ioctl-of-binder)

"worker" sysTid=11352
  #00 pc 3 /system/vendor/lib64/libOpenglSystemCommon.so (read)

"1.raster" sysTid=11353
  #00 pc 4 /data/app/libflutter.so (raster-frame)

----- end 11350 -----
"""


BEGAN = "2026-12-29 21:45:30"


def trace(pid, when, name=PACKAGE, stack="x"):
    return (
        f"----- pid {pid} at {when} -----\nCmd line: {name}\n"
        f"  at {stack}\n----- end {pid} -----\n"
    )


def am(message, pid=1606):
    return f"12-29 21:45:31.000 {pid:5} {pid:5} E ActivityManager: {message}\n"


def flutter(message, pid):
    return f"12-29 21:45:31.100 {pid:5} {pid:5} I flutter : {message}\n"


def done(stdout="", code=0):
    return subprocess.CompletedProcess([], code, stdout.encode(), b"")


class Device:
    """Answers adb commands; `alive` is how many pidof questions still find the
    app after a force stop, None for ever."""

    log = None  # The log stream's file, set by Case.

    def __init__(self, alive=0, start=OK, root=True, broken=False, **changes):
        self.alive, self.start, self.root, self.broken = alive, start, root, broken
        self.left, self.calls, self.running = 0, [], False
        # What the started process (11350) logs, and what else is in /proc.
        self.marks = changes.get("marks", ("first-frame", "library loaded"))
        self.marks_pid = changes.get("marks_pid", 11350)
        self.started = changes.get("started", (11350,))
        self.cmdline = changes.get("cmdline", PACKAGE.encode() + b"\0\0")
        self.logged = changes.get("logged", "")
        self.traces = changes.get("traces", "")

    def write(self, text):
        with self.log.open("a") as log:
            log.write(text)

    def __call__(self, line, **kwargs):
        assert line[:3] == ["adb", "-s", "emulator-5554"], line
        args = " ".join(line[3:])
        self.calls.append(args)
        if args.startswith("shell am force-stop"):
            self.left, self.running = self.alive, False
            return done()
        if args.startswith("shell pidof"):
            if self.left is None or self.left > 0:
                self.left = None if self.left is None else self.left - 1
                return done("11290\npidof-exit=0\n")
            if self.running:
                return done("11350\npidof-exit=0\n")
            return done("pidof-exit=1\n")
        if args.startswith("shell am start"):
            self.running = True
            for pid in self.started:
                self.write(am(f"Start proc {pid}:{PACKAGE}/u0a65 for activity x"))
            for ms, mark in enumerate(self.marks, 7):
                self.write(flutter(f"STARTUP {mark} {ms} ms", self.marks_pid))
            self.write(self.logged)
            return done(self.start)
        if self.broken and not args.startswith("shell log -t"):
            raise subprocess.TimeoutExpired("adb", 20)
        if args.startswith("shell log -t gameone-start "):
            token = args.split()[4]
            self.write(f"12-29 21:45:30.000  900  900 I gameone-start: {token}\n")
            return done(BEGAN.replace(" ", "_") + "\n")
        if args.endswith("/cmdline"):
            if self.cmdline is None:
                return done("", 1)
            return mock.Mock(returncode=0, stdout=self.cmdline, stderr=b"")
        if args.startswith("shell f=$(ls -t /data/anr"):
            return done("/data/anr/traces.txt\n" + self.traces)
        if args == "exec-out screencap -p":
            return mock.Mock(returncode=0, stdout=b"\x89PNG...", stderr=b"")
        if args == "shell id -u":
            return done("0" if self.root else "2000")
        if "dumpsys" in args:
            return done(f"  mResumedActivity: x {PACKAGE}\n  other app\n")
        if args.startswith("shell debuggerd"):
            return done(STACKS)
        if args.startswith("shell kill -3"):
            return done()
        return done("answer of " + args)


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = pathlib.Path(folder.name)
        self.clock = 0.0

        def sleep(seconds):
            self.clock += seconds

        for patch in (
            mock.patch.object(smoke, "_serial", "emulator-5554"),
            mock.patch.object(smoke.time, "sleep", sleep),
            mock.patch.object(smoke.time, "monotonic", lambda: self.clock),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        self.phone = smoke.Phone(self.out, PACKAGE)
        self.phone.log.write_text(LOG)
        patch = mock.patch.object(Device, "log", self.phone.log)
        patch.start()
        self.addCleanup(patch.stop)

    def run_with(self, device, action):
        """(result or raised SmokeFailure, what was printed)."""
        printed = io.StringIO()
        with (
            mock.patch.object(smoke.subprocess, "run", side_effect=device),
            contextlib.redirect_stderr(printed),
            contextlib.redirect_stdout(printed),
        ):
            try:
                return action(), printed.getvalue()
            except smoke.SmokeFailure as failure:
                return failure, printed.getvalue()


class ForceStopTest(Case):
    def test_waits_for_a_process_that_goes_late(self):
        device = Device(alive=3)
        found, _ = self.run_with(device, lambda: measure.launch(self.phone))
        self.assertEqual(found, 400)
        start = next(i for i, c in enumerate(device.calls) if "am start" in c)
        self.assertEqual(sum("pidof" in c for c in device.calls[:start]), 4)

    def test_a_process_that_stays_fails_and_nothing_is_started(self):
        device = Device(alive=None)
        found, _ = self.run_with(device, lambda: measure.launch(self.phone))
        self.assertIn("still has a process 5 s after force-stop", str(found))
        self.assertIn("11290", str(found))
        self.assertFalse(any("am start" in c for c in device.calls))
        self.assertLess(self.clock, smoke.GONE_SECONDS + 1)


class FailedStartTest(Case):
    def test_a_timeout_is_described_before_anything_else_and_still_fails(self):
        own = flutter("own line", 11350) + am("unrelated", 999)
        device = Device(start=TIMEOUT, logged=own)
        found, printed = self.run_with(device, lambda: measure.launch(self.phone))
        self.assertIsInstance(found, smoke.SmokeFailure)
        self.assertIn("Status: timeout", str(found))
        start = next(i for i, c in enumerate(device.calls) if "am start" in c)
        after = device.calls[start + 1 :]
        self.assertFalse([c for c in after if "force-stop" in c or "am start" in c])
        for expected in (
            "shell cat /proc/11350/status",
            "shell cat /proc/11350/wchan",
            "shell debuggerd -b 11350",
            "shell kill -3 11350",
            "shell dumpsys activity activities",
            "shell dumpsys window windows",
        ):
            self.assertIn(expected, after)
        self.assertIn("own line", printed)
        self.assertNotIn("a line that does not name the package", printed)
        self.assertNotIn("unrelated", printed)
        self.assertNotIn("other app", printed)
        self.assertIn("3 of 4 threads shown", printed)
        self.assertNotIn("ioctl-of-binder", printed)
        self.assertLess(
            printed.index('"1.raster"'), printed.index('"game_app.mock"')
        )
        self.assertIn("libOpenglSystemCommon", printed)
        whole = self.out / "start-failure-1-native-11350-all.txt"
        self.assertIn("ioctl-of-binder", whole.read_text())
        startup = (self.out / "start-failure-1-startup.txt").read_text()
        self.assertIn("STARTUP first-frame 7 ms", startup)
        # The lines of before this start are not taken.
        self.assertNotIn("STARTUP main 0 ms", startup)
        for name in ("start-failure-1.png", "start-failure-1-logcat.txt"):
            self.assertTrue((self.out / name).exists(), name)

    def test_without_root_the_stacks_say_so(self):
        device = Device(start=TIMEOUT, root=False)
        _, printed = self.run_with(device, lambda: measure.launch(self.phone))
        self.assertIn("thread stacks need a root adb", printed)
        self.assertFalse(any("debuggerd" in c or "kill" in c for c in device.calls))

    def test_unreadable_output_says_so_and_keeps_the_original_failure(self):
        device = Device(start=TIMEOUT, broken=True)
        found, printed = self.run_with(device, lambda: measure.launch(self.phone))
        self.assertIn("Status: timeout", str(found))
        self.assertIn("unreadable: no answer in 20 s", printed)

    def test_a_crash_of_the_collection_keeps_the_original_failure(self):
        with mock.patch.object(smoke, "_collect", side_effect=ValueError("bug")):
            found, printed = self.run_with(
                Device(start=TIMEOUT), lambda: measure.launch(self.phone)
            )
        self.assertIn("Status: timeout", str(found))
        self.assertIn("START-DIAG stopped early", printed)

    def test_the_smoke_test_and_the_playthrough_collect_too(self):
        player = play.Player(self.phone, mock.Mock(), 1000)

        def drive():
            with mock.patch.object(smoke, "adb", return_value=b"Success"):
                with mock.patch.object(smoke, "shell", side_effect=shell):
                    smoke.drive(self.phone, "a.apk")

        def shell(*args, **kwargs):
            if args[0].startswith("log -t"):
                return BEGAN.replace(" ", "_")
            return TIMEOUT if args[:2] == ("am", "start") else ""

        def launch():
            self.phone.new_launch()
            player.launch()

        with mock.patch.object(self.phone, "force_stop"):
            for action in (drive, launch):
                with mock.patch.object(smoke, "collect_start_failure") as collect:
                    device = Device(start=TIMEOUT)
                    found, _ = self.run_with(device, action)
                self.assertIsInstance(found, smoke.SmokeFailure)
                collect.assert_called_once_with(self.phone)


class SilentStop(Device):
    """gives: what adb returns for each force stop in turn, then it works."""

    def __init__(self, *gives, **changes):
        super().__init__(**changes)
        self.gives = list(gives)

    def __call__(self, line, **kwargs):
        if "force-stop" in line and self.gives:
            self.calls.append(" ".join(line[3:]))
            return self.gives.pop(0)
        return super().__call__(line, **kwargs)


class LostForceStopTest(Case):
    """The one change of the smoke script that is sent again."""

    def setUp(self):
        super().setUp()
        for name, value in (("retries", 0), ("unanswered", [])):
            patch = mock.patch.object(smoke, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def launch(self, *gives, verify=None):
        device = SilentStop(*gives)
        with mock.patch.object(smoke, "use_emulator", side_effect=verify) as asked:
            found, _ = self.run_with(device, lambda: measure.launch(self.phone))
        return found, asked.call_count, [
            sum(word in c for c in device.calls) for word in ("force-stop", "am start")
        ]

    def test_a_silent_loss_is_sent_again_after_verifying(self):
        self.assertEqual(self.launch(reply()), (400, 1, [2, 1]))

    def test_anything_else_fails_at_once(self):
        for given in (reply(1), reply(stdout=b"x"), reply(stderr=b"closed")):
            found, verified, sent = self.launch(given)
            self.assertIsInstance(found, smoke.SmokeFailure)
            self.assertEqual((verified, sent), (0, [1, 0]))

    def test_three_losses_or_another_device_fail_before_the_start(self):
        found, verified, sent = self.launch(reply(), reply(), reply())
        self.assertIn("asked 3 times", str(found))
        self.assertEqual((verified, sent), (2, [3, 0]))
        found, _, sent = self.launch(reply(), verify=smoke.NotVerified("other"))
        self.assertIsInstance(found, smoke.SmokeFailure)
        self.assertEqual(sent, [1, 0])


class MarkerDevice(Device):
    """answers: one for each marker command in turn, (the line reaches the log,
    what adb gives back or raises). Further ones are answered well. What is
    logged by `after_lost` follows the line of a lost attempt."""

    def __init__(self, *answers, after_lost="", **changes):
        super().__init__(**changes)
        self.answers, self.after_lost = list(answers), after_lost
        self.tokens = []

    def __call__(self, line, **kwargs):
        args = " ".join(line[3:])
        if not (args.startswith("shell log -t") and self.answers):
            if args.startswith("shell log -t"):
                self.tokens.append(args.split()[4])
            return super().__call__(line, **kwargs)
        self.calls.append(args)
        self.tokens.append(args.split()[4])
        written, gives = self.answers.pop(0)
        if written:
            self.write(f"12-29 21:45:30.000  900  900 I gameone-start: {self.tokens[-1]}\n")
            self.write(self.after_lost)
        if isinstance(gives, Exception):
            raise gives
        return gives


def reply(code=255, stdout=b"", stderr=b""):
    return subprocess.CompletedProcess([], code, stdout, stderr)


class MarkerTest(Case):
    """The log line before a start, when adb loses its answer."""

    def setUp(self):
        super().setUp()
        self.phone.force_stop = lambda: None
        for name, value in (("retries", 0), ("unanswered", [])):
            patch = mock.patch.object(smoke, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def start(self, device, verify=None):
        with mock.patch.object(smoke, "use_emulator", side_effect=verify) as asked:
            found, printed = self.run_with(device, lambda: measure.launch(self.phone))
        return found, printed, asked

    def starts(self, device):
        return sum("am start" in c for c in device.calls)

    def test_a_loss_is_written_again_with_a_new_token(self):
        for written, stdout in ((False, b""), (True, b""), (True, b"2026-12-")):
            device = MarkerDevice((written, reply(stdout=stdout)))
            found, printed, verify = self.start(device)
            self.assertEqual((found, self.starts(device)), (400, 1), printed)
            first, second = device.tokens
            self.assertNotEqual(first, second)
            self.assertEqual(self.phone.attempt.token, second)
            self.assertEqual(self.phone.attempt.began, BEGAN)
            verify.assert_called_once_with("emulator-5554")
            self.assertIn("ADB-RETRY adb shell log -t gameone-start", printed)

    def test_what_followed_an_old_marker_is_not_this_starts(self):
        crash = am(f"Start proc 555:{PACKAGE}/u0a65 for activity x") + flutter(
            "STARTUP library failed 3 ms", 555
        )
        device = MarkerDevice((True, reply()), after_lost=crash)
        found, printed, _ = self.start(device)
        self.assertEqual(found, 400, printed)
        self.assertEqual(self.phone.launches, [{11350}])
        since = smoke.since_marker(self.phone.read_log(), self.phone.attempt.token)
        self.assertEqual(smoke.started_pids(since, PACKAGE), [11350])

    def test_the_line_of_an_earlier_start_is_not_taken(self):
        self.assertEqual(self.start(MarkerDevice())[0], 400)
        earlier = self.phone.attempt.token
        device = MarkerDevice((False, reply()))
        self.assertEqual(self.start(device)[0], 400)
        self.assertNotIn(earlier, device.tokens)
        self.assertEqual(self.phone.attempt.token, device.tokens[-1])

    def test_three_losses_fail_and_nothing_is_started(self):
        device = MarkerDevice(
            (True, reply(stdout=b"first")), (False, reply()), (True, reply())
        )
        found, _, verify = self.start(device)
        self.assertIsInstance(found, smoke.SmokeFailure)
        self.assertIn(f"{device.tokens[0]} && date +%F_%T failed, exit 255: first", str(found))
        self.assertIn("asked 3 times", str(found))
        self.assertEqual((len(set(device.tokens)), self.starts(device)), (3, 0))
        self.assertEqual(verify.call_count, 2)
        self.assertEqual(smoke.unanswered, [str(found)])

    def test_another_device_behind_the_serial_is_sent_nothing_more(self):
        device = MarkerDevice((True, reply()))
        asked = []

        def behind(line, **kwargs):
            if not device.tokens or "log -t" in line[-1]:
                return device(line, **kwargs)
            asked.append(" ".join(line[1:]))
            if line[1:] == ["devices"]:
                return done("List of devices attached\nemulator-5554\tdevice\n")
            return done("")  # Not an emulator.

        found, _ = self.run_with(behind, lambda: measure.launch(self.phone))
        self.assertIn(f"{device.tokens[0]} && date +%F_%T failed, exit 255", str(found))
        self.assertIn("could not be verified again", str(found))
        self.assertEqual(len(device.tokens), 1)
        self.assertEqual(
            asked,
            [
                "-s emulator-5554 wait-for-device",
                "devices",
                "-s emulator-5554 shell getprop ro.kernel.qemu",
                "-s emulator-5554 shell getprop ro.boot.qemu",
            ],
        )

    def test_any_other_failure_is_not_written_again(self):
        for gives in (
            reply(stderr=b"error: closed"),
            reply(stdout=b"2026-12-29_21:45:30\n", stderr=b"x"),
            reply(code=1),
            subprocess.TimeoutExpired("adb", 60),
            reply(code=0),
            reply(code=0, stdout=b"2026-12-29_21:45\n"),
            reply(code=0, stdout=b"log: not found\n"),
        ):
            device = MarkerDevice((True, gives))
            found, printed, verify = self.start(device)
            self.assertIsInstance(found, smoke.SmokeFailure, gives)
            self.assertEqual((len(device.calls), printed), (1, ""), gives)
            verify.assert_not_called()


class GoodStartTest(Case):
    """A start needs the new process's own first frame and library."""

    def start(self, **changes):
        self.phone.force_stop = lambda: None
        device = Device(**changes)
        found, printed = self.run_with(device, lambda: measure.launch(self.phone))
        return found, printed, device

    def signals(self, device):
        return [c for c in device.calls if "debuggerd" in c or "kill" in c]

    def test_success_prints_the_marks_next_to_total_time(self):
        found, printed, device = self.start()
        self.assertEqual(found, 400)
        self.assertIn(
            "TotalTime 400 ms, STARTUP first-frame 7 ms, "
            "STARTUP library loaded 8 ms",
            printed,
        )
        self.assertEqual(self.phone.launches, [{11350}])
        self.assertEqual(self.phone.start_failures, 0)

    def test_markers_of_another_pid_do_not_count(self):
        found, _, device = self.start(marks_pid=11111)
        self.assertIn("pid 11350 did not log STARTUP first-frame", str(found))
        self.assertEqual(self.phone.start_failures, 1)
        self.assertEqual(sum("am start" in c for c in device.calls), 1)

    def test_a_missing_first_frame_fails_after_the_bound_with_evidence(self):
        found, printed, device = self.start(marks=("library loaded",))
        self.assertIn("did not log STARTUP first-frame,", str(found))
        self.assertGreaterEqual(self.clock, smoke.MARKER_SECONDS)
        self.assertLess(self.clock, smoke.MARKER_SECONDS + 10)
        self.assertIn("shell debuggerd -b 11350", device.calls)
        self.assertEqual(sum("am start" in c for c in device.calls), 1)

    def test_a_failed_library_fails_at_once(self):
        found, _, _ = self.start(marks=("first-frame", "library failed"))
        self.assertIn("library failed", str(found))
        # Only the collection's own pauses passed.
        self.assertLess(self.clock, 10)

    def test_no_new_process_leaves_the_old_start_proc_alone(self):
        self.phone.log.write_text(LOG.replace("11350", "555"))
        found, printed, device = self.start(started=())
        self.assertIn("no 'Start proc'", str(found))
        self.assertIn("[11350]", printed)  # From pidof only.
        self.assertFalse([c for c in device.calls if "/555" in c or " 555" in c])

    def test_two_processes_in_one_start_fail(self):
        found, _, _ = self.start(started=(11350, 11360))
        self.assertIn("more than one process", str(found))

    def test_a_dead_pid_is_not_signalled(self):
        _, printed, device = self.start(start=TIMEOUT, cmdline=None)
        self.assertEqual(self.signals(device), [])
        self.assertIn("not signalled: its cmdline cannot be read", printed)

    def test_a_foreign_or_longer_cmdline_is_not_signalled(self):
        for name in (b"com.other\0", f"{PACKAGE}.mock\0".encode(), b"\0\0"):
            _, printed, device = self.start(start=TIMEOUT, cmdline=name)
            self.assertEqual(self.signals(device), [], name)
            self.assertIn("not signalled: it is another process", printed)

    def test_a_pid_reused_during_debuggerd_is_not_killed(self):
        device = Device(start=TIMEOUT)

        def reusing(line, **kwargs):
            answer = device(line, **kwargs)
            if "debuggerd" in line:
                device.cmdline = b"com.other\0"
            return answer

        self.phone.force_stop = lambda: None
        self.run_with(reusing, lambda: measure.launch(self.phone))
        self.assertEqual(self.signals(device), ["shell debuggerd -b 11350"])

    def test_only_an_anr_of_this_start_and_pid_is_reported(self):
        old = am(f"ANR in {PACKAGE} (x)") + am("PID: 11350") + am("Reason: old")
        self.phone.log.write_text(LOG + old)
        other = am(f"ANR in {PACKAGE} (x)") + am("PID: 999") + am("Reason: other")
        traces = trace(11350, "2026-12-29 20:00:00", stack="stale") + trace(
            999, BEGAN, stack="foreign"
        )
        _, printed, _ = self.start(start=TIMEOUT, logged=other, traces=traces)
        self.assertNotIn("START-DIAG ANR of", printed)
        self.assertIn("no trace of pid 11350 written since this start", printed)
        for absent in ("Reason: old", "stale", "foreign"):
            section = printed.split("--- START-DIAG logcat")[0]
            self.assertNotIn(absent, section)
        self.assertNotIn("Reason: old", printed)

        new = am(f"ANR in {PACKAGE} (x)") + am("PID: 11350") + am("Reason: new")
        traces += trace(11350, "2026-12-29 21:45:41", stack="fresh")
        _, printed, _ = self.start(start=TIMEOUT, logged=new, traces=traces)
        self.assertIn("START-DIAG ANR of 11350 during this start", printed)
        self.assertIn("Reason: new", printed)
        self.assertIn("at fresh", printed)
        self.assertNotIn("at stale", printed)


class StressTest(Case):
    def stress(self, device):
        result, problems = {}, []
        _, printed = self.run_with(
            device, lambda: measure.stress(self.phone, result, problems)
        )
        return result["stress"], problems, printed

    def test_counts_and_slowest(self):
        found, problems, printed = self.stress(Device())
        self.assertEqual(
            (found["starts"], found["slowest_ms"], found["failed"]),
            (measure.STRESS_STARTS, 400, []),
        )
        self.assertEqual(problems, [])
        self.assertIn("20 of 20 extra cold starts, 0 failed", printed)

    def test_timeouts_are_reported_fail_and_stop_it(self):
        found, problems, printed = self.stress(Device(start=TIMEOUT))
        self.assertEqual(found["starts"], measure.STRESS_FAILURES)
        self.assertEqual(found["failed"], problems)
        self.assertEqual(len(problems), measure.STRESS_FAILURES)
        self.assertIn("slowest ok TotalTime none", printed)

    def test_the_time_limit(self):
        device = Device()

        def slow(line, **kwargs):
            if line[3:6] == ["shell", "am", "start"]:
                self.clock += 30
            return device(line, **kwargs)

        found, _, _ = self.stress(slow)
        self.assertEqual(found["starts"], 2)


if __name__ == "__main__":
    unittest.main()
