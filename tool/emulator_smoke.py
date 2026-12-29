#!/usr/bin/env python3
"""Smoke test of the mock APK on a running (or booting) emulator.

Usage: emulator_smoke.py --apk APK --sha COMMIT --out DIR

Installs the app, cold starts it five times, opens the developer tools, runs
the benchmark and keeps the log, screenshots and report in DIR. It fails on a broken app, never on slow
numbers: an emulator cannot measure performance.
"""

import argparse
import pathlib
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

PACKAGE = "ir.gameone.game_app.mock"
ACTIVITY = PACKAGE + "/ir.gameone.game_app.MainActivity"

# Labels from app/lib/ui/strings.dart (checked by test_emulator_smoke.py).
DEVELOPER_TOOLS = "ابزار توسعه"
OPEN_CHAT = "باز کردن گفت\u200cوگو"
START_BENCHMARK = "شروع آزمون سرعت"
COPY_REPORT = "کپی گزارش"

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


def crash_lines(log, pids):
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
            (tag == "AndroidRuntime" and message.startswith(f"Process: {PACKAGE},"))
            or f">>> {PACKAGE} <<<" in message
            or ("Fatal signal" in message and pid in pids)
            or (tag == "flutter" and level in "EF")
            or (tag == "flutter" and any(e in message for e in FLUTTER_ERRORS))
        ):
            found.append(line)
    return found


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
    """Runs adb and returns its output as bytes."""
    try:
        done = subprocess.run(["adb", *args], capture_output=True, timeout=timeout)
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
    def __init__(self, out):
        self.out = out
        self.log = out / "logcat.txt"
        self.pids = set()
        self.ui = ""

    def wait_for_boot(self, timeout=600):
        adb("wait-for-device", timeout=timeout)
        deadline = time.monotonic() + timeout
        while shell("getprop", "sys.boot_completed", check=False) != "1":
            if time.monotonic() > deadline:
                raise SmokeFailure("the emulator did not boot in time")
            time.sleep(5)

    def check_alive(self):
        pid = shell("pidof", PACKAGE, check=False)
        if not pid.split() or not all(p.isdigit() for p in pid.split()):
            raise SmokeFailure("the app process died")
        self.pids.update(int(p) for p in pid.split())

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
    args = parser.parse_args()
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
            logcat = subprocess.Popen(["adb", "logcat", "-v", "threadtime"], stdout=log)
        drive(phone, args.apk)
    except SmokeFailure as failure:
        problems.append(str(failure))
        phone.screenshot("failure.png")
        (args.out / "failure-ui.xml").write_text(phone.ui)
    finally:
        if logcat:
            time.sleep(2)
            logcat.terminate()
            logcat.wait(timeout=30)

    log = phone.read_log()
    crashes = crash_lines(log, phone.pids)
    if crashes:
        problems.append("crash or Flutter error in the log:\n" + "\n".join(crashes[:40]))
    report = report_from_log(log)
    if report is not None:
        (args.out / "report.txt").write_text(report + "\n")
        print(report)
        problems += report_problems(report, args.sha)
    for problem in problems:
        print(f"FAILED: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
