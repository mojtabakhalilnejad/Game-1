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

3. Runs AdVideoProbeActivity: the SDK's own video screen, with our view, over
   an ad made up in the app; no network and nothing of the SDK configured.
   Nothing may crash, a video that fails must reach the SDK's error listener,
   and one that plays must make the SDK set REWARDED. The file is: missing and opened at once
   (below API 26 the framework's own view must crash on this, or the test proves
   nothing); arriving in parts, which must be waited for, played and completed;
   never whole, which must be given up after the limit; and never whole with
   Back pressed, which must give up at once.
4. With the network off, asks for the ad and accepts. The app must say
   "AdResult: unavailable" and live on. The configure line must now be there,
   which shows that the earlier steps looked for the right thing.
5. With the network on, opens the sheet and declines. After the earlier
   consent the SDK stays active (the sheet says so), so bytes are only printed;
   the app must say "declined" and no ad may be shown.
6. Asks once more and follows the ad to its end: the file at open, playing,
   completed, then the app's result after closing the SDK's end page. A real ad
   depends on Adivery's server, so no outcome fails the run; a crash does, as
   everywhere. The outcome is one of: no ad; video failed; completed, earned;
   completed, not earned.

7. In a fresh process, shows an ad and presses Back until it is closed; unless
   that earned, the app must say restartNeeded and why. Then leaves the app by
   Back, opens it again in the same process and asks once more: the same
   answer, and no ad screen. Skipped if there is no ad.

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
RESTART = (
    "پرونده باز نشد. برای تلاش دوباره، بازی را کامل ببندید و دوباره باز کنید."
)
RESULT = re.compile(r"AdResult: (\w+)")
# app/android/app/src/ads/.../StoreAdsImpl.kt (checked by the test).
CONFIGURE_TAG, CONFIGURE_TEXT = "GameAds", "configuring the ad SDK"
AD_ACTIVITY = "com.adivery.sdk.networks.adivery.AdActivity"
IDLE_SECONDS = 30
# The first Android whose SurfaceView survives being removed inside
# surfaceCreated; below it the probe's control must crash.
SAFE_SURFACE_API = 26
# app/android/app/src/adtest/.../AdVideoProbeActivity.kt (checked by the test).
PROBE = "ir.gameone.game_app.AdVideoProbeActivity"
PROBE_WATCHED = "probe: watched view true"
# The SDK's own screen is done with the video: what it set, and our count.
PROBE_FAILED = "probe: finished ERROR completed 0"
PROBE_REWARDED = "probe: finished REWARDED completed 1"
PROBE_LAST_PART = "probe: the last part"
# AdScreenWatch.kt and StoreAdsImpl.kt (checked by the test).
VIDEO_FAILED = "ad video: failed"
VIDEO_COMPLETED = "ad video: completed"
VIDEO_AT_OPEN = "ad video: file at open:"
VIDEO_READY = "ad video: file ready"
VIDEO_NEVER = "ad video: file never ready"
VIDEO_LEFT = "ad video: left"
NOT_READY = "ad video: failed (not ready)"
VIDEO_LINES = ("ad video:", "ad closed:")
CRASH = "IWindowSession"
PROBE_SECONDS = 60
# A real ad may hold several videos, each with an end page.
FOLLOW_SECONDS = 300
# How long a page with no close control may count down before Back is pressed.
END_PAGE_SECONDS = 45
# For Back to close an ad; short, as the CI step has its own limit.
BACK_SECONDS = 120
CLOSE_TRIES = 6
# What a close button of the SDK's end page may be called.
CLOSE_LABELS = ("×", "✕", "✖", "X", "x", "بستن", "close", "Close", "CLOSE")
# What each probe must log, in this order, and what it must not.
PROBES = {
    "open": (
        (VIDEO_AT_OPEN, PROBE_WATCHED, VIDEO_FAILED, PROBE_FAILED),
        (VIDEO_READY, VIDEO_NEVER, VIDEO_COMPLETED),
    ),
    "late": (
        (VIDEO_AT_OPEN, PROBE_WATCHED, PROBE_LAST_PART, VIDEO_READY,
         VIDEO_COMPLETED, PROBE_REWARDED),
        (VIDEO_FAILED, VIDEO_NEVER, VIDEO_LEFT),
    ),
    "never": (
        (VIDEO_AT_OPEN, PROBE_WATCHED, VIDEO_NEVER, NOT_READY, PROBE_FAILED),
        (VIDEO_READY, VIDEO_COMPLETED, VIDEO_LEFT),
    ),
    "leave": (
        (VIDEO_AT_OPEN, PROBE_WATCHED, VIDEO_LEFT, NOT_READY, PROBE_FAILED),
        (VIDEO_READY, VIDEO_NEVER, VIDEO_COMPLETED),
    ),
}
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


