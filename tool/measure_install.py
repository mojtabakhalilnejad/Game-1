#!/usr/bin/env python3
"""Measures install size, install space and cold start of x86_64 APKs.

Usage: measure_install.py --compressed DIR --baseline DIR --out DIR
       [--serial emulator-PORT]

Each DIR holds app-x86_64-<flavor>-release.apk for every flavor: the APKs as
shipped, and the same commit built with uncompressed libraries. Needs a running
emulator whose image allows `adb root` (the "default" and "google_apis" images).
It changes the device (root, install, uninstall), so it only runs on an emulator
named by --serial or ANDROID_SERIAL and verified by smoke.use_emulator().

For each APK, on a phone without the app: install, five cold starts, check that
the home screen is usable and the process stays alive, read the sizes, install
the same APK again as an update, start it once more, uninstall.

Sizes are blocks in use on the device (`du`, as root), not sums of ZIP entries.
"installed" is base.apk plus the lib folder; "all" adds compiled code and app
data. Directory blocks count in these sizes, so an app with no unpacked library
still has a lib folder of a few KiB. Whether libraries are unpacked is therefore
decided by counting the .so files in the app's code folder, not from a size.

Peak use is the free space of /data before `pm install` minus the least free
space seen during it. The samples are taken one after another with a short
pause, so a brief peak can be missed: the number is a lower bound ("at least").
Anything else writing to /data is counted too.

"Kept" is the free space before minus the free space after: once right after the
install, and once "settled", when the last readings (each after a `sync`) stay
together for a few seconds, or after about 15 s. A release later than that is
not seen. At both moments the script also lists what is new in /data/app besides
the current code folder (what was there before the first install is listed once,
then left out), and the deleted files of /data/app that a process still has open
or mapped. If such a file was already held before an install and is released
during it, "kept" includes that space coming back: the table then says
"distorted" and the log says why (the raw number stays in results.json). These
diagnostics say "unknown" when they cannot be read and do
not fail the run. In their sizes, "left" is blocks in use and "deleted but open"
is the length of each file, counted once.

The time from the end of `pm install` until the reading "right after" it
returned is reported ("read after, seconds"). If that reading needed a repeat
(see below) or took over LATE_SECONDS, it is marked "late": it is then not an
immediate measurement. That alone does not fail the run.

The APK to install is copied to /data/local/tmp before the first reading and
removed after the last one, so it cancels out of peak use and "kept", and it is
not in any installed size. A phone needs room for that download too.

`df -k /data` may name a bind mount of /data instead, so its row is matched by
the device that /proc/mounts gives for /data, not by the mount point.

Cold start is the TotalTime of `am start -W` after a force stop: an emulator
number, only good for comparing the two variants in one run. Each start waits
until the stopped app has no process (smoke.Phone.force_stop), so it is a true
cold start, and counts only if the app then logs its first frame and library
(smoke.start_app). The times of those two lines, since `main`, are printed next
to TotalTime. A start that fails is described before anything else is done
(smoke.collect_start_failure).

One APK, STRESS_APK, is also cold started up to STRESS_STARTS more times at the
end, while it is still installed, to see how often a start fails: the count, the
slowest TotalTime and every failure are printed and kept in results.json. It
stops early after STRESS_SECONDS or STRESS_FAILURES failures, and any failed
start fails the run. So few starts can show a hang, not rule one out.

Fails on a broken app, unexpected device output or an installed size over the
limit, never on the times. A failed step is reported at once with what the device
printed, and the steps that do not depend on it still run.

One exception: an `adb shell` session can close before the exit code arrives.
A read-only probe (ask_read) that ends with exit 255 and nothing on stderr is
asked again, with or without output, which is thrown away: see smoke.ask_again().
This happens up to smoke.READ_ATTEMPTS times, and only after
smoke.use_emulator() has verified the same serial once more. If that fails,
nothing more is sent to the device and the run fails. Each repeat prints a
MEASURE-RETRY line and the summary counts them.

Separately, repeat_safe_change() runs these commands, which change the device but
are safe to run twice and are not measured: `touch` of STOP, `sync` and `am
force-stop` of one of the app's packages. It repeats them only when nothing came
on stdout either, and refuses any other command with ValueError before anything
is sent.

The two `rm -f` calls are stricter (remove_files(), which takes only REMOTE_APK
and STOP). After a silent one the serial is verified again and a read-only probe
asks of each file whether it is "present" or "absent"; any other answer is not
absent. All absent is success, with a MEASURE-RETRY line. A file still there is
removed once more, but only after the serial has been verified again right
before that second `rm -f`, then probed again. If it stays, a probe gives no
valid answer or the emulator cannot be verified, the failure names the first
silent `rm -f`.

The log line before each start is written again
after a lost answer (smoke.write_marker(), which prints ADB-RETRY).

No other command that changes the device is repeated (nor pm
install or an app start), except `adb root` before anything is installed
(smoke.become_root(), which prints ROOT-RETRY).
The results are printed at the end and written to DIR/results.json.
"""

import argparse
import json
import pathlib
import re
import statistics
import subprocess
import sys
import time

import check_apk_native
import emulator_smoke as smoke

