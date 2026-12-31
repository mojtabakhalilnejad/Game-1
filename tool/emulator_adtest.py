#!/usr/bin/env python3
"""The adtest APK on a running emulator: the ad SDK stays off until asked for.

Usage: emulator_adtest.py --apk APK --out DIR [--serial emulator-PORT]

It changes the device (install, input, root, network), so it only runs on an
emulator verified by emulator_smoke.use_emulator().

1. Installs, starts and waits. The SDK must not have started: no log line of
   the flavor's configure, no file of the SDK in the app's data and not one
   byte sent by the app.
2. With the network on, opens the consent sheet and presses decline, then
   opens it again and presses Back. Each time the app must say
   "AdResult: declined" and the SDK must still not have started.

3. Runs AdVideoProbeActivity, the regression test of the SDK's video view with
   a file that is not there, without an ad or the SDK configured: its error
   listener must run and nothing may crash. Below API 26 it first runs the same
   with the framework's own view, which must crash, or the test proves nothing.
4. With the network off, asks for the ad and accepts. The app must say
   "AdResult: unavailable" and live on. The configure line must now be there,
   which shows that the earlier steps looked for the right thing.
5. With the network on, asks once more and prints what happened, and whether
   the video played, failed or completed. A test ad may not be served where the
   emulator is, so no outcome fails the run; a crash does, as everywhere.

The network is turned on again at the end. The app's data may hold what the SDK
sent for; DIR gets screenshots and the log, not the data.
"""

import argparse
import pathlib
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

import emulator_smoke as smoke
from emulator_smoke import SmokeFailure

# Strings of app/lib/ui/strings.dart (checked by the test), and the form of the
# result line of app/lib/proof/ad_test_panel.dart.
AD_TEST = "آزمایش تبلیغ"
ACCEPT = "موافقم و تبلیغ را نشان بده"
DECLINE = "فعلاً نه"
RESULT = re.compile(r"AdResult: (\w+)")
# app/android/app/src/adtest/.../StoreAdsImpl.kt (checked by the test).
CONFIGURE_TAG, CONFIGURE_TEXT = "GameAds", "configuring the ad SDK"
AD_ACTIVITY = "com.adivery.sdk.networks.adivery.AdActivity"
IDLE_SECONDS = 30
# The first Android whose SurfaceView survives being removed inside
# surfaceCreated; below it the probe's control must crash.
SAFE_SURFACE_API = 26
# app/android/app/src/adtest/.../AdVideoProbeActivity.kt (checked by the test).
PROBE = "ir.gameone.game_app.AdVideoProbeActivity"
PROBE_WATCHED = "probe: watched view true"
PROBE_REPLACED = "probe: the error listener replaced the view"
# AdScreenWatch.kt and StoreAdsImpl.kt (checked by the test).
VIDEO_FAILED = "ad video: failed"
VIDEO_LINES = ("ad video:", "ad closed:")
CRASH = "IWindowSession"
PROBE_SECONDS = 60
VIDEO_SECONDS = 60
SETTLE_SECONDS = 5
# Longer than the 30 s the app waits for an ad to load.
RESULT_SECONDS = 90
NETWORK_SECONDS = 60
TRAFFIC = "/proc/net/xt_qtaguid/stats"


def configured(log):
    """Whether the flavor's configure line is in the log."""
    for line in log.splitlines():
        match = smoke.LOG_LINE.match(line)
        if match and match[3] == CONFIGURE_TAG and match[4].strip() == CONFIGURE_TEXT:
            return True
    return False


def ad_messages(log):
    """The messages of the flavor's own log tag."""
    found = []
    for line in log.splitlines():
        match = smoke.LOG_LINE.match(line)
        if match and match[3] == CONFIGURE_TAG:
            found.append(match[4].strip())
    return found


