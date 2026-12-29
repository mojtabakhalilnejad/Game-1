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


def done(stdout="", code=0):
    return subprocess.CompletedProcess([], code, stdout.encode(), b"")


class Device:
    """Answers adb commands; `alive` is how many pidof questions still find the
    app after a force stop, None for ever."""

    def __init__(self, alive=0, start=OK, root=True, broken=False):
        self.alive, self.start, self.root, self.broken = alive, start, root, broken
        self.left, self.calls, self.running = 0, [], False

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
            return done(self.start)
        if self.broken:
            raise subprocess.TimeoutExpired("adb", 20)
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
        device = Device(start=TIMEOUT)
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
        self.assertIn("a line that does not name the package", printed)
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
        self.assertIn("STARTUP main 0 ms", startup)
        self.assertNotIn("first-frame", startup)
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
            return TIMEOUT if args[:2] == ("am", "start") else ""

        with mock.patch.object(self.phone, "force_stop"):
            for action in (drive, player.launch):
                with mock.patch.object(smoke, "collect_start_failure") as collect:
                    device = Device(start=TIMEOUT)
                    found, _ = self.run_with(device, action)
                self.assertIsInstance(found, smoke.SmokeFailure)
                collect.assert_called_once_with(self.phone)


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
