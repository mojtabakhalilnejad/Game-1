#!/usr/bin/env python3
"""Smoke test of the mock APK on a running (or booting) emulator.

Usage: emulator_smoke.py --apk APK --sha COMMIT --out DIR [--serial emulator-PORT]

It changes the device (settings, install, input), so it only runs on an emulator
named by --serial or ANDROID_SERIAL and verified by use_emulator().

Installs the app, cold starts it five times, opens the developer tools, runs
the benchmark and keeps the log, screenshots and report in DIR. It fails on a broken app, never on slow
numbers: an emulator cannot measure performance. On a failure it prints what
it knows about the app's process to the job log.

Every start that follows a force stop first waits until pidof shows no process
of the package, so each one is a true cold start and never meets the old process
while it is still dying. If the process is still there after GONE_SECONDS, the
step fails. This also holds for emulator_play.py and measure_install.py.

Every start goes through start_app(). It is good only when `am start -W` says
"Status: ok" and the process that ActivityManager started for it then logs
"STARTUP first-frame" and "STARTUP library loaded" (app/lib/startup_log.dart)
within MARKER_SECONDS. A marker in the log, written just before the start,
separates this start from earlier ones.

When a start is not good, what the device says about the app is printed and
saved as start-failure-N-* files in DIR, before anything else is stopped or
started: see collect_start_failure(). The step still fails; nothing is retried.
Stacks need a root adb, so without one they are reported as unavailable. Only a
live process whose command line is the package is asked for them.

An adb answer can be lost: exit 255 with nothing on stderr, because the
connection closed before the exit code came. There may be output, even all of
it. A command that only reads the device and would otherwise end the run is then
asked again, and the output is thrown away: see ask_again(). The log line written
before a start is written again in the same case, with a new token: see
write_marker(). So is the force stop before a start, only when nothing at all
came back. No install, start, touch or setting is repeated.

While the emulator does not answer, use_emulator() asks again for up to
VERIFY_BOUND seconds, with read-only questions only. become_root() asks the same
questions again whenever a try for a root shell did not go cleanly.
"""

import argparse
import contextlib
import dataclasses
import functools
import math
import os
import pathlib
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

# The package id of each flavor, as tool/check_apk_manifest.py has them
# (checked by the test). Both store flavors share one.
PACKAGES = {
    "mock": "ir.gameone.game_app.mock",
    "bazaar": "ir.baazistudio.lastvisit",
    "myket": "ir.baazistudio.lastvisit",
    "adtest": "ir.gameone.game_app.adtest",
}
PACKAGE = PACKAGES["mock"]


def reads_of(package):
    """The only commands adb_read() and shell_read() accept for this package:
    the arguments of adb, one pattern for each, matched whole. The variable
    parts are paths of the saves and of the installed APK, and where pull puts
    its copy on the host."""
    data = rf"/data/data/{re.escape(package)}"
    saves = rf"{data}/no_backup/saves"
    apk = rf"/data/app/(?:~~[\w=-]+/)?{re.escape(package)}-[\w=-]+/base\.apk"
    return (
        ("wait-for-device",),
        ("shell", "getprop", r"ro\.build\.version\.sdk"),
        ("shell", "head", "-n", "1", "/proc/meminfo"),
        ("shell", "dumpsys", "package", re.escape(package)),
        ("shell", "dumpsys", "input_method"),
        ("shell", "pm", "path", re.escape(package)),
        ("shell", "find", saves, "-type", "f"),
        ("shell", "ls", "-d", "-i", data),
        ("exec-out", "cat", rf"{saves}/[\w./-]+"),
        ("pull", apk, r"(?!-)[^;|&<>$`\r\n]*installed\.apk"),
    )


READS = reads_of(PACKAGE)


def use_flavor(flavor):
    """Makes PACKAGE and READS those of this flavor, mock unless called. Call it
    before anything that reads them."""
    global PACKAGE, READS
    PACKAGE = PACKAGES[flavor]
    READS = reads_of(PACKAGE)


ACTIVITY_CLASS = "ir.gameone.game_app.MainActivity"

# Labels from app/lib/ui/strings.dart (checked by test_emulator_smoke.py).
DEVELOPER_TOOLS = "ابزار توسعه"
OPEN_CHAT = "باز کردن گفت\u200cوگو"
START_BENCHMARK = "شروع آزمون سرعت"
COPY_REPORT = "کپی گزارش"

# The status line proves that the command ran on the device: without it, silence
# from adb would look the same as a missing process.
PIDOF = "pidof {}; echo pidof-exit=$?"
ADB_ATTEMPTS = 3
# How often ask_again() asks a read that gets no answer, and the pause between.
READ_ATTEMPTS = 3
READ_PAUSE = 0.5

