#!/usr/bin/env python3
"""Smoke test of the mock APK on a running (or booting) emulator.

Usage: emulator_smoke.py --apk APK --sha COMMIT --out DIR [--serial emulator-PORT]

It changes the device (settings, install, input), so it only runs on an emulator
named by --serial or ANDROID_SERIAL and verified by use_emulator().

Installs the app, cold starts it five times, opens the developer tools, runs
the benchmark and keeps the log, screenshots and report in DIR. It fails on a broken app, never on slow
numbers: an emulator cannot measure performance. On a failure it prints what
it knows about the app's process to the job log.
"""

import argparse
import os
import pathlib
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

PACKAGE = "ir.gameone.game_app.mock"
ACTIVITY_CLASS = "ir.gameone.game_app.MainActivity"
ACTIVITY = f"{PACKAGE}/{ACTIVITY_CLASS}"

# Labels from app/lib/ui/strings.dart (checked by test_emulator_smoke.py).
DEVELOPER_TOOLS = "ابزار توسعه"
OPEN_CHAT = "باز کردن گفت\u200cوگو"
START_BENCHMARK = "شروع آزمون سرعت"
COPY_REPORT = "کپی گزارش"

# The status line proves that the command ran on the device: without it, silence
# from adb would look the same as a missing process.
PIDOF = "pidof {}; echo pidof-exit=$?"
ADB_ATTEMPTS = 3

# Log lines about processes dying, printed after a failure.
DEATH_LINE = re.compile(
    r"ActivityManager.*(has died|Killing )|lowmemorykiller|lmkd|"
    r"\sDEBUG\s*:|tombstone",
    re.IGNORECASE,
)
DIAGNOSTIC_LINES = 80

PREFIX = "BENCH| "
ALLOWED_RESULTS = ("NOT ELIGIBLE", "INVALID")

# `logcat -v threadtime`: date, time, pid, tid, level, tag: message.
LOG_LINE = re.compile(r"^\S+\s+\S+\s+(\d+)\s+\d+\s+([VDIWEF])\s+(.*?)\s*: (.*)$")
FLUTTER_ERRORS = (
    "[ERROR:flutter/",
    "Unhandled Exception",
    "EXCEPTION CAUGHT BY",
    "Another exception was thrown",
)


class SmokeFailure(Exception):
    pass


class NotVerified(SmokeFailure):
    """There is no verified emulator to run adb on."""

    def __init__(self, reason):
        super().__init__(f"STOPPED, nothing was changed on the device: {reason}")


# How long use_emulator() waits for the chosen emulator to show up, and for each
# of its questions.
DEVICE_WAIT = 600
VERIFY_TIMEOUT = 20
# A real emulator says "1" in at least one of these. ro.kernel.qemu is the old
# name, ro.boot.qemu the new one; the one an image does not know is empty.
QEMU_PROPERTIES = ("ro.kernel.qemu", "ro.boot.qemu")

# The verified emulator's serial. Only use_emulator() sets it.
_serial = None