FLAVORS = ("mock", "bazaar", "myket")
VARIANTS = ("baseline", "compressed")
# From app/lib/ui/strings.dart (checked by test_measure_install.py): the button
# of a loaded case on the home screen, in every flavor.
HOME_LABEL = "شروع پرونده"
REMOTE_APK = "/data/local/tmp/measured.apk"
STOP = "/data/local/tmp/stop-sampling"
# At most 6000 samples, so a lost stop file cannot leave the loop running.
SAMPLER = (
    f"i=0; while [ ! -e {STOP} ] && [ $i -lt 6000 ]; do "
    "df -k /data | tail -n 1; sleep 0.05; i=$((i+1)); done"
)
SETTLE_SECONDS = 10
# The "right after" free space reading is late above this many seconds from the
# end of `pm install`. Normally only the sampler's end (it looks for its stop
# file every 0.05 s), `sync` and `df` lie between, which should take well under
# this; more means something stalled.
LATE_SECONDS = 5
# The extra cold starts (see above).
STRESS_APK = ("myket", "baseline")
STRESS_STARTS = 20
STRESS_SECONDS = 50
STRESS_FAILURES = 3
# Free space has settled when STABLE_READS readings, one per second, differ by
# at most STABLE_BYTES.
STABLE_READS = 4
STABLE_BYTES = 64 * 1024
SETTLE_LIMIT = 15
APPS = "/data/app"
# One `du` line for each entry of /data/app.
ENTRIES = f'''
for e in {APPS}/* {APPS}/.[!.]*; do
  if [ -e "$e" ]; then du -s -k "$e"; fi
done'''
# The names of our own folders there start like this (every flavor).
OUR_APPS = ("ir.gameone.game_app", smoke.PACKAGES["bazaar"])
# One `adb shell` command for what may still hold space: the entries of
# /data/app (du lines), then the deleted files there that are open (F) or mapped
# (M) as "pid inode bytes path", each with the process name (N). FD-OK, MAPS-OK
# and END show that the lookups could be made at all.
LOOK = f"""{ENTRIES}
name() {{ echo -n "N $1 "; cat /proc/$1/cmdline; echo; }}
ls -l /proc/1/fd >/dev/null && echo FD-OK
ls -l /proc/[0-9]*/fd | grep -e '^/proc/' -e ' -> {APPS}/.*(deleted)$' |
while read -r line; do
  case $line in
    /proc/*:) d=${{line%:}} ;;
    *) left=${{line%% -> *}}; p=${{d#/proc/}}; p=${{p%/fd}}
       s=$(stat -L -c '%i %s' $d/${{left##* }}) || s='? ?'
       echo "F $p $s ${{line#* -> }}"; name $p ;;
  esac
done
grep -q . /proc/1/maps && echo MAPS-OK
grep -H '{APPS}/.*(deleted)$' /proc/[0-9]*/maps |
while read -r where perms offset dev inode path; do
  p=${{where#/proc/}}; p=${{p%%/*}}
  s=$(stat -L -c %s /proc/$p/map_files/${{where##*:}}) || s='?'
  echo "M $p $inode $s $path"; name $p
done
echo END
"""
# A process that ends while it is being looked at is not a failed lookup.
GONE = ("No such file or directory", "No such process")
DF_HEADER = "Filesystem 1K-blocks Used Available Use% Mounted on".split()

# The paths in /data/app before the first install, not ours; None if unknown.
# Only main() sets it.
preexisting = None
def package_of(flavor):
    # bazaar and myket share one application id.
    return smoke.PACKAGE if flavor == "mock" else smoke.PACKAGES[flavor]


def probes():
    """What ask_read() may send, as for smoke.require_read().

    Reads: df -k /data; cat /proc/mounts; getprop of the API level; pm path of
    our packages; du -s -k of their data folder, code folder, base.apk, lib and
    oat; find of the files of a code folder; find in the dalvik cache with its
    fixed `-exec du`; the fixed listing of /data/app; and whether REMOTE_APK,
    STOP, lib or oat exists. Nothing here changes the device.
    """
    packages = sorted({package_of(flavor) for flavor in FLAVORS})
    ours = "|".join(map(re.escape, packages))
    code = rf"/data/app/(?:~~[\w=-]+/)?(?:{ours})-[\w=-]+"
    fixed = "|".join(map(re.escape, (REMOTE_APK, STOP)))

    def exists(path, yes, no):
        return rf"if \[ -e (?:{path}) \]; then echo {yes}; else echo {no}; fi"

    whole = [
        ("df", "-k", "/data"),
        ("cat", "/proc/mounts"),
        ("getprop", "ro.build.version.sdk"),
        (f"ls {APPS} >/dev/null && {{ {ENTRIES}\necho END; }}",),
    ]
    for package in packages:
        whole += [
            ("pm", "path", package),
            (f"find /data/dalvik-cache -name '*{package}*' -exec du -k {{}} \\;",),
        ]
    patterns = [tuple(map(re.escape, words)) for words in whole]
    patterns += [
        ("du", "-s", "-k", rf"{code}(?:/base\.apk|/lib|/oat)?|/data/data/(?:{ours})"),
        ("find", code, "-type", "f"),
        (exists(fixed, "present", "absent"),),
        (exists(rf"{code}/(?:lib|oat)", "yes", "no"),),
    ]
    return tuple(("shell", *words) for words in patterns)


def free_bytes(row, device):
    """Available bytes from a data row of `df -k` for device, or None."""
    words = row.split()
    if (
        len(words) != 6
        or words[0] != device
        or not all(word.isdecimal() for word in words[1:4])
        or not re.fullmatch(r"\d+%", words[4])
        or not words[5].startswith("/")
    ):
        return None
    return int(words[3]) * 1024