def wait_for_result(phone, ad_screen=False, read=result_of):
    """The app's result, as [read] finds it in a dump; "ad shown" if ad_screen
    and the SDK's screen came up."""
    deadline = time.monotonic() + RESULT_SECONDS
    while True:
        phone.check_alive()
        name = read(phone.dump())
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


def start_probe(phone, mode):
    smoke.shell("am", "force-stop", phone.package)
    smoke.shell("am", "start", "-n", f"{phone.package}/{PROBE}", "--es", "mode", mode)


def wait_until(done, seconds):
    """Whether done() became true in time."""
    deadline = time.monotonic() + seconds
    while not done():
        if time.monotonic() > deadline:
            return False
        time.sleep(1)
    return True


def in_order(messages, prefixes):
    """Whether each prefix starts a message later than the one before."""
    rest = iter(messages)
    return all(any(m.startswith(prefix) for m in rest) for prefix in prefixes)


def run_probe(phone, package, mode):
    needed, barred = PROBES[mode]
    crashes = probe_crashes(phone.read_log(), package)[0]
    before = len(ad_messages(phone.read_log()))

    def new():
        return ad_messages(phone.read_log())[before:]

    def crashed():
        return probe_crashes(phone.read_log(), package)[0] > crashes

    start_probe(phone, "never" if mode == "leave" else mode)
    if mode == "leave":
        if not wait_until(
            lambda: any(m.startswith(VIDEO_AT_OPEN) for m in new()), PROBE_SECONDS
        ):
            raise SmokeFailure(f"the probe {mode} opened no video: {new()}")
        smoke.shell("input", "keyevent", "4")
    wait_until(lambda: needed[-1] in new() or crashed(), PROBE_SECONDS)
    # A crash of a removed SurfaceView comes right after the listener.
    time.sleep(SETTLE_SECONDS)
    if crashed():
        raise SmokeFailure(f"the probe {mode} crashed with our video view")
    messages = new()
    if not in_order(messages, needed) or any(
        message.startswith(barred) for message in messages
    ):
        raise SmokeFailure(f"the probe {mode} did not go as it must: {messages}")
    print(f"ADTEST| probe {mode}: passed: {messages}")


def probe(phone, package, level):
    """The video view's tests, with no ad."""
    if level < SAFE_SURFACE_API:
        start_probe(phone, "bare")
        if not wait_until(
            lambda: probe_crashes(phone.read_log(), package)[1], PROBE_SECONDS
        ):
            raise SmokeFailure(
                "the probe with the framework's view did not crash as the SDK did: "
                "it cannot show that ours prevents it"
            )
        print("ADTEST| probe, framework's view: crashed, as expected")
    for mode in PROBES:
        run_probe(phone, package, mode)