# Log lines about processes dying, printed after a failure.
DEATH_LINE = re.compile(
    r"ActivityManager.*(has died|Killing )|lowmemorykiller|lmkd|"
    r"\sDEBUG\s*:|tombstone",
    re.IGNORECASE,
)
DIAGNOSTIC_LINES = 80

# How long a force-stopped app may take to leave the process list.
GONE_SECONDS = 5
# Printed per section when a start fails; the saved files hold everything.
START_LOG_LINES = 200
START_LINES = 80
# The extract of the native stacks: lines printed, and frames of one thread.
STACK_LINES = 200
STACK_FRAMES = 30
THREAD_HEADER = re.compile(r'^"(.*)" sysTid=(\d+)')
# Libraries of the emulator's graphics path, as they appear in a frame.
GL_FRAME = re.compile(
    r"_emulation|OpenglSystemCommon|OpenglCodecCommon|renderControl_enc|"
    r"goldfish|qemu_pipe"
)
# One line per thread: id, name, state and where in the kernel it waits.
THREADS = (
    "for t in /proc/{0}/task/*; do echo \"${{t##*/}} $(cat $t/comm) | "
    "$(grep State: $t/status) | wchan=$(cat $t/wchan)\"; done"
)

# The log tag of the line written before each start.
START_TAG = "gameone-start"
# The only command write_marker() may send, as for require_read().
MARKER_WRITES = (("shell", rf"log -t {START_TAG} \d+-\d+ && date \+%F_%T"),)
# How long after `am start -W` the app's own lines may take to show.
MARKER_SECONDS = 30
STARTUP_LINE = re.compile(r"STARTUP (first-frame|library loaded|library failed) (\d+) ms")
NEEDED_MARKS = ("first-frame", "library loaded")
# The first line of one process in a stack trace file.
TRACE_HEADER = re.compile(r"----- pid (\d+) at (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)")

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


class TimedOut(SmokeFailure):
    """adb() got no answer within its timeout."""


class NotVerified(SmokeFailure):
    """There is no verified emulator to run adb on."""

    def __init__(self, reason):
        self.reason = reason
        super().__init__(f"STOPPED, nothing was changed on the device: {reason}")


# use_emulator() asks again while the emulator gives no answer, until this many
# seconds have passed. DEVICE_WAIT and VERIFY_TIMEOUT bound one command.
VERIFY_BOUND = 300
DEVICE_WAIT = 10
VERIFY_TIMEOUT = 10
VERIFY_PAUSE = 5
# After a whole VERIFY_BOUND without an answer, the later steps of the CI job get
# this shorter bound through GITHUB_ENV.
LATER_BOUND = 30
BOUND_VARIABLE = "EMULATOR_VERIFY_SECONDS"
# become_root() gives up after ROOT_SECONDS. ROOT_PAUSE is the pause after each
# `adb root`: adbd restarts, and the one that is leaving must not be asked.
ROOT_SECONDS = 90
ROOT_PAUSE = 5
# A real emulator says "1" in at least one of these. ro.kernel.qemu is the old
# name, ro.boot.qemu the new one; the one an image does not know is empty.
QEMU_PROPERTIES = ("ro.kernel.qemu", "ro.boot.qemu")
# What adb says when the device did not answer the question.
NO_ANSWER = re.compile(
    r"device offline|device (?:'[^']*' )?not found|error: closed|"
    r"connection reset|protocol fault|cannot connect to daemon|"
    r"daemon (?:still )?not running|device still (?:connecting|authorizing)"
)
# Where tool/start_emulator.sh writes in .github/workflows/android.yml.
EMULATOR_LOG = pathlib.Path("emulator-out/emulator.log")
EMULATOR_LOG_LINES = 40
PROC = pathlib.Path("/proc")

# The verified emulator's serial. Only use_emulator() sets it.
_serial = None
# How many commands ask_again() has sent again.
retries = 0
# Why ask_again() gave up: silent to the last attempt, or the emulator not
# verified again. measure_install.py fails its run with it, also where a
# diagnostic step swallowed the error.
unanswered = []


class Lost(SmokeFailure):
    """Exit 255 with empty stderr: the answer was lost. Any output may be cut
    short."""


class Silent(Lost):
    """Lost, with empty stdout too: adb gave no answer."""


def failure_type(done):
    """The exception class for a command that failed."""
    if done.returncode != 255 or done.stderr:
        return SmokeFailure
    return Lost if done.stdout else Silent


class Unanswered(NotVerified):
    """The device did not answer, so it may only be slow."""