def df_free_bytes(output, device):
    """Available bytes from a header and exactly one data row, or None."""
    lines = [line for line in output.splitlines() if line.strip()]
    if len(lines) != 2 or lines[0].split() != DF_HEADER:
        return None
    return free_bytes(lines[1], device)


def device_of_data(mounts):
    """The device mounted on /data according to /proc/mounts, or None."""
    rows = [line.split() for line in mounts.splitlines()]
    devices = [row[0] for row in rows if len(row) >= 4 and row[1] == "/data"]
    return devices[-1] if devices else None


def du_rows(output):
    """(bytes, path) for each line of `du -k`, or None if a line is not one."""
    rows = []
    for line in output.splitlines():
        if not line.strip():
            continue
        match = re.fullmatch(r"(\d+)\s+(/.*?)\s*", line)
        if not match:
            return None
        rows.append((int(match[1]) * 1024, match[2]))
    return rows


def apk_folder(output):
    """The folder of the only APK in the answer of `pm path`, or None."""
    lines = output.strip().splitlines()
    match = len(lines) == 1 and re.fullmatch(r"package:(/\S+)/base\.apk", lines[0])
    return match[1] if match else None


def total_time(answer):
    """TotalTime of a successful `am start -W`, or None."""
    lines = [line.strip() for line in answer.splitlines()]
    if "Status: ok" not in lines or "Error" in answer:
        return None
    for line in lines:
        key, _, value = line.partition(":")
        if key == "TotalTime" and value.strip().isdecimal():
            return int(value)
    return None


