#!/usr/bin/env python3
"""Measures install size, install space and cold start of x86_64 APKs.

Usage: measure_install.py --compressed DIR --baseline DIR --out DIR

Each DIR holds app-x86_64-<flavor>-release.apk for every flavor: the APKs as
shipped, and the same commit built with uncompressed libraries. Needs a running
emulator whose image allows `adb root` (the "default" and "google_apis" images).

For each APK, on a phone without the app: install, five cold starts, check that
the home screen is usable and the process stays alive, read the sizes, install
the same APK again as an update, start it once more, uninstall.

Sizes are blocks in use on the device (`du`, as root), not sums of ZIP entries.
"installed" is base.apk plus the lib folder; "all" adds compiled code and app
data. Directory blocks count in these sizes, so an app with no unpacked library
still has a lib folder of a few KiB. Whether libraries are unpacked is therefore
decided by counting the .so files in the app's code folder, not from a size. Peak use is the free space of /data before `pm install` minus the
least free space seen during it. The APK to install is copied to the device
before, so a phone also needs room for the download itself. The samples are
taken one after another with a short pause, so a brief peak can be missed, and
anything else writing to /data is counted too. `df -k /data` may name a bind
mount of /data instead, so its row is matched by the device that /proc/mounts
gives for /data, not by the mount point.

Cold start is the TotalTime of `am start -W` after a force stop: an emulator
number, only good for comparing the two variants in one run.

Fails on a broken app, unexpected device output or an installed size over the
limit, never on the times. A failed step is reported at once with what the device
printed, and the steps that do not depend on it still run.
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
DF_HEADER = "Filesystem 1K-blocks Used Available Use% Mounted on".split()


def package_of(flavor):
    # bazaar and myket share one application id.
    return smoke.PACKAGE if flavor == "mock" else "ir.gameone.game_app"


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
    """Runs command on the device and returns parse(its output).

    A failed command, or output that parse answers with None, raises with
    everything the device printed.
    """
    name = " ".join(command)
    try:
        done = subprocess.run(
            ["adb", "shell", *command],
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
    raise smoke.SmokeFailure(
        f"{name}: unexpected result, exit {done.returncode}, "
        f"stdout {output!r}, stderr {errors!r}"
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

    return ask(parse, "du", "-s", "-k", path)


def du_if_there(path):
    answers = {"yes": True, "no": False}
    there = ask(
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

    return ask(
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

    return ask(parse, "find", code, "-type", "f")


def read_free(device):
    if device is None:
        raise smoke.SmokeFailure("the device of /data is unknown, see above")
    smoke.shell("sync")
    return ask(lambda output: df_free_bytes(output, device), "df", "-k", "/data")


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


def install(apk, out, device, problems, update=False):
    """Installs apk while sampling the free space of /data.

    Raises if the app did not get installed. A failed space measurement is only
    added to problems and leaves its numbers None.
    """
    name = "update" if update else "install"
    smoke.adb("push", str(apk), REMOTE_APK, timeout=120)
    smoke.shell("rm", "-f", STOP)
    before = attempt(problems, f"{name}, free space before", read_free, device)
    samples_file = out / f"free-space-{name}.txt"
    with samples_file.open("wb") as samples_out:
        sampler = subprocess.Popen(["adb", "shell", SAMPLER], stdout=samples_out)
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
            smoke.shell("touch", STOP)
            attempt(problems, f"{name}, sampler end", sampler.wait, timeout=60)
        finally:
            if sampler.poll() is None:
                sampler.kill()
                sampler.wait()
    after = attempt(problems, f"{name}, free space after", read_free, device)
    smoke.shell("rm", "-f", REMOTE_APK, STOP)
    seen = attempt(problems, f"{name}, samples", read_samples, samples_file, device)
    complete = None not in (before, after, seen)
    return {
        "peak": before - min([*seen, after]) if complete else None,
        "kept": None if None in (before, after) else before - after,
        "samples": None if seen is None else len(seen),
        "seconds": round(seconds, 1),
    }


def total(*parts):
    return None if None in parts else sum(parts)


def sizes(package, problems, name):
    """Blocks in use; a part that could not be read, and its sums, are None."""
    code = attempt(problems, f"{name}, pm path", ask, apk_folder, "pm", "path", package)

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


def cold_start(phone):
    smoke.shell("am", "force-stop", phone.package)
    phone.new_launch()
    time_ms = ask(
        total_time,
        "am", "start", "-W",
        "-a", "android.intent.action.MAIN",
        "-c", "android.intent.category.LAUNCHER",
        "-n", f"{phone.package}/{smoke.ACTIVITY_CLASS}",
        timeout=120,
    )  # fmt: skip
    phone.wait_for(HOME_LABEL)
    return time_ms


def cold_starts(phone, times):
    """Five launches, then a pause after which the app must still be there."""
    for _ in range(5):
        times.append(cold_start(phone))
    time.sleep(SETTLE_SECONDS)
    phone.check_alive()
    if not smoke.find_center(phone.dump(), HOME_LABEL):
        raise smoke.SmokeFailure(f"the home screen is gone after a pause: {phone.ui}")
    phone.screenshot(f"{phone.out.name}-home.png")


def start_once(phone):
    cold_start(phone)
    phone.check_alive()


def measure(phone, apk, out, device, result, problems):
    """One APK on a clean phone, filling result as far as it gets."""
    result["download"] = apk.stat().st_size
    result["install"] = attempt(
        problems, "install", install, apk, out, device, problems
    )
    if result["install"] is None:
        return
    times = result["cold_start_ms"] = []
    attempt(problems, "cold start", cold_starts, phone, times)
    if len(times) == 5:
        result["cold_start_median_ms"] = statistics.median(times)
    else:
        phone.screenshot("failure.png")
    attempt(problems, "force stop", smoke.shell, "am", "force-stop", phone.package)
    result["size"] = sizes(phone.package, problems, "size")
    result["update"] = attempt(
        problems, "update", install, apk, out, device, problems, update=True
    )
    if result["update"] is None:
        return
    attempt(problems, "start after update", start_once, phone)
    result["size_after_update"] = sizes(phone.package, problems, "size after update")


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
            logcat = subprocess.Popen(["adb", "logcat", "-v", "threadtime"], stdout=log)
        measure(phone, apk, out, device, result, problems)
    except (smoke.SmokeFailure, subprocess.TimeoutExpired, OSError) as failure:
        problems.append(str(failure))
    finally:
        if problems:
            print(smoke.diagnostics(phone), file=sys.stderr)
        if logcat:
            time.sleep(2)
            logcat.terminate()
            logcat.wait(timeout=30)
        crashes = smoke.crash_lines(phone.read_log(), phone.pids, package)
        if crashes:
            problems.append("crash in the log:\n" + "\n".join(crashes[:40]))
        smoke.shell("pm", "uninstall", package, check=False)
    return result, problems + problems_of(variant, result)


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
    ("install: peak use", lambda r: r["install"]["peak"]),
    ("install: kept", lambda r: r["install"]["kept"]),
    ("install: samples", lambda r: r["install"]["samples"]),
    ("install: seconds", lambda r: r["install"]["seconds"]),
    ("update: peak use", lambda r: r["update"]["peak"]),
    ("update: kept", lambda r: r["update"]["kept"]),
    ("update: samples", lambda r: r["update"]["samples"]),
    ("update: seconds", lambda r: r["update"]["seconds"]),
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
        lines.append(f"MEASURE {flavor:<30}{head}")
        for title, value in ROWS:
            cells = "".join(f"{cell(by_variant.get(v), value):>14}" for v in VARIANTS)
            lines.append(f"MEASURE   {title:<28}{cells}")
        for v in VARIANTS:
            times = (by_variant.get(v) or {}).get("cold_start_ms")
            if times:
                lines.append(f"MEASURE   cold starts, {v}: {times}")
    return "\n".join(lines)


def prepare(problems):
    """Root shell, API level and the device of /data. Each may fail alone."""

    def root():
        print(smoke.adb("root").decode(errors="replace").strip(), flush=True)
        time.sleep(5)  # adbd restarts; do not talk to the one that is leaving.
        smoke.adb("wait-for-device", timeout=60)
        ask(lambda output: True if output.strip() == "0" else None, "id", "-u")

    def api_level(output):
        return output.strip() if output.strip().isdecimal() else None

    def data_device():
        def show(output):
            print(f"df -k /data:\n{output}", flush=True)
            return output

        attempt(problems, "df", ask, show, "df", "-k", "/data")
        device = ask(device_of_data, "cat", "/proc/mounts")
        print(f"Device of /data in /proc/mounts: {device}", flush=True)
        return device

    attempt(problems, "root shell", root)
    api = attempt(
        problems, "API level", ask, api_level, "getprop", "ro.build.version.sdk"
    )
    return api or "?", attempt(problems, "device of /data", data_device)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compressed", required=True, type=pathlib.Path)
    parser.add_argument("--baseline", required=True, type=pathlib.Path)
    parser.add_argument("--out", required=True, type=pathlib.Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    folders = {"baseline": args.baseline, "compressed": args.compressed}
    results, problems, api = {}, [], "?"
    try:
        smoke.Phone(args.out).wait_for_boot()
        api, device = prepare(problems)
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
    (args.out / "results.json").write_text(json.dumps(results, indent=2) + "\n")
    print(table(api, results))
    print(
        f"MEASURE installed limit (APK + libs, compressed): "
        f"{check_apk_native.INSTALLED_LIMIT}"
    )
    for problem in problems:
        print(f"FAILED: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