def _ask(*args, timeout):
    """For use_emulator() only, with read-only commands: stdout, or raises."""
    name = f"adb {' '.join(args)}"
    try:
        done = subprocess.run(["adb", *args], capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise NotVerified(f"'{name}' gave no answer in {timeout} s")
    except OSError as error:
        raise NotVerified(f"adb cannot be run: {error}")
    if done.returncode != 0:
        errors = done.stderr.decode(errors="replace").strip()
        raise NotVerified(f"'{name}' failed, exit {done.returncode}: {errors[:300]}")
    return done.stdout.decode(errors="replace")


def use_emulator(serial=None):
    """Makes adb() and command() work, on this emulator only. Call it before
    anything else touches a device.

    serial, or else ANDROID_SERIAL, must look like emulator-PORT, be listed by
    `adb devices` as "device", and the device must say it is an emulator. Any
    other or unclear answer raises NotVerified. Returns the serial and also puts
    it in ANDROID_SERIAL, for child processes.
    """
    global _serial
    _serial = None
    if serial is None:
        serial = os.environ.get("ANDROID_SERIAL")
    if not serial:
        raise NotVerified(
            "no device was chosen: give --serial emulator-PORT or set ANDROID_SERIAL"
        )
    if not re.fullmatch(r"emulator-[0-9]+", serial):
        raise NotVerified(f"'{serial}' is not an emulator's serial (emulator-PORT)")
    try:
        _ask("-s", serial, "wait-for-device", timeout=DEVICE_WAIT)
    except NotVerified:
        pass  # The list below says what is wrong.
    listing = _ask("devices", timeout=VERIFY_TIMEOUT).splitlines()
    if "List of devices attached" not in listing:
        raise NotVerified(f"'adb devices' answered {listing[:5]!r}")
    rows = listing[listing.index("List of devices attached") + 1 :]
    states = [r.split()[1:] for r in rows if r.split()[:1] == [serial]]
    if states != [["device"]]:
        found = ", ".join(" ".join(s) for s in states) or "not attached"
        raise NotVerified(f"{serial} is not ready, 'adb devices' says: {found}")
    answers = {
        name: _ask(
            "-s", serial, "shell", "getprop", name, timeout=VERIFY_TIMEOUT
        ).strip()
        for name in QEMU_PROPERTIES
    }
    said = ", ".join(f"{name}={value[:100]!r}" for name, value in answers.items())
    if "1" not in answers.values() or not set(answers.values()) <= {"1", ""}:
        raise NotVerified(f"{serial} does not say it is an emulator: {said}")
    print(f"Verified emulator {serial}: {said}", flush=True)
    os.environ["ANDROID_SERIAL"] = serial
    _serial = serial
    return serial


def command(*args):
    """The adb command line for the verified emulator, for Popen."""
    if _serial is None:
        raise NotVerified(f"no verified emulator for 'adb {' '.join(args)}'")
    # An option such as -s or -d here would pick another device.
    if not args or args[0].startswith("-"):
        raise NotVerified(f"'adb {' '.join(args)}' does not start with a command")
    return ["adb", "-s", _serial, *args]


def find_center(xml, label):
    """Center of the first node of a uiautomator dump whose text holds label."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return None
    for node in root.iter("node"):
        if label in node.get("text", "") or label in node.get("content-desc", ""):
            numbers = [int(n) for n in re.findall(r"\d+", node.get("bounds", ""))]
            if len(numbers) == 4:
                left, top, right, bottom = numbers
                return (left + right) // 2, (top + bottom) // 2
    return None


def report_from_log(log):
    """The last complete report in the log, or None."""
    report, lines = None, []
    for line in log.splitlines():
        match = LOG_LINE.match(line)
        if not match or match[3] != "flutter":
            continue
        message = match[4] + " "
        if not message.startswith(PREFIX):
            continue
        text = message[len(PREFIX) : -1]
        if text == "END":
            report, lines = "\n".join(lines), []
        else:
            if text == "Benchmark report (one run)":
                lines = []
            lines.append(text)
    return report


def crash_lines(log, pids, package=PACKAGE):
    """Log lines showing that our app crashed or Flutter reported an error.

    Crashes of other processes are common on emulators and are ignored.
    """
    found = []
    for line in log.splitlines():
        match = LOG_LINE.match(line)
        if not match:
            continue
        pid, level, tag, message = int(match[1]), match[2], match[3], match[4]
        if (
            (tag == "AndroidRuntime" and message.startswith(f"Process: {package},"))
            or f">>> {package} <<<" in message
            or ("Fatal signal" in message and pid in pids)
            or (tag == "flutter" and level in "EF")
            or (tag == "flutter" and any(e in message for e in FLUTTER_ERRORS))
        ):
            found.append(line)
    return found


def read_pidof(answer):
    """The pids in the device's answer to PIDOF.

    An empty set means the device says there is no such process. None means the
    answer says neither.
    """
    words = answer.split()
    if words == ["pidof-exit=1"]:
        return set()
    pids = words[:-1]
    if words[-1:] == ["pidof-exit=0"] and pids and all(p.isdigit() for p in pids):
        return {int(p) for p in pids}
    return None


def report_problems(report, sha):
    problems = []
    lines = report.splitlines()
    if f"Commit: {sha}" not in lines:
        problems.append(f"the report does not name the built commit {sha}")
    prefix = "Result of this run: "
    results = [line[len(prefix) :] for line in lines if line.startswith(prefix)]
    if len(results) != 1 or results[0] not in ALLOWED_RESULTS:
        problems.append(
            f"an emulator must be NOT ELIGIBLE or INVALID, result: {results}"
        )
    return problems


def adb(*args, timeout=60, check=True):
    """Runs adb on the verified emulator and returns its output as bytes."""
    line = command(*args)
    try:
        done = subprocess.run(line, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        if check:
            raise SmokeFailure(f"adb {' '.join(args)}: no answer in {timeout} s")
        return b""
    if check and done.returncode != 0:
        output = (done.stdout + done.stderr).decode(errors="replace")
        raise SmokeFailure(f"adb {' '.join(args)} failed: {output}")
    return done.stdout


def shell(*args, **kwargs):
    return adb("shell", *args, **kwargs).decode(errors="replace").strip()


class Phone:
    def __init__(self, out, package=PACKAGE):
        self.out = out
        self.package = package
        self.log = out / "logcat.txt"
        self.pids = set()
        # One set of pids for each launch the script made.
        self.launches = []
        self.ui = ""

    def wait_for_boot(self, timeout=600):
        adb("wait-for-device", timeout=timeout)
        deadline = time.monotonic() + timeout
        while shell("getprop", "sys.boot_completed", check=False) != "1":
            if time.monotonic() > deadline:
                raise SmokeFailure("the emulator did not boot in time")
            time.sleep(5)

    def new_launch(self):
        self.launches.append(set())

    def app_pids(self):
        """Asks again only while adb gives no answer, never after a definite one."""
        for attempt in range(1, ADB_ATTEMPTS + 1):
            try:
                answer = shell(PIDOF.format(self.package), timeout=20)
                pids = read_pidof(answer)
                trouble = f"unexpected answer {answer[:200]!r}"
            except SmokeFailure as failure:
                pids, trouble = None, str(failure)
            if pids is not None:
                return pids
            print(
                f"adb: no answer about the app process, attempt "
                f"{attempt}/{ADB_ATTEMPTS}: {trouble}",
                file=sys.stderr,
                flush=True,
            )
            if attempt < ADB_ATTEMPTS:
                time.sleep(5)
        raise SmokeFailure(
            f"adb gave no answer in {ADB_ATTEMPTS} attempts, so it is unknown "
            f"whether the app is running: {trouble}"
        )

    def check_alive(self):
        pids = self.app_pids()
        if not pids:
            raise SmokeFailure("the app process died")
        self.pids |= pids
        if not self.launches[-1]:
            self.launches[-1] |= pids
        elif pids != self.launches[-1]:
            raise SmokeFailure(
                "the app restarted on its own: pid "
                f"{sorted(self.launches[-1])} became {sorted(pids)}"
            )

    def dump(self):
        path = "/data/local/tmp/ui.xml"
        shell("rm", "-f", path, check=False)
        shell("uiautomator", "dump", path, check=False)
        self.ui = adb("exec-out", "cat", path, check=False).decode(errors="replace")
        return self.ui

    def tap(self, point):
        shell("input", "tap", str(point[0]), str(point[1]))

    def wait_for(self, label, timeout=120):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.check_alive()
            xml = self.dump()
            point = find_center(xml, label)
            if point:
                return point
            # A slow emulator can show "... isn't responding" over the app.
            if find_center(xml, "isn't responding"):
                wait = find_center(xml, "Wait")
                if wait:
                    self.tap(wait)
            time.sleep(2)
        raise SmokeFailure(f"'{label}' did not appear in {timeout} s")

    def screenshot(self, name):
        (self.out / name).write_bytes(adb("exec-out", "screencap", "-p", check=False))

    def read_log(self):
        return self.log.read_text(errors="replace") if self.log.exists() else ""


def last_lines(lines):
    if not lines:
        return ["(none)"]
    return [line[:400] for line in lines[-DIAGNOSTIC_LINES:]]


def diagnostics(phone):
    """What the log and the device say about the app's process, bounded."""

    def device(*args):
        return adb(*args, timeout=20, check=False).decode(errors="replace")

    log = phone.read_log().splitlines()
    pid_word = re.compile(rf"\b({'|'.join(map(str, sorted(phone.pids)))})\b")
    ours = []
    for line in log:
        match = LOG_LINE.match(line)
        if phone.package in line or (
            match
            and phone.pids
            and (int(match[1]) in phone.pids or pid_word.search(match[4]))
        ):
            ours.append(line)

    sections = {
        "pids seen, per launch": [str([sorted(pids) for pids in phone.launches])],
        "adb state and pidof now": [
            device("get-state").strip() or "(no answer)",
            device("shell", PIDOF.format(phone.package)).strip() or "(no answer)",
        ],
        "logcat lines naming the app or its pids": ours,
        "logcat lines about dying processes": [l for l in log if DEATH_LINE.search(l)],
        "events log: process deaths and kills": [
            line
            for line in device("logcat", "-d", "-b", "events").splitlines()
            if re.search(r"am_(proc_died|kill|crash|anr|low_memory)", line)
        ],
        "kernel log: memory kills (empty if not readable)": [
            line
            for line in device("shell", "dmesg").splitlines()
            if re.search(r"lowmemorykiller|out of memory|oom", line, re.IGNORECASE)
        ],
        "memory now": device("shell", "cat", "/proc/meminfo").splitlines()[:8],
    }
    out = []
    for title, lines in sections.items():
        out.append(f"--- {title} ---")
        out += last_lines(lines)
    return "\n".join(out)


def drive(phone, apk):
    for name in ("window_animation", "transition_animation", "animator_duration"):
        shell("settings", "put", "global", f"{name}_scale", "0")
    # A screen that turns off would interrupt the benchmark.
    shell("svc", "power", "stayon", "true")
    shell("settings", "put", "system", "screen_off_timeout", "1800000")
    shell("input", "keyevent", "82")

    installed = adb("install", "-r", apk, timeout=300).decode(errors="replace")
    if "Success" not in installed:
        raise SmokeFailure(f"install failed: {installed}")

    for start in range(1, 6):
        shell("am", "force-stop", PACKAGE)
        phone.new_launch()
        answer = shell(
            "am", "start", "-W",
            "-a", "android.intent.action.MAIN",
            "-c", "android.intent.category.LAUNCHER",
            "-n", ACTIVITY,
            timeout=120,
        )  # fmt: skip
        print(f"Cold start {start}:\n{answer}", flush=True)
        if "Status: ok" not in answer or "Error" in answer:
            raise SmokeFailure(f"launch {start} failed")
        developer_tools = phone.wait_for(DEVELOPER_TOOLS)

    phone.screenshot("home.png")
    phone.tap(developer_tools)
    open_chat = phone.wait_for(OPEN_CHAT)
    phone.screenshot("proof.png")
    phone.tap(open_chat)
    start_button = phone.wait_for(START_BENCHMARK)
    phone.screenshot("chat.png")
    phone.tap(start_button)

    # No UI dumps while it runs: they would disturb the app.
    deadline = time.monotonic() + 240
    while report_from_log(phone.read_log()) is None:
        phone.check_alive()
        if time.monotonic() > deadline:
            raise SmokeFailure("the report never appeared")
        time.sleep(5)
    phone.wait_for(COPY_REPORT)
    phone.screenshot("report.png")
    phone.check_alive()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apk", required=True)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--out", required=True, type=pathlib.Path)
    parser.add_argument("--serial", help="emulator-PORT, default: ANDROID_SERIAL")
    args = parser.parse_args()
    try:
        use_emulator(args.serial)
    except NotVerified as stopped:
        print(f"FAILED: {stopped}", file=sys.stderr)
        return 1
    args.out.mkdir(parents=True, exist_ok=True)
    phone = Phone(args.out)
    problems = []
    logcat = None
    try:
        phone.wait_for_boot()
        print(
            "Emulator: API",
            shell("getprop", "ro.build.version.sdk"),
            shell("head", "-n", "1", "/proc/meminfo"),
        )
        adb("logcat", "-c", check=False)
        with phone.log.open("wb") as log:
            logcat = subprocess.Popen(command("logcat", "-v", "threadtime"), stdout=log)
        drive(phone, args.apk)
    except SmokeFailure as failure:
        problems.append(str(failure))
        phone.screenshot("failure.png")
        (args.out / "failure-ui.xml").write_text(phone.ui)
    finally:
        if logcat:
            # A stream that ended by itself points at adb or the emulator.
            if logcat.poll() is not None:
                print(
                    f"adb logcat had already exited: {logcat.poll()}", file=sys.stderr
                )
            time.sleep(2)
            logcat.terminate()
            logcat.wait(timeout=30)

    log = phone.read_log()
    crashes = crash_lines(log, phone.pids)
    if crashes:
        problems.append(
            "crash or Flutter error in the log:\n" + "\n".join(crashes[:40])
        )
    report = report_from_log(log)
    if report is not None:
        (args.out / "report.txt").write_text(report + "\n")
        print(report)
        problems += report_problems(report, args.sha)
    if problems:
        print(diagnostics(phone), file=sys.stderr)
    for problem in problems:
        print(f"FAILED: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