def probe_crashes(log, package):
    """How often the probe's process crashed, and whether any such crash was
    the SurfaceView's."""
    ids, ours = set(), False
    for line in log.splitlines():
        match = smoke.LOG_LINE.match(line)
        if not match or match[3] != "AndroidRuntime":
            continue
        if match[4].startswith(f"Process: {package}:probe,"):
            ids.add(match[1])
        elif match[1] in ids and CRASH in match[4]:
            ours = True
    return len(ids), ours


def sdk_files(listing, package):
    """The SDK's files in a `find` of the app's data. Raises unless the listing
    is one of that folder, so that no answer cannot pass for no file."""
    lines = listing.split()
    data = f"/data/data/{package}"
    if not lines or lines[-1] != "find-exit=0" or data not in lines:
        raise SmokeFailure(f"the app's data cannot be listed: {listing[:300]!r}")
    return [
        line for line in lines[:-1]
        if "adivery" in line.removeprefix(data).lower()
    ]


def sent_bytes(stats, uid):
    """The bytes this uid has sent, but over the loopback."""
    rows = [line.split() for line in stats.splitlines()]
    if not rows or rows[0][:4] != ["idx", "iface", "acct_tag_hex", "uid_tag_int"] \
            or rows[0][7:8] != ["tx_bytes"]:
        raise SmokeFailure(f"the traffic counters cannot be read: {stats[:200]!r}")
    return sum(
        int(row[7]) for row in rows[1:]
        # Tag 0x0 holds the total of the uid; other tags are parts of it.
        if row[3] == str(uid) and row[2] == "0x0" and row[1] != "lo"
    )


def uid_of(dump):
    found = set(re.findall(r"\buserId=(\d+)", dump))
    if len(found) != 1:
        raise SmokeFailure(f"no single userId of the app: {sorted(found)}")
    return int(found.pop())


def result_of(xml):
    """The name in the screen's "AdResult: <name>" line, or None."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return None
    for node in root.iter("node"):
        for key in ("text", "content-desc"):
            if match := RESULT.search(node.get(key, "")):
                return match[1]
    return None


def online(dump):
    """True or False by `dumpsys connectivity`; raises if it says neither."""
    found = re.search(r"Active default network: (\S+)", dump)
    if not found:
        raise SmokeFailure("dumpsys connectivity names no default network state")
    return found[1] != "none"


def set_network(on):
    state = "enable" if on else "disable"
    for service in ("wifi", "data"):
        smoke.shell("svc", service, state)
    deadline = time.monotonic() + NETWORK_SECONDS
    while online(smoke.shell("dumpsys", "connectivity")) != on:
        if time.monotonic() > deadline:
            raise SmokeFailure(f"the network did not {state}")
        time.sleep(2)


def files_now(package):
    return sdk_files(
        smoke.shell(f"find /data/data/{package}; echo find-exit=$?"), package
    )


def sent_now(package):
    uid = uid_of(smoke.shell("dumpsys", "package", package))
    return sent_bytes(smoke.shell("cat", TRAFFIC), uid)


def api_level():
    answer = smoke.shell("getprop", "ro.build.version.sdk").strip()
    if not answer.isdigit():
        raise SmokeFailure(f"no API level of the device: {answer[:100]!r}")
    return int(answer)


def open_consent(phone):
    """From the home screen to the consent sheet; the accept button's place."""
    phone.tap(phone.wait_for(AD_TEST))
    accept = phone.wait_for(ACCEPT)
    # The sheet ignores a tap that comes at once.
    time.sleep(1)
    return accept


def ask(phone):
    """From the home screen to the accepted consent sheet."""
    phone.tap(open_consent(phone))


def decline(phone):
    open_consent(phone)
    phone.tap(phone.wait_for(DECLINE))


def back(phone):
    open_consent(phone)
    smoke.shell("input", "keyevent", "4")