def ask(parse, *command, timeout=60):
    """Runs command on the device once and returns parse(its output).

    A failed command, or output that parse answers with None, raises with
    everything the device printed. Use this for commands that must run once.
    """
    name = " ".join(command)
    try:
        done = subprocess.run(
            smoke.command("shell", *command),
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as expired:
        raise smoke.SmokeFailure(
            f"{name}: no answer in {timeout} s, stdout {expired.stdout!r}, "
            f"stderr {expired.stderr!r}"
        )
    output = done.stdout.decode(errors="replace")
    if done.returncode == 0:
        value = parse(output)
        if value is not None:
            return value
    errors = done.stderr.decode(errors="replace")
    raise smoke.failure_type(done)(
        f"{name}: unexpected result, exit {done.returncode}, "
        f"stdout {output!r}, stderr {errors!r}"
    )


def ask_read(parse, *command, timeout=60):
    """ask() for one of probes(), which only read: smoke.ask_again(), with this
    file's MEASURE-RETRY label. With timeout=60 the worst case is under 15
    minutes. The verification bound is smoke's own on purpose: a shorter one would also cut
    the waits of later CI steps (smoke writes that to GITHUB_ENV when it gives
    up).
    """
    return smoke.ask_again(
        lambda _, *words: ask(parse, *words, timeout=timeout),
        ("shell", *command),
        label="MEASURE-RETRY",
        shown=" ".join(command),
        allowed=probes(),
        lost=smoke.Lost,
    )


def safe_changes():
    """What repeat_safe_change() may send; none of it is in probes()."""
    packages = sorted({package_of(flavor) for flavor in FLAVORS})
    changes = [("touch", STOP), ("sync",)]
    changes += [("am", "force-stop", package) for package in packages]
    return tuple(("shell", *words) for words in changes)


def repeat_safe_change(*command):
    """Runs one of safe_changes(): it changes the device, but is safe to run
    twice. Output does not matter. Sent again only after exit 255 with nothing on
    stdout or stderr.
    """
    if ("shell", *command) not in safe_changes():
        raise ValueError(f"not a change this script repeats: {command!r}")
    return smoke.ask_again(
        lambda _, *words: ask(lambda output: True, *words),
        ("shell", *command),
        label="MEASURE-RETRY",
        shown=" ".join(command),
        allowed=tuple(tuple(map(re.escape, words)) for words in safe_changes()),
    )


def is_there(path):
    """Whether path exists on the device; only a definite answer counts."""
    answers = {"present": True, "absent": False}
    return ask_read(
        lambda output: answers.get(output.strip()),
        f"if [ -e {path} ]; then echo present; else echo absent; fi",
    )


def remove_files(*paths):
    """`rm -f` of REMOTE_APK and STOP only; see above for a silent one. One
    that answered and ended with 255 fails at once."""
    if not paths or any(path not in (REMOTE_APK, STOP) for path in paths):
        raise ValueError(f"not a fixed path of this script: {paths!r}")

    def remove(targets):
        ask(lambda output: True, "rm", "-f", *targets)

    try:
        remove(paths)
        return
    except smoke.Silent as silent:
        first = silent
    smoke.verify_after(first)
    try:
        left = [path for path in paths if is_there(path)]
    except smoke.SmokeFailure as failure:
        raise smoke.SmokeFailure(f"{first}; then: {failure}")
    if left:
        # The probes took time: another device may be behind the serial now.
        # Outside the try blocks, as this failure already names first.
        smoke.verify_after(first)
        try:
            print(
                f"MEASURE-RETRY rm -f {' '.join(left)}: exit 255 and no output, "
                "still present, removing once more",
                flush=True,
            )
            try:
                remove(left)
            except smoke.Silent as silent:
                smoke.verify_after(silent)
            left = [path for path in left if is_there(path)]
        except smoke.SmokeFailure as failure:
            raise smoke.SmokeFailure(f"{first}; then: {failure}")
    if left:
        raise smoke.SmokeFailure(
            f"{first}; still present after a second rm -f: {' '.join(left)}"
        )
    print(
        f"MEASURE-RETRY rm -f {' '.join(paths)}: exit 255 and no output, "
        "checked: absent",
        flush=True,
    )


def attempt(problems, what, action, *args, **kwargs):
    """action's result; if it fails, notes and prints why and returns None."""
    try:
        return action(*args, **kwargs)
    except (smoke.SmokeFailure, subprocess.TimeoutExpired, OSError) as failure:
        problems.append(f"{what}: {failure}")
        # At once, in case the CI step is cut off before the summary.
        print(f"FAILED: {what}: {failure}", file=sys.stderr, flush=True)
        return None


def du(path):
    def parse(output):
        rows = du_rows(output)
        if rows and len(rows) == 1 and rows[0][1] == path:
            return rows[0][0]
        return None

    return ask_read(parse, "du", "-s", "-k", path)


def du_if_there(path):
    answers = {"yes": True, "no": False}
    there = ask_read(
        lambda output: answers.get(output.strip()),
        f"if [ -e {path} ]; then echo yes; else echo no; fi",
    )
    return du(path) if there else 0


def dalvik_cache_bytes(package):
    def parse(output):
        rows = du_rows(output)
        if rows is None or any(
            not path.startswith("/data/dalvik-cache/") for _, path in rows
        ):
            return None
        return sum(size for size, _ in rows)

    return ask_read(
        parse, f"find /data/dalvik-cache -name '*{package}*' -exec du -k {{}} \\;"
    )


def unpacked_libraries(code):
    """How many .so files there are under code, the app's code folder.

    All files are listed, and base.apk must be among them, so that an empty or
    partial answer cannot pass for "no libraries".
    """

    def parse(output):
        paths = [line for line in output.splitlines() if line.strip()]
        if f"{code}/base.apk" not in paths or any(
            not path.startswith(f"{code}/") for path in paths
        ):
            return None
        return sum(path.endswith(".so") for path in paths)

    return ask_read(parse, "find", code, "-type", "f")


def read_free(device):
    if device is None:
        raise smoke.SmokeFailure("the device of /data is unknown, see above")
    repeat_safe_change("sync")
    return ask_read(lambda output: df_free_bytes(output, device), "df", "-k", "/data")


def settle(device, first):
    """(free bytes, whether they were stable, seconds waited)."""
    seen = [first]
    start = time.monotonic()
    while True:
        last = seen[-STABLE_READS:]
        stable = len(last) == STABLE_READS and max(last) - min(last) <= STABLE_BYTES
        waited = time.monotonic() - start
        if stable or waited >= SETTLE_LIMIT:
            return seen[-1], stable, round(waited, 1)
        time.sleep(1)
        seen.append(read_free(device))


def leftovers(output, code):
    """(bytes, path) of /data/app other than code, or None if unreadable.

    code must be in the listing, so that an unreadable /data/app cannot pass for
    an empty one.
    """
    rows = du_rows("\n".join(x for x in output.splitlines() if x[:1].isdigit()))
    if code is None or rows is None or code not in [path for _, path in rows]:
        return None
    return [(size, path) for size, path in rows if path != code]


def held_files(output):
    """The deleted files that are open or mapped, or None if unreadable."""
    lines = output.splitlines()
    if not {"FD-OK", "MAPS-OK", "END"} <= set(lines):
        return None
    names = {}
    for line in lines:
        if line.startswith("N "):
            pid, _, command = line[2:].partition(" ")
            names[pid] = command.split("\0")[0].strip()
    found = {}
    for line in lines:
        if line[:2] not in ("F ", "M "):
            continue
        match = re.fullmatch(r"([FM]) (\d+) (\d+|\?) (\d+|\?) (/.+) \(deleted\)", line)
        if not match:
            return None
        how, pid, inode, size, path = match.groups()
        entry = {
            "process": names.get(pid) or "unknown",
            "pid": int(pid),
            "how": "open" if how == "F" else "mapped",
            "inode": None if inode == "?" else int(inode),
            "bytes": None if size == "?" else int(size),
            "path": path,
        }
        # One line per process, file and way of holding it.
        found[pid, inode, path, how] = entry
    return list(found.values())


def held_bytes(held):
    """The length of the held files, each inode once, or None if unknown."""
    if held is None or any(entry["inode"] is None for entry in held):
        return None
    sizes_of = {}
    for entry in held:
        if entry["bytes"] is not None:
            sizes_of[entry["inode"]] = entry["bytes"]
    if any(entry["inode"] not in sizes_of for entry in held):
        return None
    return sum(sizes_of.values())


def list_preexisting():
    """Prints what is in /data/app now and returns the paths that are not ours.

    None, so that everything gets listed later, if it cannot be read.
    """

    def parse(output):
        lines = output.strip().splitlines()
        return du_rows("\n".join(lines[:-1])) if lines[-1:] == ["END"] else None

    label = "MEASURE-DIAG before the first install"
    try:
        rows = ask_read(parse, f"ls {APPS} >/dev/null && {{ {ENTRIES}\necho END; }}")
    except (smoke.SmokeFailure, OSError) as failure:
        print(f"{label}: /data/app is unknown: {failure}", flush=True)
        return None
    for size, path in rows:
        print(f"{label}: in /data/app: {size} {path}", flush=True)
    print(f"{label}: {len(rows)} entries in /data/app", flush=True)
    return {p for _, p in rows if not p.rsplit("/", 1)[-1].startswith(OUR_APPS)}


def released(before, after):
    """The deleted files held before and by no process any more, or None.

    None also if either lookup is unknown, or if they are known to be too small
    to matter.
    """
    if before is None or after is None:
        return None
    still = {(e["inode"], e["path"]) for e in after}
    gone = [e for e in before if (e["inode"], e["path"]) not in still]
    size = held_bytes(gone)
    if not gone or (size is not None and size <= STABLE_BYTES):
        return None
    return {"files": len({e["path"] for e in gone}), "bytes": size}


def look(package, label, quiet=False):
    """What is left in /data/app and held though deleted; never fails the run."""
    reasons = []

    def read(action):
        try:
            return action()
        except (smoke.SmokeFailure, subprocess.TimeoutExpired, OSError) as failure:
            reasons.append(str(failure))
            return None

    code = read(lambda: ask_read(apk_folder, "pm", "path", package))
    done = read(
        lambda: subprocess.run(
            smoke.command("shell", LOOK),
            capture_output=True,
            timeout=60,
            check=False,
        )
    )
    left = held = None
    partial = []
    if done is not None:
        output = done.stdout.decode(errors="replace")
        errors = [
            line
            for line in done.stderr.decode(errors="replace").splitlines()
            if line.strip() and not line.strip().endswith(GONE)
        ]
        # du only speaks of /data/app, the rest only of /proc.
        if not any(APPS in line and "/proc/" not in line for line in errors):
            left = leftovers(output, code)
        # A mapped file whose size cannot be read is still listed, as unknown.
        if not any("/proc/" in line and "/map_files/" not in line for line in errors):
            held = held_files(output)
        if held is None:
            # What was seen is still worth printing, without a total.
            partial = [x for x in output.splitlines() if x[:2] in ("F ", "M ")]
        if left is None or held is None:
            reasons.append(
                f"exit {done.returncode}, stderr {errors[:5]!r}, "
                f"stdout {output[-1000:]!r}"
            )
    what = "left in /data/app"
    if preexisting is not None:
        what = "new in /data/app"
        if left is not None:
            left = [(size, path) for size, path in left if path not in preexisting]
    lines = []
    if left is None:
        lines.append(f"{what}: unknown")
    else:
        lines += [f"{what}: {size} {path}" for size, path in left]
        lines.append(f"{what}: {len(left)} entries")
    if held is None:
        lines.append("deleted but open or mapped: unknown")
        lines += [f"seen in an incomplete lookup: {x}" for x in partial[:20]]
    else:
        for e in held:
            size = "unknown" if e["bytes"] is None else e["bytes"]
            lines.append(
                f"deleted but {e['how']}: {size} {e['path']} "
                f"by {e['process']} (pid {e['pid']}, inode {e['inode']})"
            )
        lines.append(f"deleted but open or mapped: {len(held)} holds")
    lines += [f"unknown because: {reason}" for reason in reasons]
    for line in [] if quiet else lines:
        print(f"MEASURE-DIAG {label}: {line}", flush=True)
    return {
        "left": left,
        "left_bytes": None if left is None else sum(size for size, _ in left),
        "held": held,
        "held_bytes": held_bytes(held),
    }


def wait_for_sample(sampler, samples_file):
    deadline = time.monotonic() + 30
    while not samples_file.stat().st_size:
        if time.monotonic() > deadline or sampler.poll() is not None:
            raise smoke.SmokeFailure(
                f"the free space sampler printed nothing, exit {sampler.poll()}"
            )
        time.sleep(0.1)


def read_samples(samples_file, device):
    """The free bytes of every sample; raises on any other line."""
    text = samples_file.read_text(errors="replace")
    lines = [line for line in text.splitlines() if line.strip()]
    seen = [free_bytes(line, device) for line in lines]
    bad = [line for line, free in zip(lines, seen) if free is None]
    if bad or not seen:
        raise smoke.SmokeFailure(
            f"{len(bad)} of {len(lines)} samples are not a df row of {device}, "
            f"first ones: {bad[:5]!r}"
        )
    return seen


def install(apk, out, device, package, problems, update=False):
    """Installs apk while sampling the free space of /data.

    Raises if the app did not get installed. A failed space measurement is only
    added to problems and leaves its numbers None.
    """
    name = "update" if update else "install"
    smoke.adb("push", str(apk), REMOTE_APK, timeout=120)
    remove_files(STOP)
    # What earlier installs left held: its release would distort "kept".
    held_before = look(package, f"{out.name} {name}, before", quiet=True).get("held")
    before = attempt(problems, f"{name}, free space before", read_free, device)
    samples_file = out / f"free-space-{name}.txt"
    with samples_file.open("wb") as samples_out:
        sampler = subprocess.Popen(
            smoke.command("shell", SAMPLER), stdout=samples_out
        )
        try:
            attempt(
                problems, f"{name}, sampler", wait_for_sample, sampler, samples_file
            )
            start = time.monotonic()
            ask(
                lambda output: True if "Success" in output.split() else None,
                "pm", "install", *(["-r"] if update else []), REMOTE_APK,
                timeout=300,
            )  # fmt: skip
            seconds = time.monotonic() - start
            # If it cannot be stopped, it is killed below.
            stop = (repeat_safe_change, "touch", STOP)
            if attempt(problems, f"{name}, sampler stop", *stop):
                attempt(problems, f"{name}, sampler end", sampler.wait, timeout=60)
        finally:
            if sampler.poll() is None:
                sampler.kill()
                sampler.wait()
    # This "right after" reading can come much later than the install ended: a
    # df without an answer is asked again only after the emulator is verified
    # again (ask_read), which can take minutes. So the delay is measured.
    asked = smoke.retries
    after = attempt(problems, f"{name}, free space after", read_free, device)
    after_seconds, late = None, False
    if after is not None:
        delay = time.monotonic() - start - seconds
        after_seconds = round(delay, 1)
        repeated = smoke.retries - asked
        late = repeated > 0 or delay > LATE_SECONDS
        if late:
            print(
                f"MEASURE-DIAG {out.name} {name}, right after: late: free space "
                f"was read {after_seconds} s after pm install ended, "
                f"{repeated} repeats",
                flush=True,
            )
    right_after = look(package, f"{out.name} {name}, right after")
    settled = stable = waited = None
    if after is not None:
        try:
            settled, stable, waited = settle(device, after)
        except (smoke.SmokeFailure, subprocess.TimeoutExpired, OSError) as failure:
            print(f"MEASURE-DIAG {out.name} {name}: settled unknown: {failure}")
    later = look(package, f"{out.name} {name}, settled")
    # Only now: the copy is in every free space reading above, so it cancels out.
    attempt(problems, f"{name}, cleanup", remove_files, REMOTE_APK, STOP)
    seen = attempt(problems, f"{name}, samples", read_samples, samples_file, device)
    complete = None not in (before, after, seen)
    kept = None if None in (before, after) else before - after
    kept_settled = None if None in (before, settled) else before - settled
    gone = {}
    for key, when, difference, found in (
        ("released_right_after", "right after", kept, right_after),
        ("released_settled", "settled", kept_settled, later),
    ):
        gone[key] = released(held_before, found.get("held"))
        if gone[key] and difference is not None:
            size = gone[key]["bytes"]
            size = "an unknown number of" if size is None else size
            print(
                f"MEASURE-DIAG {out.name} {name}, {when}: kept is distorted: "
                f"{gone[key]['files']} deleted files held since before this {name} "
                f"were released during it ({size} bytes came back), so the free "
                f"space difference of {difference} bytes is not what it keeps",
                flush=True,
            )
    return {
        **gone,
        "peak": before - min([*seen, after]) if complete else None,
        "kept": kept,
        "kept_settled": kept_settled,
        "stable": None if stable is None else "yes" if stable else "no",
        "settle_seconds": waited,
        "look_right_after": right_after,
        "look_settled": later,
        "samples": None if seen is None else len(seen),
        "seconds": round(seconds, 1),
        "after_seconds": after_seconds,
        "after_late": late,
    }


def total(*parts):
    return None if None in parts else sum(parts)


def sizes(package, problems, name):
    """Blocks in use; a part that could not be read, and its sums, are None."""
    code = attempt(
        problems, f"{name}, pm path", ask_read, apk_folder, "pm", "path", package
    )

    def part(what, action, argument):
        return attempt(problems, f"{name}, {what}", action, argument)

    cache = part("dalvik-cache", dalvik_cache_bytes, package)
    data = part("data", du, f"/data/data/{package}")
    apk = lib = so_files = oat = code_dir = None
    if code is not None:
        apk = part("base.apk", du, f"{code}/base.apk")
        lib = part("lib", du_if_there, f"{code}/lib")
        so_files = part("unpacked .so files", unpacked_libraries, code)
        oat = part("oat", du_if_there, f"{code}/oat")
        code_dir = part("code folder", du, code)
    return {
        "apk": apk,
        "lib": lib,
        "so_files": so_files,
        "oat": total(oat, cache),
        "code_dir": code_dir,
        "data": data,
        "installed": total(apk, lib),
        "all": total(code_dir, cache, data),
    }


def launch(phone, timeout=120):
    """One true cold start; returns its TotalTime."""
    phone.force_stop()
    phone.new_launch()
    time_ms = smoke.start_app(phone, "am start", total_time, timeout)
    print(
        f"MEASURE start {phone.out.name}: TotalTime {time_ms} ms, "
        f"{smoke.marks_text(phone.attempt.marks)}",
        flush=True,
    )
    return time_ms


def cold_start(phone):
    time_ms = launch(phone)
    phone.wait_for(HOME_LABEL)
    return time_ms


def cold_starts(phone, times, marks):
    """Five launches, then a pause after which the app must still be there."""
    for _ in range(5):
        times.append(cold_start(phone))
        marks.append(phone.attempt.marks)
    time.sleep(SETTLE_SECONDS)
    phone.check_alive()
    if not smoke.find_center(phone.dump(), HOME_LABEL):
        raise smoke.SmokeFailure(f"the home screen is gone after a pause: {phone.ui}")
    phone.screenshot(f"{phone.out.name}-home.png")


def start_once(phone):
    cold_start(phone)
    phone.check_alive()


def stress_line(label, found):
    slowest = found["slowest_ms"]
    return (
        f"MEASURE stress {label}: {found['starts']} of {STRESS_STARTS} extra cold "
        f"starts, {len(found['failed'])} failed, slowest ok TotalTime "
        f"{'none' if slowest is None else f'{slowest} ms'}"
    )


def stress(phone, result, problems):
    """Many cold starts of the installed app, without looking at its screen."""
    found = result["stress"] = {"starts": 0, "slowest_ms": None, "failed": []}
    began = time.monotonic()
    while (
        found["starts"] < STRESS_STARTS
        and len(found["failed"]) < STRESS_FAILURES
        and time.monotonic() - began < STRESS_SECONDS
    ):
        found["starts"] += 1
        what = f"stress start {found['starts']}"
        before = len(problems)
        time_ms = attempt(problems, what, launch, phone, timeout=30)
        if time_ms is not None:
            found["slowest_ms"] = max(time_ms, found["slowest_ms"] or 0)
            attempt(problems, what, phone.check_alive)
        found["failed"] += problems[before:]
    print(stress_line(phone.out.name, found), flush=True)


def measure(phone, apk, out, device, result, problems, stressed=False):
    """One APK on a clean phone, filling result as far as it gets."""
    result["download"] = apk.stat().st_size
    result["install"] = attempt(
        problems, "install", install, apk, out, device, phone.package, problems
    )
    if result["install"] is None:
        return
    times = result["cold_start_ms"] = []
    marks = result["cold_start_marks_ms"] = []
    attempt(problems, "cold start", cold_starts, phone, times, marks)
    if len(times) == 5:
        result["cold_start_median_ms"] = statistics.median(times)
    else:
        phone.screenshot("failure.png")
    stop = (repeat_safe_change, "am", "force-stop", phone.package)
    attempt(problems, "force stop", *stop)
    result["size"] = sizes(phone.package, problems, "size")
    result["update"] = attempt(
        problems,
        "update",
        install,
        apk,
        out,
        device,
        phone.package,
        problems,
        update=True,
    )
    if result["update"] is None:
        return
    attempt(problems, "start after update", start_once, phone)
    result["size_after_update"] = sizes(phone.package, problems, "size after update")
    # Last, so that it cannot change any number above.
    if stressed:
        stress(phone, result, problems)


def problems_of(variant, result):
    problems = []
    for name in ("size", "size_after_update"):
        # A missing number is already reported as a failed step.
        size = result.get(name)
        if not size:
            continue
        # Shows that the two builds really differ as intended.
        files = size["so_files"]
        if files is not None and (variant == "compressed") != (files > 0):
            problems.append(f"{name}: {files} unpacked .so files")
        limit = check_apk_native.INSTALLED_LIMIT
        installed = size["installed"]
        if variant == "compressed" and installed is not None and installed > limit:
            problems.append(f"{name}: installed {installed} is over {limit}")
    return problems


def run_variant(flavor, variant, apk, out, device):
    """Returns (result, problems). Always leaves the app uninstalled."""
    out.mkdir(parents=True, exist_ok=True)
    package = package_of(flavor)
    phone = smoke.Phone(out, package)
    result, problems, logcat = {}, [], None
    try:
        smoke.shell("pm", "uninstall", package, check=False)
        smoke.adb("logcat", "-c", check=False)
        with phone.log.open("wb") as log:
            logcat = subprocess.Popen(
                smoke.command("logcat", "-v", "threadtime"), stdout=log
            )
        stressed = (flavor, variant) == STRESS_APK
        measure(phone, apk, out, device, result, problems, stressed)
    except (smoke.SmokeFailure, subprocess.TimeoutExpired, OSError) as failure:
        problems.append(str(failure))
    finally:
        # attempt(): without a verified emulator these raise, and the problems
        # collected so far and the logcat process must not be lost to that.
        if problems:
            found = attempt(problems, "diagnostics", smoke.diagnostics, phone)
            print(found or "", file=sys.stderr)
        if logcat:
            time.sleep(2)
            logcat.terminate()
            logcat.wait(timeout=30)
        crashes = smoke.crash_lines(phone.read_log(), phone.pids, package)
        if crashes:
            problems.append("crash in the log:\n" + "\n".join(crashes[:40]))
        attempt(
            problems, "uninstall", smoke.shell, "pm", "uninstall", package, check=False
        )
    return result, problems + problems_of(variant, result)


def space_rows(step):
    """Table rows for the free space around an install or update."""

    def diag(key):
        # A diagnostic that could not be read is "unknown", not "failed".
        def value(result):
            found = result[step]
            for part in key:
                found = found[part]
            return "unknown" if found is None else found

        return value

    def kept(key, when, unread):
        def value(result):
            if (result[step] or {}).get(f"released_{when}"):
                return "distorted"
            found = result[step][key]
            if found is None:
                return unread
            late = when == "right_after" and result[step]["after_late"]
            return "late" if late else found

        return value

    def read_after(result):
        found = result[step]["after_seconds"]
        return f"{found} late" if result[step]["after_late"] else found

    return (
        (f"{step}: peak use, at least", lambda r: r[step]["peak"]),
        (f"{step}: kept, right after", kept("kept", "right_after", None)),
        (f"{step}: kept, settled", kept("kept_settled", "settled", "unknown")),
        (f"{step}: settled, stable", diag(["stable"])),
        (f"{step}: settle seconds", diag(["settle_seconds"])),
        (f"{step}: new left, right after", diag(["look_right_after", "left_bytes"])),
        (f"{step}: new left, settled", diag(["look_settled", "left_bytes"])),
        (f"{step}: deleted but open, first", diag(["look_right_after", "held_bytes"])),
        (f"{step}: deleted but open, later", diag(["look_settled", "held_bytes"])),
        (f"{step}: samples", lambda r: r[step]["samples"]),
        (f"{step}: seconds", lambda r: r[step]["seconds"]),
        (f"{step}: read after, seconds", read_after),
    )


ROWS = (
    ("download (APK file)", lambda r: r["download"]),
    ("installed: base.apk", lambda r: r["size"]["apk"]),
    ("installed: lib folder", lambda r: r["size"]["lib"]),
    ("installed: .so files (count)", lambda r: r["size"]["so_files"]),
    ("installed: APK + libs", lambda r: r["size"]["installed"]),
    ("installed: compiled code", lambda r: r["size"]["oat"]),
    ("installed: app data", lambda r: r["size"]["data"]),
    ("installed: all", lambda r: r["size"]["all"]),
    ("installed: all, after update", lambda r: r["size_after_update"]["all"]),
    *space_rows("install"),
    *space_rows("update"),
    ("cold start median, ms", lambda r: r["cold_start_median_ms"]),
)


def cell(result, value):
    try:
        found = value(result)
    except (KeyError, TypeError):  # The step that fills it failed.
        found = None
    return "failed" if found is None else found


def table(api, results):
    lines = [f"MEASURE API {api}, x86_64 emulator, bytes unless said otherwise"]
    for flavor, by_variant in results.items():
        head = "".join(f"{v:>14}" for v in VARIANTS)
        lines.append(f"MEASURE {flavor:<36}{head}")
        for title, value in ROWS:
            cells = "".join(f"{cell(by_variant.get(v), value):>14}" for v in VARIANTS)
            lines.append(f"MEASURE   {title:<34}{cells}")
        for v in VARIANTS:
            times = (by_variant.get(v) or {}).get("cold_start_ms")
            if times:
                lines.append(f"MEASURE   cold starts, {v}: {times}")
            marks = (by_variant.get(v) or {}).get("cold_start_marks_ms")
            for step in smoke.NEEDED_MARKS if marks else ():
                found = [start[step] for start in marks]
                lines.append(f"MEASURE   STARTUP {step} since main, {v}: {found}")
            found = (by_variant.get(v) or {}).get("stress")
            if found:
                lines.append(stress_line(f"{flavor}-{v}", found))
    if any("distorted" in line.split() for line in lines):
        lines.append(
            "MEASURE distorted: files held since earlier installs were released "
            "meanwhile, see the MEASURE-DIAG lines"
        )
    lines.append(f"MEASURE read-only probes asked again: {smoke.retries}")
    return "\n".join(lines)


def prepare(problems):
    """Root shell, API level and the device of /data. Each may fail alone."""

    def root():
        print(smoke.become_root(), flush=True)

    def api_level(output):
        return output.strip() if output.strip().isdecimal() else None

    def data_device():
        def show(output):
            print(f"df -k /data:\n{output}", flush=True)
            return output

        attempt(problems, "df", ask_read, show, "df", "-k", "/data")
        device = ask_read(device_of_data, "cat", "/proc/mounts")
        print(f"Device of /data in /proc/mounts: {device}", flush=True)
        return device

    attempt(problems, "root shell", root)
    api = attempt(
        problems, "API level", ask_read, api_level, "getprop", "ro.build.version.sdk"
    )
    return api or "?", attempt(problems, "device of /data", data_device)


def main():
    global preexisting
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compressed", required=True, type=pathlib.Path)
    parser.add_argument("--baseline", required=True, type=pathlib.Path)
    parser.add_argument("--out", required=True, type=pathlib.Path)
    parser.add_argument("--serial", help="emulator-PORT, default: ANDROID_SERIAL")
    args = parser.parse_args()
    try:
        smoke.use_emulator(args.serial)
    except smoke.NotVerified as stopped:
        print(f"FAILED: {stopped}", file=sys.stderr)
        return 1
    preexisting, smoke.retries = None, 0
    smoke.unanswered.clear()
    args.out.mkdir(parents=True, exist_ok=True)
    folders = {"baseline": args.baseline, "compressed": args.compressed}
    results, problems, api = {}, [], "?"
    try:
        smoke.Phone(args.out).wait_for_boot()
        api, device = prepare(problems)
        preexisting = list_preexisting()
        for flavor in FLAVORS:
            results[flavor] = {}
            for variant in VARIANTS:
                print(f"=== {flavor}, {variant} ===", flush=True)
                apk = folders[variant] / f"app-x86_64-{flavor}-release.apk"
                if not apk.is_file():
                    problems.append(f"{flavor} {variant}: no APK at {apk}")
                    continue
                result, found = run_variant(
                    flavor, variant, apk, args.out / f"{flavor}-{variant}", device
                )
                results[flavor][variant] = result
                problems += [f"{flavor} {variant}: {p}" for p in found]
    except smoke.SmokeFailure as failure:
        problems.append(str(failure))
    problems[:0] = smoke.unanswered
    (args.out / "results.json").write_text(json.dumps(results, indent=2) + "\n")
    # First, so that they are seen even if the table cannot be printed.
    for problem in problems:
        print(f"FAILED: {problem}", file=sys.stderr, flush=True)
    print(table(api, results))
    print(
        f"MEASURE installed limit (APK + libs, compressed): "
        f"{check_apk_native.INSTALLED_LIMIT}"
    )
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
