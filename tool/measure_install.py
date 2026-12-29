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
"installed" is base.apk plus the unpacked libraries; "all" adds compiled code
and app data. Peak use is the free space of /data before `pm install` minus the
least free space seen during it. The APK to install is copied to the device
before, so a phone also needs room for the download itself. The samples are
taken one after another with a short pause, so a brief peak can be missed, and
anything else writing to /data is counted too.

Cold start is the TotalTime of `am start -W` after a force stop: an emulator
number, only good for comparing the two variants in one run.

Fails on a broken app or an installed size over the limit, never on the times.
The results are printed at the end and written to DIR/results.json.
"""

import argparse
import json
import pathlib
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


def package_of(flavor):
    # bazaar and myket share one application id.
    return smoke.PACKAGE if flavor == "mock" else "ir.gameone.game_app"


def free_bytes(df_line):
    """Available bytes from a line of `df -k`, or None."""
    words = df_line.split()
    if len(words) < 6 or words[-1] != "/data" or not words[-3].isdigit():
        return None
    return int(words[-3]) * 1024


def du_bytes(output):
    """Bytes from the output of `du -k`, one or more lines."""
    return sum(int(line.split()[0]) for line in output.splitlines() if line) * 1024


def total_time(answer):
    for line in answer.splitlines():
        key, _, value = line.partition(":")
        if key.strip() == "TotalTime" and value.strip().isdigit():
            return int(value)
    raise smoke.SmokeFailure(f"no TotalTime in: {answer}")


def du(path):
    return du_bytes(smoke.shell("du", "-s", "-k", path, timeout=60))


def du_if_there(path):
    there = smoke.shell(f"[ -e {path} ] && echo yes", check=False) == "yes"
    return du(path) if there else 0


def read_free():
    smoke.shell("sync")
    output = smoke.shell("df", "-k", "/data")
    free = free_bytes(output.splitlines()[-1])
    if free is None:
        raise smoke.SmokeFailure(f"cannot read free space: {output}")
    return free


def install(apk, out, update=False):
    """Installs apk while sampling the free space of /data."""
    smoke.adb("push", str(apk), REMOTE_APK, timeout=120)
    smoke.shell("rm", "-f", STOP)
    before = read_free()
    samples_file = out / "free-space.txt"
    with samples_file.open("wb") as samples_out:
        sampler = subprocess.Popen(["adb", "shell", SAMPLER], stdout=samples_out)
        try:
            deadline = time.monotonic() + 30
            while not samples_file.stat().st_size:
                if time.monotonic() > deadline or sampler.poll() is not None:
                    raise smoke.SmokeFailure("the free space sampler did not start")
                time.sleep(0.1)
            start = time.monotonic()
            args = ["pm", "install", *(["-r"] if update else []), REMOTE_APK]
            answer = smoke.shell(*args, timeout=300)
            seconds = time.monotonic() - start
            smoke.shell("touch", STOP)
            sampler.wait(timeout=60)
        finally:
            if sampler.poll() is None:
                sampler.kill()
                sampler.wait()
    if "Success" not in answer:
        raise smoke.SmokeFailure(f"install failed: {answer}")
    after = read_free()
    smoke.shell("rm", "-f", REMOTE_APK, STOP)
    lines = samples_file.read_text(errors="replace").splitlines()
    seen = [free for free in map(free_bytes, lines) if free is not None]
    return {
        "peak": before - min([*seen, after]),
        "kept": before - after,
        "samples": len(seen),
        "seconds": round(seconds, 1),
    }


def sizes(package):
    paths = smoke.shell("pm", "path", package).splitlines()
    if len(paths) != 1 or not paths[0].endswith("/base.apk"):
        raise smoke.SmokeFailure(f"unexpected pm path: {paths}")
    code = paths[0].removeprefix("package:").removesuffix("/base.apk")
    cache = smoke.shell(
        f"find /data/dalvik-cache -name '*{package}*' -exec du -k {{}} \\;",
        check=False,
    )
    result = {
        "apk": du(f"{code}/base.apk"),
        "lib": du_if_there(f"{code}/lib"),
        "oat": du_if_there(f"{code}/oat") + du_bytes(cache),
        "code_dir": du(code),
        "data": du(f"/data/data/{package}"),
    }
    result["installed"] = result["apk"] + result["lib"]
    result["all"] = result["code_dir"] + du_bytes(cache) + result["data"]
    return result


def cold_start(phone):
    smoke.shell("am", "force-stop", phone.package)
    phone.new_launch()
    answer = smoke.shell(
        "am", "start", "-W",
        "-a", "android.intent.action.MAIN",
        "-c", "android.intent.category.LAUNCHER",
        "-n", f"{phone.package}/{smoke.ACTIVITY_CLASS}",
        timeout=120,
    )  # fmt: skip
    if "Status: ok" not in answer or "Error" in answer:
        raise smoke.SmokeFailure(f"launch failed: {answer}")
    phone.wait_for(HOME_LABEL)
    return total_time(answer)


def measure(phone, apk, out):
    """One APK from a clean phone to uninstall."""
    result = {"download": apk.stat().st_size}
    result["install"] = install(apk, out)
    times = [cold_start(phone) for _ in range(5)]
    result["cold_start_ms"] = times
    result["cold_start_median_ms"] = statistics.median(times)
    time.sleep(SETTLE_SECONDS)
    phone.check_alive()
    if not smoke.find_center(phone.dump(), HOME_LABEL):
        raise smoke.SmokeFailure("the home screen is gone after a pause")
    phone.screenshot(f"{out.name}-home.png")
    smoke.shell("am", "force-stop", phone.package)
    result["size"] = sizes(phone.package)
    result["update"] = install(apk, out, update=True)
    cold_start(phone)
    phone.check_alive()
    result["size_after_update"] = sizes(phone.package)
    return result


def problems_of(variant, result):
    problems = []
    for name in ("size", "size_after_update"):
        size = result[name]
        # Shows that the two builds really differ as intended.
        if (variant == "compressed") != (size["lib"] > 0):
            problems.append(f"{name}: unpacked libraries take {size['lib']} bytes")
        limit = check_apk_native.INSTALLED_LIMIT
        if variant == "compressed" and size["installed"] > limit:
            problems.append(f"{name}: installed {size['installed']} is over {limit}")
    return problems


def run_variant(flavor, variant, apk, out):
    """Returns (result or None, problems). Always leaves the app uninstalled."""
    out.mkdir(parents=True, exist_ok=True)
    package = package_of(flavor)
    phone = smoke.Phone(out, package)
    result, problems, logcat = None, [], None
    try:
        smoke.shell("pm", "uninstall", package, check=False)
        smoke.adb("logcat", "-c", check=False)
        with phone.log.open("wb") as log:
            logcat = subprocess.Popen(["adb", "logcat", "-v", "threadtime"], stdout=log)
        result = measure(phone, apk, out)
        problems += problems_of(variant, result)
    except (smoke.SmokeFailure, subprocess.TimeoutExpired) as failure:
        problems.append(str(failure))
        phone.screenshot("failure.png")
        print(smoke.diagnostics(phone), file=sys.stderr)
    finally:
        if logcat:
            time.sleep(2)
            logcat.terminate()
            logcat.wait(timeout=30)
        crashes = smoke.crash_lines(phone.read_log(), phone.pids, package)
        if crashes:
            problems.append("crash in the log:\n" + "\n".join(crashes[:40]))
        smoke.shell("pm", "uninstall", package, check=False)
    return result, problems


ROWS = (
    ("download (APK file)", lambda r: r["download"]),
    ("installed: base.apk", lambda r: r["size"]["apk"]),
    ("installed: unpacked libs", lambda r: r["size"]["lib"]),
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


def table(api, results):
    lines = [f"MEASURE API {api}, x86_64 emulator, bytes unless said otherwise"]
    for flavor, by_variant in results.items():
        head = "".join(f"{v:>14}" for v in VARIANTS)
        lines.append(f"MEASURE {flavor:<30}{head}")
        for title, value in ROWS:
            cells = "".join(
                f"{value(by_variant[v]) if by_variant.get(v) else 'failed':>14}"
                for v in VARIANTS
            )
            lines.append(f"MEASURE   {title:<28}{cells}")
        for v in VARIANTS:
            if by_variant.get(v):
                lines.append(
                    f"MEASURE   cold starts, {v}: {by_variant[v]['cold_start_ms']}"
                )
    return "\n".join(lines)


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
        smoke.adb("root")
        time.sleep(5)  # adbd restarts; do not talk to the one that is leaving.
        smoke.adb("wait-for-device", timeout=60)
        if smoke.shell("id", "-u") != "0":
            raise smoke.SmokeFailure("this system image gives no root shell")
        api = smoke.shell("getprop", "ro.build.version.sdk")
        for flavor in FLAVORS:
            results[flavor] = {}
            for variant in VARIANTS:
                print(f"=== {flavor}, {variant} ===", flush=True)
                apk = folders[variant] / f"app-x86_64-{flavor}-release.apk"
                if not apk.is_file():
                    problems.append(f"{flavor} {variant}: no APK at {apk}")
                    continue
                result, found = run_variant(
                    flavor, variant, apk, args.out / f"{flavor}-{variant}"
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
