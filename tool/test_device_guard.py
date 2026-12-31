"""The device scripts must change nothing unless a verified emulator was chosen.

A fake `adb` on PATH records every call and answers as the configured devices
would, so every script runs through its real main().
"""

import contextlib
import io
import json
import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

import emulator_play as play
import emulator_smoke as smoke
import measure_install as measure

SHA = "0123456789abcdef0123456789abcdef01234567"
EMULATOR = "emulator-5554"
OTHER = "emulator-5556"
USB = "R58M123ABCD"
NETWORK = "192.168.1.20:5555"
HANG = "<hang>"

FAKE_ADB = r'''
import json, os, pathlib, sys, time

here = pathlib.Path(__file__).parent
config = json.loads((here / "config.json").read_text())
args = sys.argv[1:]
with (here / "calls.jsonl").open("a") as calls:
    calls.write(json.dumps(args) + "\n")
serial = None
if args[:1] == ["-s"]:
    serial, args = args[1], args[2:]
device = config["devices"].get(serial, {})


def log(pid, tag, message):
    with (here / "logbuf").open("a") as buffer:
        buffer.write(f"12-29 10:00:01.000 {pid:5} {pid:5} I {tag}: {message}\n")


if args == ["root"] and "after_root" in config:
    # The connection drops and another device answers under the same serial.
    config["devices"][serial] = config.pop("after_root")
    (here / "config.json").write_text(json.dumps(config))
    print("adb: unable to connect for root: closed", file=sys.stderr)
    sys.exit(1)
elif args == ["devices"]:
    print("List of devices attached")
    for name, found in config["devices"].items():
        print(name + "\t" + found["state"])
elif args == ["wait-for-device"]:
    if device.get("state") != "device" and config["wait_hangs"]:
        time.sleep(30)
elif args[:2] == ["shell", "getprop"] and args[2].endswith(".qemu"):
    answer = device.get(args[2], "")
    if answer == "<hang>":
        time.sleep(30)
    print(answer)
    sys.exit(device.get("exit", 0))
elif args[:2] == ["shell", "getprop"]:
    print("1" if args[2] == "sys.boot_completed" else "27")
elif args == ["shell", "id", "-u"]:
    print("0")
elif args == ["shell", "cat", "/proc/mounts"]:
    print("/dev/block/vdc /data ext4 rw 0 0")
elif args == ["shell", "df", "-k", "/data"]:
    print("Filesystem 1K-blocks Used Available Use% Mounted on")
    print("/dev/block/vdc 900 100 800 2% /data")
elif args[:1] == ["shell"] and args[1].startswith("i=0;"):
    print("/dev/block/vdc 900 200 700 3% /data", flush=True)
    time.sleep(0.3)
elif args[:1] == ["push"]:
    (here / "pushed").write_text(args[1])
elif args[:3] == ["shell", "pm", "install"]:
    print("Success")
elif args[:3] == ["shell", "pm", "path"]:
    print("package:/data/app/ir.baazistudio.lastvisit-1/base.apk")
elif args[:4] == ["shell", "du", "-s", "-k"]:
    print("4\t" + args[4])
elif args[:2] == ["shell", "find"] and args[-2:] == ["-type", "f"]:
    print(args[2] + "/base.apk")
    if "compressed" in (here / "pushed").read_text():
        print(args[2] + "/lib/x86_64/libapp.so")
elif args[:1] == ["shell"] and args[1].startswith("if [ -e "):
    print("no")
elif args[:1] == ["shell"] and args[1].startswith("ls /data/app "):
    print("END")
elif args[:1] == ["shell"] and "FD-OK" in args[1]:
    print("4\t/data/app/ir.baazistudio.lastvisit-1\nFD-OK\nMAPS-OK\nEND")
elif args[:1] == ["install"]:
    print("Success")
elif args[:3] == ["shell", "am", "force-stop"]:
    (here / "stopped").write_text("")
elif args[:1] == ["shell"] and args[1].startswith("log -t "):
    log(900, args[1].split()[2], args[1].split()[3])
    print("2026-12-29_10:00:00")
elif args[:3] == ["shell", "am", "start"]:
    (here / "stopped").unlink(missing_ok=True)
    package = args[args.index("-n") + 1].split("/")[0]
    log(800, "ActivityManager", f"Start proc 100:{package}/u0a1 for activity x")
    log(100, "flutter ", "STARTUP first-frame 7 ms")
    log(100, "flutter ", "STARTUP library loaded 8 ms")
    print("Status: ok\nTotalTime: 400")
elif args[:1] == ["shell"] and args[1].startswith("pidof "):
    print("pidof-exit=1" if (here / "stopped").exists() else "100\npidof-exit=0")
elif args[:2] == ["exec-out", "cat"]:
    print(config["ui"])
elif args == ["logcat", "-v", "threadtime"]:
    print(config["log"], flush=True)
    # Follows the log until the script ends the stream, at most 30 s.
    seen, end = 0, time.monotonic() + 30
    while time.monotonic() < end and here.exists():
        buffer = here / "logbuf"
        text = buffer.read_text() if buffer.exists() else ""
        print(text[seen:], end="", flush=True)
        seen = len(text)
        time.sleep(0.02)
'''