def _ask(*args, timeout, deadline=math.inf):
    """For _verify() only, with read-only commands: stdout, or raises."""
    name = f"adb {' '.join(args)}"
    left = deadline - time.monotonic()
    if left <= 0:
        raise Unanswered(f"'{name}' not run, no time left")
    timeout = min(timeout, left)
    try:
        done = subprocess.run(["adb", *args], capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise Unanswered(f"'{name}' gave no answer in {timeout:g} s")
    except OSError as error:
        raise NotVerified(f"adb cannot be run: {error}")
    if done.returncode != 0:
        errors = done.stderr.decode(errors="replace").strip()
        kind = Unanswered if NO_ANSWER.search(errors) else NotVerified
        raise kind(f"'{name}' failed, exit {done.returncode}: {errors[:300]}")
    return done.stdout.decode(errors="replace")


def _verify(serial, deadline=math.inf):
    """One round of questions, none past the deadline. Returns what the emulator
    said about itself."""
    ask = functools.partial(_ask, deadline=deadline)
    try:
        ask("-s", serial, "wait-for-device", timeout=DEVICE_WAIT)
    except NotVerified:
        pass  # The list below says what is wrong.
    listing = ask("devices", timeout=VERIFY_TIMEOUT).splitlines()
    if "List of devices attached" not in listing:
        raise NotVerified(f"'adb devices' answered {listing[:5]!r}")
    rows = listing[listing.index("List of devices attached") + 1 :]
    states = [r.split()[1:] for r in rows if r.split()[:1] == [serial]]
    if states != [["device"]]:
        found = ", ".join(" ".join(s) for s in states) or "not attached"
        booting = found in ("not attached", "offline", "connecting", "authorizing")
        kind = Unanswered if booting else NotVerified
        raise kind(f"{serial} is not ready, 'adb devices' says: {found}")
    answers = {}
    for name in QEMU_PROPERTIES:
        answers[name] = ask(
            "-s", serial, "shell", "getprop", name, timeout=VERIFY_TIMEOUT
        ).strip()
        if answers[name] not in ("1", ""):
            break  # A definite no: the other answer cannot change it.
    said = ", ".join(f"{name}={value[:100]!r}" for name, value in answers.items())
    if "1" not in answers.values() or not set(answers.values()) <= {"1", ""}:
        raise NotVerified(f"{serial} does not say it is an emulator: {said}")
    return said


def _emulator_processes():
    found = []
    for folder in PROC.glob("[0-9]*"):
        try:
            words = (folder / "cmdline").read_bytes().split(b"\0")
            if not os.path.basename(words[0]).startswith(b"qemu-system"):
                continue
            status = (folder / "status").read_text(errors="replace")
        except OSError:
            continue  # It ended meanwhile.
        state = re.search(r"^State:\s*(.*)$", status, re.MULTILINE)
        found.append(f"pid {folder.name}, state {state[1] if state else 'unknown'}")
    return found


def describe_emulator():
    """In CI, after a refusal: tells a dead emulator from a slow one."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return
    found = "; ".join(_emulator_processes()) or "none: no qemu-system process"
    lines = [f"Emulator process: {found}"]
    try:
        log = EMULATOR_LOG.read_text(errors="replace").splitlines()
        lines.append(f"--- end of {EMULATOR_LOG} ---")
        lines += [line[:400] for line in log[-EMULATOR_LOG_LINES:]]
    except OSError as error:
        lines.append(f"{EMULATOR_LOG} cannot be read: {error}")
    print("\n".join(lines), file=sys.stderr, flush=True)


def _verify_bound():
    value = os.environ.get(BOUND_VARIABLE, "")
    return min(int(value), VERIFY_BOUND) if value.isdecimal() else VERIFY_BOUND


def _shorten_later_waits():
    path = os.environ.get("GITHUB_ENV")
    if not path:
        return
    try:
        with open(path, "a", encoding="utf-8") as file:
            file.write(f"{BOUND_VARIABLE}={LATER_BOUND}\n")
    except OSError as error:
        print(f"GITHUB_ENV not written: {error}", file=sys.stderr)


def use_emulator(serial=None):
    """Makes adb() and command() work, on this emulator only. Call it before
    anything else touches a device.

    serial, or else ANDROID_SERIAL, must look like emulator-PORT, be listed by
    `adb devices` as "device", and the device must say it is an emulator. While
    it gives no answer (it may be booting), it is asked again until the bound;
    any definite other answer raises NotVerified at once, and so does the
    silence after the bound. Returns the serial and also puts it in
    ANDROID_SERIAL, for child processes.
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
    deadline = time.monotonic() + _verify_bound()
    while True:
        try:
            said = _verify(serial)
            break
        except Unanswered as silent:
            if time.monotonic() >= deadline:
                _shorten_later_waits()
                describe_emulator()
                raise
            print(f"No answer yet, asking again: {silent.reason}", flush=True)
            time.sleep(VERIFY_PAUSE)
        except NotVerified:
            describe_emulator()
            raise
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


def crash_lines(log, pids, package=None):
    """Log lines showing that our app crashed or Flutter reported an error.

    Crashes of other processes are common on emulators and are ignored.
    """
    package = package or PACKAGE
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
            raise TimedOut(f"adb {' '.join(args)}: no answer in {timeout} s")
        return b""
    if check and done.returncode != 0:
        output = (done.stdout + done.stderr).decode(errors="replace")
        raise failure_type(done)(
            f"adb {' '.join(args)} failed, exit {done.returncode}: {output}"
        )
    return done.stdout


def shell(*args, **kwargs):
    return adb("shell", *args, **kwargs).decode(errors="replace").strip()


def verify_after(silent):
    """Verifies the serial in use again after silent, or fails.

    A refusal leaves no verified device, so nothing more is sent.
    """
    # Never None here (the silent command needed it), so no other device can be
    # chosen.
    serial = _serial
    try:
        use_emulator(serial)
    except NotVerified as refused:
        gave_up = (
            f"{silent}; not asked again, {serial} could not be verified "
            f"again: {refused.reason}"
        )
        unanswered.append(gave_up)
        print(f"FAILED: {gave_up}", file=sys.stderr, flush=True)
        raise SmokeFailure(gave_up)


def require_read(command, allowed=None):
    """Raises ValueError unless command matches one of allowed: as many
    arguments, each matched whole by its pattern, and no ".." in a path."""
    for patterns in READS if allowed is None else allowed:
        if len(command) == len(patterns) and all(
            isinstance(word, str)
            and ".." not in word.split("/")
            and re.fullmatch(pattern, word)
            for pattern, word in zip(patterns, command)
        ):
            return
    raise ValueError(f"not an allowed read, nothing was sent: {command!r}")


def ask_again(
    send, command, label="ADB-RETRY", shown=None, allowed=None, lost=Silent
):
    """send(*command), sent again while it raises lost.

    command must pass require_read() before anything is sent; it is what send
    gets. It may be a function that gives the words anew for each attempt, and
    each of them must pass. allowed is None for READS, except for MARKER_WRITES and the
    fixed lists of measure_install.py.

    lost is Lost for reads: exit 255 and empty stderr, with or without output.
    The default, Silent (no output either), is for the changes measure_install.py
    may run twice. Output that came with 255 is never an answer, as it can be cut
    short. No allowed read ends with 255 by itself: the shell tools and `if` here
    report 0 or 1, adb's own commands (wait-for-device, pull) print their errors
    on stderr, and 255 is what adb gives when the connection closes without an
    exit code. If one ever did, it would be asked again and then fail the run.

    Every other failure raises at once: any stderr text, any other exit code, a
    timeout. Before each repeat use_emulator() verifies the serial in use again.
    Each repeat prints a line with label and the command. Giving up names the
    first lost answer.

    Repeating cannot turn a real failure green. A lost answer says nothing
    about the device or the game, and a pure read changes neither, so asking
    again does not remove or redo what a check looks for. The answer then given
    is judged like a first answer: a dead app, a missing save or a changed file
    is still reported as such. Reads that stay silent fail the run.

    Total time of one read, with timeout the bound of one command: at most
    READ_ATTEMPTS * timeout, plus READ_ATTEMPTS - 1 times the pause and one
    verification of VERIFY_BOUND + 45 s. That is 871 s for timeout=60, 1591 s
    for the pull (300) and 2491 s for wait-for-device (600).
    """
    global retries
    first = None
    for tried in range(1, READ_ATTEMPTS + 1):
        words = command() if callable(command) else command
        require_read(words, allowed)
        name = " ".join((shown or f"adb {' '.join(words)}").split())  # On one line.
        try:
            return send(*words)
        except lost as failure:
            first = first or failure
            if tried == READ_ATTEMPTS:
                gave_up = f"{first}, asked {tried} times"
                unanswered.append(gave_up)
                raise SmokeFailure(gave_up)
            time.sleep(READ_PAUSE)
            verify_after(first)
            retries += 1
            what = (
                "no output"
                if isinstance(failure, Silent)
                else "no stderr, output thrown away"
            )
            print(
                f"{label} {name}: exit 255 and {what}, asking again "
                f"({tried + 1} of {READ_ATTEMPTS})",
                flush=True,
            )


def adb_read(*args, **kwargs):
    """adb() for one of READS: see ask_again()."""
    return ask_again(lambda *words: adb(*words, **kwargs), args, lost=Lost)


def shell_read(*args, **kwargs):
    """shell() for one of READS: see ask_again()."""
    return ask_again(
        lambda _, *words: shell(*words, **kwargs),
        ("shell", *args),
        lost=Lost,
    )


def _adb_until(deadline, limit, *args):
    """(True, stdout) of one adb command, or (False, what went wrong). It gets
    limit seconds at most, none past the deadline. (None, why) if not run."""
    line = command(*args)
    name = f"adb {' '.join(args)}"
    left = deadline - time.monotonic()
    if left <= 0:
        return None, f"{name}: not run, no time left"
    try:
        done = subprocess.run(line, capture_output=True, timeout=min(limit, left))
    except subprocess.TimeoutExpired as expired:
        return False, f"{name}: no answer in {expired.timeout:.0f} s"
    except OSError as error:
        return False, f"{name}: {error}"
    if done.returncode != 0:
        output = (done.stdout + done.stderr).decode(errors="replace").strip()
        return False, f"{name} failed, exit {done.returncode}: {output[:300]}"
    return True, done.stdout.decode(errors="replace").strip()


def _verify_again(deadline):
    """Proves anew that the serial in use is an emulator, asking again while
    there is no answer. Raises NotVerified on a definite no, or Unanswered at
    the deadline.
    """
    while True:
        try:
            _verify(_serial, deadline)
            return
        except Unanswered as silent:
            left = deadline - time.monotonic()
            if left <= 0:
                raise
            print(f"No answer yet, asking again: {silent.reason}", flush=True)
            time.sleep(min(VERIFY_PAUSE, left))


def become_root():
    """Asks for root until `id -u` answers 0, for ROOT_SECONDS at most; being
    root already is fine, so asking again is safe. Returns what the last
    `adb root` said, "" if it failed.

    If the first try did not go cleanly, the connection may have dropped and
    another device may be behind the serial. So it is verified again before
    every further `adb root` and before a root shell counts, and one ROOT-RETRY
    line is printed on success. On any failure the serial is forgotten, so that
    nothing more can be sent to the device.
    """
    global _serial
    deadline = time.monotonic() + ROOT_SECONDS
    tries, failures = 0, []
    command("root")  # Without a verified emulator, stop here.
    try:
        while time.monotonic() < deadline:
            if tries:
                _verify_again(deadline)
                if time.monotonic() >= deadline:
                    break
            tries += 1
            asked, said = _adb_until(deadline, 20, "root")
            time.sleep(max(0, min(ROOT_PAUSE, deadline - time.monotonic())))
            waited, waiting = _adb_until(deadline, 30, "wait-for-device")
            answered, uid = _adb_until(deadline, 10, "shell", "id", "-u")
            # adb can exit 0 and still refuse, as on a production build.
            found = [said] if said else []
            if not waited:
                found.append(waiting)
            if answered and uid == "0":
                if tries > 1 or not (asked and waited):
                    _verify_again(deadline)
                    before = "; ".join(failures or found)
                    print(
                        f"ROOT-RETRY root shell after {tries} "
                        f"{'try' if tries == 1 else 'tries'}, before: "
                        f"{' '.join(before.split())}",
                        flush=True,
                    )
                return said if asked else ""
            # A try the deadline cut off does not hide the last real answer.
            if answered is None and failures:
                continue
            found.append(f"id -u answered {uid!r}" if answered else uid)
            failures = found
    except NotVerified as refused:
        serial, _serial = _serial, None
        raise SmokeFailure(
            f"STOPPED, nothing more is sent to the device: {serial} could not be "
            f"verified again after {tries} root tries: {refused.reason}; before: "
            f"{'; '.join(failures or found)}"
        )
    _serial = None
    raise SmokeFailure(
        f"no root shell after {tries} tries in {ROOT_SECONDS} s: "
        f"{'; '.join(failures)}"
    )


@dataclasses.dataclass
class Attempt:
    """One start: its log marker, the device's time then, and what it logged."""

    token: str
    began: str | None
    marks: dict = dataclasses.field(default_factory=dict)


class Phone:
    def __init__(self, out, package=None):
        self.out = out
        self.package = package or PACKAGE
        self.log = out / "logcat.txt"
        self.pids = set()
        # One set of pids for each launch the script made.
        self.launches = []
        self.ui = ""
        self.start_failures = 0
        self.attempt = None

    def force_stop(self):
        """Stops the app and waits until it has no process any more.

        Stopping a stopped app changes nothing, so this one change is sent again
        after a silent loss (exit 255, no output at all): see ask_again().
        """
        ask_again(
            lambda _, *words: shell(*words),
            ("shell", "am", "force-stop", self.package),
            allowed=(("shell", "am", "force-stop", re.escape(self.package)),),
        )
        deadline = time.monotonic() + GONE_SECONDS
        while True:
            pids = self.app_pids()
            if not pids:
                return
            if time.monotonic() >= deadline:
                raise SmokeFailure(
                    f"{self.package} still has a process {GONE_SECONDS} s after "
                    f"force-stop: pid {sorted(pids)}"
                )
            time.sleep(0.2)

    def wait_for_boot(self, timeout=600):
        adb_read("wait-for-device", timeout=timeout)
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


def _read(*args, timeout=20):
    """(output, None), or (what came, why it is unreadable). Never raises."""
    try:
        done = subprocess.run(command(*args), capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return b"", f"no answer in {timeout} s"
    except (OSError, SmokeFailure) as error:
        return b"", str(error)
    errors = done.stderr.decode(errors="replace").strip()[:300]
    if done.returncode != 0:
        return done.stdout, f"exit {done.returncode}: {errors}"
    if not done.stdout.strip():
        return b"", f"empty answer {errors}".strip()
    return done.stdout, None


def _report(path, title, lines, limit=START_LINES):
    """Saves every line to path and prints at most limit of them."""
    try:
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError as error:
        title = f"{title} (not saved: {error})"
    shown = [line[:400] for line in lines]
    if len(shown) > limit:
        # Both ends: the start of a launch matters as much as its end.
        left_out = f"... {len(shown) - limit} lines left out, see {path.name} ..."
        shown = shown[: limit // 2] + [left_out] + shown[-(limit - limit // 2) :]
    text = "\n".join([f"--- START-DIAG {title} ---", *(shown or ["(none)"])])
    print(text, file=sys.stderr, flush=True)


def stack_extract(lines, pid):
    """Of a `debuggerd -b` dump, the threads that matter for a first frame:
    raster, main, ui, RenderThread and any inside the emulator's GL libraries."""
    threads, frames = [], None
    for line in lines:
        header = THREAD_HEADER.match(line)
        if header:
            frames = [line]
            threads.append((header[1], int(header[2]), frames))
        elif frames is not None and line.startswith("  "):
            frames.append(line)
        else:
            frames = None
    if not threads:
        return lines  # An unknown format: show what there is.

    def rank(thread):
        name, tid, frames = thread
        wanted = (
            name.endswith(".raster"),
            tid == pid,
            name.endswith(".ui"),
            name == "RenderThread",
            any(GL_FRAME.search(frame) for frame in frames),
        )
        return wanted.index(True) if any(wanted) else len(wanted), len(wanted)

    picked = sorted((t for t in threads if rank(t)[0] < rank(t)[1]), key=rank)
    out = [f"{len(picked)} of {len(threads)} threads shown"]
    for _, _, frames in picked:
        out += frames[: 1 + STACK_FRAMES]
    return out


def since_marker(log, token):
    """The complete lines after this start's marker, or None without it."""
    lines = log.split("\n")[:-1]
    for index, line in enumerate(lines):
        match = LOG_LINE.match(line)
        if match and match[3] == START_TAG and match[4].strip() == token:
            return lines[index + 1 :]
    return None


def started_pids(lines, package):
    """The pids ActivityManager says it started for the package, in order."""
    pattern = re.compile(rf"Start proc (\d+):{re.escape(package)}/")
    found = []
    for line in lines:
        match = LOG_LINE.match(line)
        if match and match[3] == "ActivityManager":
            started = pattern.match(match[4])
            if started and int(started[1]) not in found:
                found.append(int(started[1]))
    return found


def startup_marks(lines, pid):
    """{step: milliseconds since main} of the STARTUP lines that pid logged."""
    marks = {}
    for line in lines:
        match = LOG_LINE.match(line)
        if match and int(match[1]) == pid and match[3] == "flutter":
            mark = STARTUP_LINE.fullmatch(match[4].strip())
            if mark:
                marks[mark[1]] = int(mark[2])
    return marks


def wait_for_startup(phone):
    """(pid, marks) once the process of this start has drawn and loaded."""
    deadline = time.monotonic() + MARKER_SECONDS
    while True:
        lines = since_marker(phone.read_log(), phone.attempt.token)
        pids = started_pids(lines or [], phone.package)
        if len(pids) > 1:
            raise SmokeFailure(f"one start made more than one process: pids {pids}")
        marks = startup_marks(lines, pids[0]) if pids else {}
        if "library failed" in marks:
            raise SmokeFailure(f"pid {pids[0]} logged STARTUP library failed")
        missing = [step for step in NEEDED_MARKS if step not in marks]
        if not missing:
            return pids[0], marks
        if time.monotonic() >= deadline:
            if lines is None:
                why = "the log stream does not hold this start's marker"
            elif not pids:
                why = "no 'Start proc' of the package since this start"
            else:
                why = f"pid {pids[0]} did not log STARTUP {' or '.join(missing)}"
            raise SmokeFailure(f"{why}, after waiting {MARKER_SECONDS} s")
        time.sleep(0.5)


def _status_ok(answer):
    return True if "Status: ok" in answer.splitlines() else None


def write_marker():
    """(token, device time) of a new log line, written before a start.

    It only adds a line to the log, so a lost answer is asked again: see
    ask_again(). Every attempt writes a new token and only the answered one is
    returned, so the line of a lost attempt or of an earlier start is never taken
    for this start's. Any other failure, or an answer that is not the date,
    raises.
    """
    tokens = []

    def command():
        tokens.append(f"{os.getpid()}-{time.time_ns()}")
        return ("shell", f"log -t {START_TAG} {tokens[-1]} && date +%F_%T")

    said = ask_again(
        lambda _, *words: shell(*words), command, allowed=MARKER_WRITES, lost=Lost
    )
    began = said.replace("_", " ")
    if not re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d", began):
        raise SmokeFailure(f"the start marker: date answered {said[:200]!r}")
    return tokens[-1], began


def start_app(phone, what, parse=_status_ok, timeout=120):
    """Starts the stopped app once and returns parse(the answer of am start -W).

    Fails if parse answers None, or if the started process does not log its
    STARTUP lines; either way the evidence is collected first. The log must be
    streaming to phone.log. The marks end up in phone.attempt.marks.
    """
    phone.attempt = Attempt(*write_marker())
    with diagnosing_start(phone):
        answer = shell(
            "am", "start", "-W",
            "-a", "android.intent.action.MAIN",
            "-c", "android.intent.category.LAUNCHER",
            "-n", f"{phone.package}/{ACTIVITY_CLASS}",
            timeout=timeout,
        )  # fmt: skip
        value = None if "Error" in answer else parse(answer)
        if value is None:
            raise SmokeFailure(f"{what} failed: {answer}")
        pid, phone.attempt.marks = wait_for_startup(phone)
        phone.pids.add(pid)
        phone.launches[-1].add(pid)
    return value


def marks_text(marks):
    return ", ".join(f"STARTUP {step} {marks[step]} ms" for step in NEEDED_MARKS)


def not_our_process(pid, package):
    """Why pid must not be signalled, or None if it is the package's process."""
    name, trouble = _read("shell", "cat", f"/proc/{pid}/cmdline")
    if trouble:
        return f"its cmdline cannot be read, it may be dead ({trouble})"
    if name.rstrip(b"\0") != package.encode():
        return f"it is another process, cmdline {name[:100]!r}"
    return None


def anr_lines(lines, pid, package):
    """ActivityManager's report of an ANR of the package's process pid."""
    title = re.compile(rf"ANR in {re.escape(package)}(?![\w.:])")
    found, block, logger = [], [], None
    for line in [*lines, ""]:
        match = LOG_LINE.match(line)
        ours = match and match[3] == "ActivityManager"
        new = bool(ours and title.match(match[4]))
        if block and (new or not ours or match[1] != logger):
            if any(x.endswith(f": PID: {pid}") for x in block):
                found += block
            block = []
        if new:
            block, logger = [line], match[1]
        elif block and ours:
            block.append(line)
    return found


def trace_of(lines, pid, package, began):
    """Of a stack trace file, what was written for pid since began."""
    found, block = [], []
    for line in [*lines, "----- pid 0 at 0000-00-00 00:00:00 -----"]:
        header = TRACE_HEADER.match(line)
        if header:
            if f"Cmd line: {package}" in [x.rstrip() for x in block]:
                found += block
            new = began and int(header[1]) == pid and header[2] >= began
            block = [line] if new else []
        elif block:
            block.append(line)
    return found or [f"no trace of pid {pid} written since this start"]


def _collect(phone):
    phone.start_failures += 1
    prefix = f"start-failure-{phone.start_failures}"

    def report(name, title, lines, **kwargs):
        _report(phone.out / f"{prefix}-{name}.txt", title, lines, **kwargs)

    def ask(name, title, *args, pick=None, limit=START_LINES, **kwargs):
        output, trouble = _read(*args, **kwargs)
        lines = output.decode(errors="replace").splitlines()
        if pick:
            # The whole answer is saved, the picked lines are printed.
            try:
                (phone.out / f"{prefix}-{name}-all.txt").write_bytes(output)
            except OSError:
                pass
            lines = pick(lines)
        if trouble:
            lines.append(f"unreadable: {trouble}")
        report(name, title, lines, limit=limit)
        return output.decode(errors="replace").strip()

    # First, so that it shows the moment of the failure.
    picture, trouble = _read("exec-out", "screencap", "-p")
    if not picture.startswith(b"\x89PNG"):
        trouble = trouble or "not a PNG"
    else:
        try:
            (phone.out / f"{prefix}.png").write_bytes(picture)
        except OSError as error:
            trouble = str(error)
    saved = f"unreadable: {trouble}" if trouble else f"saved as {prefix}.png"
    report("screenshot", "screenshot", [saved])

    def log_now():
        """The log, and its lines since this start's marker (None without)."""
        token = phone.attempt.token if phone.attempt else None
        log = phone.read_log()
        since = since_marker(log, token) if token else None
        if not log or (token and since is None):
            # The stream may have ended: ask the device's buffers.
            dump = _read("logcat", "-d", "-v", "threadtime")[0].decode(errors="replace")
            found = since_marker(dump, token) if token else None
            if not log or found is not None:
                return dump, found
        return log, since

    answer = ask("pidof", "pidof", "shell", PIDOF.format(phone.package))
    pids = read_pidof(answer) or set()
    pids |= set(started_pids(log_now()[1] or [], phone.package))
    report("pids", "pids looked at (pidof, 'Start proc' of this start)",
           [str(sorted(pids))])  # fmt: skip
    root = ask("id", "adb user", "shell", "id", "-u") == "0"

    for pid in sorted(pids):
        ask(f"status-{pid}", f"status of {pid}", "shell", "cat", f"/proc/{pid}/status")
        ask(f"wchan-{pid}", f"wchan of {pid}", "shell", "cat", f"/proc/{pid}/wchan")
        ask(f"threads-{pid}", f"threads of {pid}", "shell", THREADS.format(pid))

    about = re.compile(
        rf"{re.escape(phone.package)}|mResumedActivity|mFocusedApp|mCurrentFocus"
    )
    for what in ("activities", "windows"):
        service = "activity" if what == "activities" else "window"
        ask(what, f"dumpsys {service} {what}", "shell", "dumpsys", service, what,
            pick=lambda lines: [x for x in lines if about.search(x)])  # fmt: skip

    # Last of the reads of the process: asking for stacks disturbs it.
    began = phone.attempt.began if phone.attempt else None
    for pid in sorted(pids):
        if not root:
            why = "unreadable: thread stacks need a root adb"
            report(f"stacks-{pid}", f"stacks of {pid}", [why])
            continue
        why = not_our_process(pid, phone.package)
        if why:
            report(f"stacks-{pid}", f"stacks of {pid}", [f"not signalled: {why}"])
            continue
        ask(f"native-{pid}", f"native stacks of {pid}",
            "shell", "debuggerd", "-b", str(pid), timeout=30,
            pick=lambda lines: stack_extract(lines, pid), limit=STACK_LINES)  # fmt: skip
        # Again: the process may have ended meanwhile.
        why = not_our_process(pid, phone.package)
        if why:
            report(f"signal-{pid}", f"kill -3 {pid}", [f"not signalled: {why}"])
            continue
        # ART answers SIGQUIT by writing its stacks under /data/anr.
        _, trouble = _read("shell", "kill", "-3", str(pid))
        # kill prints nothing when it works.
        if trouble and not trouble.startswith("empty answer"):
            report(f"signal-{pid}", f"kill -3 {pid}", [f"failed: {trouble}"])
        time.sleep(3)
        ask(f"anr-{pid}", f"trace of {pid} in the newest file of /data/anr", "shell",
            "f=$(ls -t /data/anr/* | head -n 1); echo $f; cat $f",
            pick=lambda lines: trace_of(lines, pid, phone.package, began))  # fmt: skip

    time.sleep(1)  # For the log to arrive.
    log, since = log_now()
    for pid in sorted(pids):
        found = anr_lines(since or [], pid, phone.package)
        if found:
            report(f"am-anr-{pid}", f"ANR of {pid} during this start", found)
    word = re.compile(rf"\b({'|'.join(map(str, sorted(pids)))})\b") if pids else None
    title = "logcat lines of those pids and the package"
    if since is None:
        title += " (no start marker: earlier starts are included)"
    else:
        log = "\n".join(since)
    startup = []
    for line in [] if since is None else since:
        match = LOG_LINE.match(line)
        if match and int(match[1]) in pids and match[3] == "flutter":
            if match[4].startswith("STARTUP "):
                startup.append(line)
    report("startup", "STARTUP lines of those pids", startup)
    lines = []
    for line in log.splitlines():
        match = LOG_LINE.match(line)
        if phone.package in line or (
            word and match and (int(match[1]) in pids or word.search(match[4]))
        ):
            lines.append(line)
    if not lines:
        lines = [f"unreadable or empty: no line of {sorted(pids)} or the package"]
    report("logcat", title, lines,
           limit=START_LOG_LINES)  # fmt: skip


def collect_start_failure(phone):
    """What the device says about an app that did not start, bounded, printed
    and saved. It stops and starts nothing, and never raises."""
    try:
        _collect(phone)
    except Exception as error:  # The start's own failure must stay the answer.
        print(f"START-DIAG stopped early: {error!r}", file=sys.stderr, flush=True)


@contextlib.contextmanager
def diagnosing_start(phone):
    """Put around a start: if it fails, collects and lets the failure through."""
    try:
        yield
    except (SmokeFailure, OSError):
        collect_start_failure(phone)
        raise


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
        phone.force_stop()
        phone.new_launch()
        def show(answer):
            print(f"Cold start {start}:\n{answer}", flush=True)
            return _status_ok(answer)

        start_app(phone, f"launch {start}", show)
        print(f"Cold start {start}: {marks_text(phone.attempt.marks)}", flush=True)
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
            shell_read("getprop", "ro.build.version.sdk"),
            shell_read("head", "-n", "1", "/proc/meminfo"),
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