def close_control(xml):
    """The centre of something that looks like a close button, or None: a label
    first, then an id. A box as large as a dialog is no button."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return None
    boxes = []
    for node in root.iter("node"):
        found = re.fullmatch(
            r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", node.get("bounds", "")
        )
        if found:
            left, top, right, bottom = map(int, found.groups())
            if right > left and bottom > top:
                boxes.append((node, left, top, right, bottom))
    if not boxes:
        return None
    width, height = max(b[3] for b in boxes), max(b[4] for b in boxes)
    by_id = None
    for node, left, top, right, bottom in boxes:
        spot = (left + right) // 2, (top + bottom) // 2
        if any(node.get(key, "").strip() in CLOSE_LABELS
               for key in ("text", "content-desc")):
            return spot
        large = (right - left) * (bottom - top) * 4 > width * height
        if by_id is None and not large and (
                "close" in node.get("resource-id", "").lower()):
            by_id = spot
    return by_id


def ad_in_front():
    top = smoke.shell("dumpsys", "activity", "activities", check=False)
    return any("ResumedActivity" in line and AD_ACTIVITY in line
               for line in top.splitlines())


def count(messages, *prefixes):
    return sum(m.startswith(prefixes) for m in messages)


def playing(messages):
    """Whether a video that was opened has neither completed nor failed."""
    return count(messages, VIDEO_AT_OPEN) > count(
        messages, VIDEO_COMPLETED, VIDEO_FAILED
    )


def verdict(messages, result):
    """What became of a shown ad."""
    videos = count(messages, VIDEO_AT_OPEN)
    completed = count(messages, VIDEO_COMPLETED)
    seen = f"(AdResult: {result}, videos {videos}, completed {completed})"
    if result is None:
        return f"not closed {seen}"
    if count(messages, VIDEO_FAILED):
        return f"video failed {seen}"
    if videos and completed >= videos:
        return f"completed, {'earned' if result == 'earned' else 'not earned'} {seen}"
    return f"closed before the videos completed {seen}"


def page_nodes(xml):
    """What the screen offers to press or read, for the log."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return []
    found = []
    for node in root.iter("node"):
        said = [node.get(key, "")[:40] for key in ("text", "content-desc", "resource-id")]
        if any(said) or node.get("clickable") == "true":
            press = "clickable" if node.get("clickable") == "true" else ""
            found.append((*said, node.get("bounds", ""), press))
    return found[:30]


def follow_ad(phone, before, read=result_of):
    """Follows a shown ad to the app's result, as [read] finds it in a dump,
    prints and returns it; [before] is how many messages there were when the ad
    was asked for.

    Nothing is pressed while a video plays. After it, only a close control is
    tapped, never the ad; Back is pressed when none shows up, and the SDK
    counts that as not rewarded."""

    def new():
        return ad_messages(phone.read_log())[before:]

    deadline = time.monotonic() + FOLLOW_SECONDS
    result, used, pages, since = None, [], [], None
    while True:
        phone.check_alive()
        result = read(phone.dump())
        if result or time.monotonic() > deadline:
            break
        if not ad_in_front() or playing(new()):
            since = None
        else:
            since = time.monotonic() if since is None else since
            if (nodes := page_nodes(phone.ui)) not in pages:
                pages.append(nodes)
                print(f"ADTEST| end page {len(pages)}: {nodes}")
                phone.screenshot(f"adtest-end-page-{len(pages)}.png")
            if len(used) < CLOSE_TRIES:
                if spot := close_control(phone.ui):
                    phone.tap(spot)
                    used.append(f"close control at {spot}")
                    since = None
                elif time.monotonic() - since >= END_PAGE_SECONDS:
                    smoke.shell("input", "keyevent", "4")
                    used.append("Back")
                    since = None
        time.sleep(SETTLE_SECONDS)
    phone.screenshot("adtest-closed.png")
    lines = [m for m in new() if m.startswith(VIDEO_LINES)]
    print(f"ADTEST| video: {lines or 'no line: no video, or not our view'}")
    print(f"ADTEST| closed with: {used}")
    print(f"ADTEST| online outcome: {verdict(new(), result)}")
    return result