def emulator(**changes):
    return {"state": "device", "ro.kernel.qemu": "1", **changes}


def phone(**changes):
    return {"state": "device", **changes}


def ui():
    labels = (
        smoke.DEVELOPER_TOOLS,
        smoke.OPEN_CHAT,
        smoke.START_BENCHMARK,
        smoke.COPY_REPORT,
        measure.HOME_LABEL,
    )
    nodes = "".join(f"<node text='{x}' bounds='[0,0][10,10]'/>" for x in labels)
    return f"<hierarchy>{nodes}</hierarchy>"


def benchmark_log():
    lines = [
        "Benchmark report (one run)",
        f"Commit: {SHA}",
        "Result of this run: NOT ELIGIBLE",
        "END",
    ]
    return "\n".join(
        f"12-29 10:00:00.000  100  100 I flutter : BENCH| {x}" for x in lines
    )


class Result:
    def __init__(self, code, output, calls):
        self.code, self.output, self.calls = code, output, calls


class FakeAdbCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = pathlib.Path(folder.name)
        adb = self.dir / "adb"
        adb.write_text(f"#!{sys.executable} -IS\n{FAKE_ADB}")
        adb.chmod(0o755)
        for patch in (
            mock.patch.dict(
                os.environ, {"PATH": f"{self.dir}{os.pathsep}{os.environ['PATH']}"}
            ),
            mock.patch.object(smoke, "_serial", None),
            # Only a device that is not there makes it wait this long.
            mock.patch.object(smoke, "DEVICE_WAIT", 0.5),
            # One round of questions; test_verify_wait.py covers asking again.
            mock.patch.object(smoke, "VERIFY_BOUND", 0),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        # CI sets these; a refusal here must not touch the job.
        for name in ("ANDROID_SERIAL", "GITHUB_ENV", "GITHUB_ACTIONS"):
            os.environ.pop(name, None)
        os.environ.pop(smoke.BOUND_VARIABLE, None)
        self.configure({})

    def configure(self, devices, wait_hangs=True):
        config = {
            "devices": devices,
            "wait_hangs": wait_hangs,
            "ui": ui(),
            "log": benchmark_log(),
        }
        (self.dir / "config.json").write_text(json.dumps(config))
        (self.dir / "calls.jsonl").write_text("")

    def calls(self):
        text = (self.dir / "calls.jsonl").read_text()
        return [json.loads(line) for line in text.splitlines()]

    def run_main(self, script, *options):
        out = str(self.dir / "out")
        if script is measure:
            argv = ["x", "--out", out]
            for variant in measure.VARIANTS:
                apks = self.dir / variant
                apks.mkdir(exist_ok=True)
                for flavor in measure.FLAVORS:
                    (apks / f"app-x86_64-{flavor}-release.apk").write_bytes(b"x")
                argv += [f"--{variant}", str(apks)]
        elif script is smoke:
            argv = ["x", "--apk", "app.apk", "--sha", SHA, "--out", out]
        else:
            argv = ["x", "--apk", "app.apk", "--out", out]
        text = io.StringIO()

        def played(player):
            player.launch()
            player.key(4)
            player.look()
            player.done = player.required()

        with (
            mock.patch.object(sys, "argv", argv + list(options)),
            mock.patch.object(play.Player, "play", played),
            mock.patch.object(smoke.time, "sleep"),
            contextlib.redirect_stdout(text),
            contextlib.redirect_stderr(text),
        ):
            code = script.main()
        return Result(code, text.getvalue(), self.calls())


def only_reads(call, serial):
    """One of the questions that verify a device, and nothing else."""
    return call == ["devices"] or call in (
        ["-s", serial, "wait-for-device"],
        ["-s", serial, "shell", "getprop", "ro.kernel.qemu"],
        ["-s", serial, "shell", "getprop", "ro.boot.qemu"],
    )


class RefusedTest(FakeAdbCase):
    def refused(self, serial, devices, reason, wait_hangs=True):
        """Every script stops, having run nothing but the questions."""
        for script in (smoke, play, measure):
            for how in ("option", "environment"):
                # The environment way once per case is enough for the slow ones.
                if how == "environment" and script is play:
                    continue
                with self.subTest(script=script.__name__, how=how):
                    self.configure(devices, wait_hangs)
                    options = []
                    os.environ.pop("ANDROID_SERIAL", None)
                    if serial is not None and how == "option":
                        options = ["--serial", serial]
                    elif serial is not None:
                        os.environ["ANDROID_SERIAL"] = serial
                    result = self.run_main(script, *options)
                    self.assertEqual(result.code, 1, result.output)
                    self.assertIn("nothing was changed on the device", result.output)
                    self.assertIn(reason, result.output)
                    for call in result.calls:
                        self.assertTrue(only_reads(call, serial), call)

    def test_no_serial_even_with_only_an_emulator_attached(self):
        self.refused(None, {EMULATOR: emulator()}, "no device was chosen")
        self.assertEqual(self.calls(), [])

    def test_empty_serial_option_does_not_fall_back(self):
        os.environ["ANDROID_SERIAL"] = EMULATOR
        self.configure({EMULATOR: emulator()})
        for script in (smoke, play, measure):
            result = self.run_main(script, "--serial", "")
            self.assertEqual((result.code, result.calls), (1, []))

    def test_a_real_phone_by_its_usb_serial(self):
        self.refused(USB, {USB: phone()}, "not an emulator's serial")
        self.assertEqual(self.calls(), [])

    def test_a_network_serial_even_if_it_claims_to_be_an_emulator(self):
        self.refused(NETWORK, {NETWORK: emulator()}, "not an emulator's serial")
        self.assertEqual(self.calls(), [])

    def test_the_phone_chosen_although_an_emulator_is_attached(self):
        both = {EMULATOR: emulator(), USB: phone()}
        self.refused(USB, both, "not an emulator's serial")
        self.assertEqual(self.calls(), [])

    def test_the_wrong_one_of_two_devices_under_an_emulator_like_serial(self):
        both = {EMULATOR: emulator(), OTHER: phone()}
        self.refused(OTHER, both, "does not say it is an emulator")

    def test_a_phone_under_an_emulator_like_serial(self):
        for changes in ({}, {"ro.kernel.qemu": "0"}, {"ro.boot.qemu": "0"}):
            self.refused(
                EMULATOR, {EMULATOR: phone(**changes)}, "does not say it is an emulator"
            )

    def test_unclear_answers(self):
        for changes in (
            {"ro.kernel.qemu": "1", "ro.boot.qemu": "0"},
            {"ro.kernel.qemu": "0", "ro.boot.qemu": "1"},
            {"ro.kernel.qemu": "error: closed"},
            {"ro.kernel.qemu": "1\nerror: closed"},
            {"ro.boot.qemu": "11"},
        ):
            with self.subTest(changes=changes):
                self.refused(
                    EMULATOR,
                    {EMULATOR: phone(**changes)},
                    "does not say it is an emulator",
                )

    def test_a_failed_question_even_if_it_printed_1(self):
        self.refused(EMULATOR, {EMULATOR: emulator(exit=1)}, "failed, exit 1")

    def test_a_question_with_no_answer(self):
        for name in smoke.QEMU_PROPERTIES:
            devices = {EMULATOR: emulator(**{name: HANG})}
            with mock.patch.object(smoke, "VERIFY_TIMEOUT", 0.5):
                self.refused(EMULATOR, devices, "gave no answer")

    def test_unknown_serial(self):
        self.refused(OTHER, {EMULATOR: emulator()}, "not attached")

    def test_offline_and_unauthorized(self):
        # Whether or not wait-for-device returns for such a device.
        for state in ("offline", "unauthorized"):
            for wait_hangs in (True, False):
                with self.subTest(state=state, wait_hangs=wait_hangs):
                    devices = {EMULATOR: emulator(state=state)}
                    self.refused(EMULATOR, devices, f"says: {state}", wait_hangs)


class NoTargetTest(FakeAdbCase):
    def test_nothing_runs_before_a_device_is_verified(self):
        self.configure({USB: phone()})
        os.environ["ANDROID_SERIAL"] = EMULATOR  # Chosen is not verified.
        out = smoke.Phone(self.dir)
        for action in (
            lambda: smoke.adb("uninstall", smoke.PACKAGE, check=False),
            lambda: smoke.adb("root"),
            lambda: smoke.shell("settings", "put", "global", "x", "0"),
            lambda: smoke.command("logcat", "-c"),
            lambda: play.prepare("app.apk"),
            lambda: smoke.drive(out, "app.apk"),
            out.force_stop,
            lambda: measure.launch(out),
            lambda: out.tap((1, 1)),
            out.wait_for_boot,
            lambda: measure.ask(str, "id", "-u"),
            lambda: measure.install("a.apk", self.dir, "/dev/a", "p", []),
        ):
            with self.assertRaises(smoke.NotVerified):
                action()
        with contextlib.redirect_stderr(io.StringIO()):
            smoke.collect_start_failure(out)
        self.assertEqual(self.calls(), [])

    def test_a_refusal_forgets_the_earlier_emulator(self):
        self.configure({EMULATOR: emulator()})
        with contextlib.redirect_stdout(io.StringIO()):
            smoke.use_emulator(EMULATOR)
        with self.assertRaises(smoke.NotVerified):
            smoke.use_emulator(USB)
        with self.assertRaises(smoke.NotVerified):
            smoke.adb("uninstall", smoke.PACKAGE)

    def test_no_option_can_pick_another_device(self):
        self.configure({EMULATOR: emulator(), USB: phone()})
        with contextlib.redirect_stdout(io.StringIO()):
            smoke.use_emulator(EMULATOR)
        asked = len(self.calls())
        for args in (("-s", USB, "uninstall", "x"), ("-d", "uninstall", "x")):
            with self.assertRaises(smoke.NotVerified):
                smoke.adb(*args)
        self.assertEqual(len(self.calls()), asked)


class ChangedDeviceTest(FakeAdbCase):
    def test_a_phone_after_a_dropped_adb_root_gets_only_questions(self):
        self.configure({EMULATOR: emulator()})
        config = json.loads((self.dir / "config.json").read_text())
        config["after_root"] = phone()
        (self.dir / "config.json").write_text(json.dumps(config))
        result = self.run_main(measure, "--serial", EMULATOR)
        self.assertEqual(result.code, 1, result.output)
        self.assertIn("could not be verified again", result.output)
        after = result.calls[result.calls.index(["-s", EMULATOR, "root"]) + 1 :]
        # What follows adb root in one try, then the verification and no more.
        self.assertEqual(
            after[:2],
            [
                ["-s", EMULATOR, "wait-for-device"],
                ["-s", EMULATOR, "shell", "id", "-u"],
            ],
        )
        self.assertTrue(after[2:])
        for call in after[2:]:
            self.assertTrue(only_reads(call, EMULATOR), call)


class VerifiedTest(FakeAdbCase):
    def test_every_call_names_the_chosen_emulator(self):
        self.configure({USB: phone(), EMULATOR: emulator(), OTHER: emulator()})
        for script, how in ((smoke, "option"), (play, "environment")):
            with self.subTest(script=script.__name__, how=how):
                (self.dir / "calls.jsonl").write_text("")
                if how == "option":
                    result = self.run_main(script, "--serial", OTHER)
                else:
                    os.environ["ANDROID_SERIAL"] = OTHER
                    result = self.run_main(script)
                self.assertEqual(result.code, 0, result.output)
                for call in result.calls:
                    if call != ["devices"]:
                        self.assertEqual(call[:2], ["-s", OTHER], call)
                ran = [call[2:] for call in result.calls]
                self.assertIn(["install", "-r", "app.apk"], ran)
                self.assertIn(["logcat", "-c"], ran)
                self.assertIn(["logcat", "-v", "threadtime"], ran)
                if script is play:
                    self.assertIn(["uninstall", smoke.PACKAGE], ran)

    def test_measuring_names_the_chosen_emulator_in_every_call(self):
        self.configure({USB: phone(), EMULATOR: emulator(), OTHER: emulator()})
        result = self.run_main(measure, "--serial", OTHER)
        self.assertEqual(result.code, 0, result.output)
        for call in result.calls:
            if call != ["devices"]:
                self.assertEqual(call[:2], ["-s", OTHER], call)
        ran = [call[2:] for call in result.calls]
        for expected in (
            ["root"],
            ["shell", "pm", "uninstall", smoke.PACKAGE],
            ["shell", "pm", "install", measure.REMOTE_APK],
            ["shell", "pm", "install", "-r", measure.REMOTE_APK],
            ["shell", measure.SAMPLER],
            ["shell", measure.LOOK],
            ["logcat", "-v", "threadtime"],
        ):
            self.assertIn(expected, ran)
        self.assertIn("push", [call[0] for call in ran if call])

    def test_either_property_is_enough(self):
        for properties in (
            {"ro.kernel.qemu": "1"},
            {"ro.boot.qemu": "1"},
            {"ro.kernel.qemu": "1", "ro.boot.qemu": "1"},
        ):
            with self.subTest(properties=properties):
                self.configure({EMULATOR: phone(**properties)})
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(smoke.use_emulator(EMULATOR), EMULATOR)
                self.assertEqual(os.environ["ANDROID_SERIAL"], EMULATOR)


if __name__ == "__main__":
    unittest.main()