def still_off(phone, package, when):
    """Raises if the SDK has started, by any of the three signs."""
    said = configured(phone.read_log())
    files, sent = files_now(package), sent_now(package)
    if said or files or sent:
        raise SmokeFailure(
            f"the ad SDK ran {when}: configure line {said}, files {files}, "
            f"{sent} bytes sent"
        )
    print(f"ADTEST| {when}: no configure, no SDK file, 0 bytes sent")


def wait_for_result(phone, ad_screen=False):
    """The app's result; "ad shown" if ad_screen and the SDK's screen came up."""
    deadline = time.monotonic() + RESULT_SECONDS
    while True:
        phone.check_alive()
        name = result_of(phone.dump())
        if name:
            return name
        if ad_screen:
            top = smoke.shell("dumpsys", "activity", "activities", check=False)
            if any("ResumedActivity" in line and AD_ACTIVITY in line
                   for line in top.splitlines()):
                return "ad shown"
        if time.monotonic() > deadline:
            raise SmokeFailure(f"no AdResult in {RESULT_SECONDS} s")
        time.sleep(2)


def start_probe(phone, bare):
    smoke.shell("am", "force-stop", phone.package)
    extra = ("--ez", "bare", "true") if bare else ()
    smoke.shell("am", "start", "-n", f"{phone.package}/{PROBE}", *extra)


def wait_until(done, seconds):
    """Whether done() became true in time."""
    deadline = time.monotonic() + seconds
    while not done():
        if time.monotonic() > deadline:
            return False
        time.sleep(1)
    return True


def probe(phone, package, level):
    """The video view's regression test, with no ad."""
    if level < SAFE_SURFACE_API:
        start_probe(phone, bare=True)
        if not wait_until(
            lambda: probe_crashes(phone.read_log(), package)[1], PROBE_SECONDS
        ):
            raise SmokeFailure(
                "the probe with the framework's view did not crash as the SDK did: "
                "it cannot show that ours prevents it"
            )
        print("ADTEST| probe, framework's view: crashed, as expected")
    before = probe_crashes(phone.read_log(), package)[0]
    seen = ad_messages(phone.read_log()).count(PROBE_REPLACED)
    start_probe(phone, bare=False)
    ran = wait_until(
        lambda: ad_messages(phone.read_log()).count(PROBE_REPLACED) > seen
        or probe_crashes(phone.read_log(), package)[0] > before,
        PROBE_SECONDS,
    )
    # A crash of the removed SurfaceView comes right after the listener.
    time.sleep(SETTLE_SECONDS)
    log = phone.read_log()
    if probe_crashes(log, package)[0] > before:
        raise SmokeFailure("the probe with our video view crashed")
    messages = ad_messages(log)
    if not ran or PROBE_WATCHED not in messages or not any(
        message.startswith(VIDEO_FAILED) for message in messages
    ):
        raise SmokeFailure(f"the probe did not run through our view: {messages}")
    print("ADTEST| probe, our view: the file failed, the listener ran, no crash")


def watch_video(phone, before):
    """Prints what the video of a shown ad did; [before] is how many messages
    there were when it was asked for."""
    ended = (VIDEO_FAILED, "ad video: completed")

    def new():
        return ad_messages(phone.read_log())[before:]

    wait_until(lambda: any(m.startswith(ended) for m in new()), VIDEO_SECONDS)
    time.sleep(SETTLE_SECONDS)
    phone.check_alive()
    lines = [m for m in new() if m.startswith(VIDEO_LINES)]
    print(f"ADTEST| video: {lines or 'no line: no video, or not our view'}")