def decline_after_consent(phone, package):
    before, sent = len(ad_messages(phone.read_log())), sent_now(package)
    decline(phone)
    result = wait_for_result(phone)
    if result != "declined":
        raise SmokeFailure(f"declined after consent, the app said {result}")
    time.sleep(IDLE_SECONDS)
    phone.check_alive()
    shown = [
        m for m in ad_messages(phone.read_log())[before:] if m.startswith(VIDEO_LINES)
    ]
    if shown or ad_in_front():
        raise SmokeFailure(f"declined after consent, yet an ad was shown: {shown}")
    print(
        "ADTEST| declined after consent: no ad; "
        f"{sent_now(package) - sent} more bytes sent (not gating)"
    )


def one_ad_per_process(phone):
    """An ad left by Back, then a second try in the same process, which a new
    activity and Dart engine make: only native code can still know."""
    phone.force_stop()
    phone.new_launch()
    smoke.start_app(phone, "the start for the one ad")
    ask(phone)
    outcome = wait_for_result(phone, ad_screen=True)
    if outcome != "ad shown":
        print(f"ADTEST| one ad per process: not checked, no ad ({outcome})")
        return
    deadline = time.monotonic() + BACK_SECONDS
    while not (result := result_of(phone.dump())):
        phone.check_alive()
        if time.monotonic() > deadline:
            print("ADTEST| one ad per process: not checked, the ad never closed")
            return
        if ad_in_front():
            smoke.shell("input", "keyevent", "4")
        time.sleep(SETTLE_SECONDS)
    if result not in ("restartNeeded", "earned"):
        raise SmokeFailure(f"a shown ad left by Back, and the app said {result}")
    if result == "restartNeeded":
        phone.wait_for(RESTART)
        phone.screenshot("adtest-restart.png")
    # Back ends the activity, not the process; check_alive fails on a new pid.
    smoke.shell("input", "keyevent", "4")
    time.sleep(SETTLE_SECONDS)
    phone.check_alive()
    smoke.shell("am", "start", "-n", f"{phone.package}/{smoke.ACTIVITY_CLASS}")
    ask(phone)
    again = wait_for_result(phone, ad_screen=True)
    if again != "restartNeeded":
        raise SmokeFailure(f"a second try in the same process: {again}")
    phone.wait_for(RESTART)
    time.sleep(SETTLE_SECONDS)
    phone.check_alive()
    if ad_in_front():
        raise SmokeFailure("a second try in the same process started an ad")
    phone.screenshot("adtest-second-try.png")
    print(f"ADTEST| one ad per process: passed (first {result})")


def install_fresh(phone, apk):
    """Installs over nothing, so that the app has no data, and keeps the screen
    on and still."""
    for name in ("window_animation", "transition_animation", "animator_duration"):
        smoke.shell("settings", "put", "global", f"{name}_scale", "0")
    smoke.shell("svc", "power", "stayon", "true")
    smoke.shell("input", "keyevent", "82")
    smoke.adb("uninstall", phone.package, check=False, timeout=120)
    installed = smoke.adb("install", apk, timeout=300).decode(errors="replace")
    if "Success" not in installed:
        raise SmokeFailure(f"install failed: {installed}")


def drive(phone, apk):
    package = phone.package
    install_fresh(phone, apk)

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
    decline_after_consent(phone, package)
    before = len(ad_messages(phone.read_log()))
    try:
        ask(phone)
        outcome = wait_for_result(phone, ad_screen=True)
        phone.screenshot("adtest-online.png")
        if outcome == "ad shown":
            follow_ad(phone, before)
        else:
            print(f"ADTEST| online outcome: no ad (AdResult: {outcome})")
    except SmokeFailure as failure:
        # Reported, never gating. A crash shows in the log and fails there.
        print(f"ADTEST| online outcome: none: {failure}")
    one_ad_per_process(phone)
    print(f"ADTEST| network on: {sent_now(package)} bytes sent in all")


def main(argv=None, steps=None, description="The adtest APK on an emulator."):
    """Runs [steps](phone, apk), drive unless given, with the log captured; a
    crash in it fails the run, and the network is turned on again."""
    parser = argparse.ArgumentParser(description=description)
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
        (steps or drive)(phone, args.apk)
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
