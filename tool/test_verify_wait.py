"""use_emulator() asks a silent emulator again, with a fake adb and clock."""

import contextlib
import io
import os
import pathlib
import subprocess
import tempfile
import unittest
from unittest import mock

import emulator_smoke as smoke

SERIAL = "emulator-5554"
HANG = "hang"
OFFLINE = "offline"
CLOSED = "closed"


def done(stdout="", code=0, stderr=""):
    return subprocess.CompletedProcess([], code, stdout.encode(), stderr.encode())


class Device:
    """Fails the getprop questions with each of `trouble` in turn, then answers
    `qemu`. `listed` are the states `adb devices` shows first, then "device"."""

    def __init__(self, clock, trouble=(), qemu="1", listed=(), forever=None):
        self.clock, self.qemu, self.forever = clock, qemu, forever
        self.trouble, self.listed, self.calls = list(trouble), list(listed), []

    def __call__(self, line, timeout, **kwargs):
        self.calls.append(line[1:])
        if line[-1] == "wait-for-device":
            return done()
        if line[1:] == ["devices"]:
            state = self.listed.pop(0) if self.listed else "device"
            return done(f"List of devices attached\n{SERIAL}\t{state}\n")
        trouble = self.trouble.pop(0) if self.trouble else self.forever
        if trouble == HANG:
            self.clock[0] += timeout
            raise subprocess.TimeoutExpired(line, timeout)
        if trouble == OFFLINE:
            return done(code=1, stderr="error: device offline")
        if trouble == CLOSED:
            return done(code=1, stderr="error: closed")
        return done(self.qemu + "\n")


class VerifyWaitTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = pathlib.Path(folder.name)
        self.env_file = self.dir / "github_env"
        self.clock = [0.0]

        def sleep(seconds):
            self.clock[0] += seconds

        for patch in (
            mock.patch.dict(os.environ, {"GITHUB_ENV": str(self.env_file)}),
            mock.patch.object(smoke, "_serial", None),
            mock.patch.object(smoke.time, "sleep", sleep),
            mock.patch.object(smoke.time, "monotonic", lambda: self.clock[0]),
            mock.patch.object(smoke, "EMULATOR_LOG", self.dir / "emulator.log"),
            mock.patch.object(smoke, "PROC", self.dir / "proc"),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        for name in ("ANDROID_SERIAL", "GITHUB_ACTIONS", smoke.BOUND_VARIABLE):
            os.environ.pop(name, None)

    def verify(self, device):
        """(serial or the refusal, what was printed)."""
        printed = io.StringIO()
        with (
            mock.patch.object(smoke.subprocess, "run", side_effect=device),
            contextlib.redirect_stdout(printed),
            contextlib.redirect_stderr(printed),
        ):
            try:
                return smoke.use_emulator(SERIAL), printed.getvalue()
            except smoke.NotVerified as refusal:
                return refusal, printed.getvalue()

    def assert_only_questions(self, device):
        for call in device.calls:
            self.assertIn(
                call,
                [["devices"], ["-s", SERIAL, "wait-for-device"]]
                + [["-s", SERIAL, "shell", "getprop", p] for p in
                   smoke.QEMU_PROPERTIES],
            )  # fmt: skip

    def test_answers_after_some_timeouts(self):
        device = Device(self.clock, trouble=[HANG, HANG, CLOSED])
        found, printed = self.verify(device)
        self.assertEqual(found, SERIAL)
        self.assertEqual(printed.count("No answer yet"), 3)
        self.assert_only_questions(device)
        self.assertFalse(self.env_file.exists())

    def test_offline_then_device(self):
        device = Device(self.clock, trouble=[OFFLINE], listed=[OFFLINE, OFFLINE])
        found, printed = self.verify(device)
        self.assertEqual(found, SERIAL)
        self.assertEqual(printed.count("No answer yet"), 3)
        self.assert_only_questions(device)

    def test_never_answers(self):
        device = Device(self.clock, forever=HANG)
        found, _ = self.verify(device)
        self.assertIsInstance(found, smoke.NotVerified)
        self.assertIn("nothing was changed", str(found))
        self.assertIn("gave no answer in 10 s", str(found))
        self.assertGreaterEqual(self.clock[0], smoke.VERIFY_BOUND)
        self.assertLess(self.clock[0], smoke.VERIFY_BOUND + 30)
        self.assert_only_questions(device)
        with self.assertRaises(smoke.NotVerified):
            smoke.adb("uninstall", "x")
        self.assertEqual(
            self.env_file.read_text(),
            f"{smoke.BOUND_VARIABLE}={smoke.LATER_BOUND}\n",
        )

    def test_a_later_step_waits_only_the_short_bound(self):
        os.environ[smoke.BOUND_VARIABLE] = str(smoke.LATER_BOUND)
        found, _ = self.verify(Device(self.clock, forever=HANG))
        self.assertIsInstance(found, smoke.NotVerified)
        self.assertLess(self.clock[0], smoke.LATER_BOUND + 30)

    def test_a_definite_no_refuses_at_once(self):
        for device in (
            Device(self.clock, qemu="0"),
            Device(self.clock, qemu=""),
            Device(self.clock, listed=["unauthorized"]),
        ):
            device.calls = []
            found, printed = self.verify(device)
            self.assertIsInstance(found, smoke.NotVerified)
            self.assertNotIn("No answer yet", printed)
            self.assertEqual(self.clock[0], 0)
            self.assert_only_questions(device)

    def test_in_ci_a_refusal_describes_the_emulator(self):
        os.environ["GITHUB_ACTIONS"] = "true"
        smoke.EMULATOR_LOG.write_text("".join(f"log {i}\n" for i in range(100)))
        _, printed = self.verify(Device(self.clock, forever=HANG))
        self.assertIn("none: no qemu-system process", printed)
        self.assertIn("log 99", printed)
        self.assertIn("log 60\n", printed)
        self.assertNotIn("log 59\n", printed)

        process = smoke.PROC / "77"
        process.mkdir(parents=True)
        (process / "cmdline").write_bytes(b"/sdk/qemu-system-x86_64\0-avd\0")
        (process / "status").write_text("Name: q\nState:\tS (sleeping)\n")
        smoke.EMULATOR_LOG.unlink()
        _, printed = self.verify(Device(self.clock, qemu="0"))
        self.assertIn("pid 77, state S (sleeping)", printed)
        self.assertIn("cannot be read", printed)


if __name__ == "__main__":
    unittest.main()