def drive(phone, apk):
    package = phone.package
    for name in ("window_animation", "transition_animation", "animator_duration"):
        smoke.shell("settings", "put", "global", f"{name}_scale", "0")
    smoke.shell("svc", "power", "stayon", "true")
    smoke.shell("input", "keyevent", "82")
    smoke.adb("uninstall", package, check=False, timeout=120)
    installed = smoke.adb("install", apk, timeout=300).decode(errors="replace")
    if "Success" not in installed:
        raise SmokeFailure(f"install failed: {installed}")

    phone.force_stop()
    phone.new_launch()
    smoke.start_app(phone, "the start")
    phone.wait_for(AD_TEST)
    time.sleep(IDLE_SECONDS)
    phone.check_alive()
    phone.screenshot("adtest-home.png")
    still_off(phone, package, "before it was asked for")

    # With the network on: offline, zero bytes would show nothing.
    set_network(True)
    for name, refuse in (("decline", decline), ("back", back)):
        refuse(phone)
        result = wait_for_result(phone)
        phone.screenshot(f"adtest-{name}.png")
        if result != "declined":
            raise SmokeFailure(f"after {name} the app said {result}, not declined")
        time.sleep(IDLE_SECONDS)
        phone.check_alive()
        still_off(phone, package, f"after {name}")

    probe(phone, package, api_level())
    still_off(phone, package, "after the probe")
    # A crash dialog of the probe goes with its package.
    phone.force_stop()
    phone.new_launch()
    smoke.start_app(phone, "the start after the probe")

    set_network(False)
    ask(phone)
    result = wait_for_result(phone)
    phone.screenshot("adtest-offline.png")
    print(f"ADTEST| network off: AdResult: {result}")
    if result != "unavailable":
        raise SmokeFailure(f"offline the app said {result}, not unavailable")
    if not configured(phone.read_log()):
        raise SmokeFailure("asked for, but the configure line is not in the log")
    print(f"ADTEST| network off: SDK files now {files_now(package)}")

    set_network(True)
    before = len(ad_messages(phone.read_log()))
    try:
        ask(phone)
        outcome = wait_for_result(phone, ad_screen=True)
    except SmokeFailure as failure:
        # Reported, never gating. A crash shows in the log and fails there.
        outcome = f"no outcome: {failure}"
    phone.screenshot("adtest-online.png")
    print(f"ADTEST| network on (not gating): {outcome}; "
          f"{sent_now(package)} bytes sent")
    if outcome == "ad shown":
        watch_video(phone, before)


def main(argv=None):
    parser = argparse.ArgumentParser(description="The adtest APK on an emulator.")
    parser.add_argument("--apk", required=True)
    parser.add_argument("--out", required=True, type=pathlib.Path)
    parser.add_argument("--serial", help="emulator-PORT, default: ANDROID_SERIAL")
    args = parser.parse_args(argv)
    smoke.use_flavor("adtest")
    try:
        smoke.use_emulator(args.serial)
    except smoke.NotVerified as stopped:
        print(f"FAILED: {stopped}", file=sys.stderr)
        return 1
    args.out.mkdir(parents=True, exist_ok=True)
    phone = smoke.Phone(args.out)
    problems = []
    logcat = None
    try:
        phone.wait_for_boot()
        smoke.become_root()
        smoke.adb("logcat", "-c", check=False)
        with phone.log.open("wb") as log:
            logcat = subprocess.Popen(
                smoke.command("logcat", "-v", "threadtime"), stdout=log
            )
        drive(phone, args.apk)
    except SmokeFailure as failure:
        problems.append(str(failure))
        phone.screenshot("failure.png")
        (args.out / "failure-ui.xml").write_text(phone.ui)
    finally:
        try:
            set_network(True)
        except SmokeFailure as failure:
            print(f"the network was not restored: {failure}", file=sys.stderr)
        if logcat:
            time.sleep(2)
            logcat.terminate()
            logcat.wait(timeout=30)

    crashes = smoke.crash_lines(phone.read_log(), phone.pids)
    if crashes:
        problems.append("crash or Flutter error in the log:\n" + "\n".join(crashes[:40]))
    if problems:
        print(smoke.diagnostics(phone), file=sys.stderr)
    for problem in problems:
        print(f"FAILED: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
