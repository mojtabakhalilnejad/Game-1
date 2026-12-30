#!/usr/bin/env python3
"""Smoke test of the case lock (ADR 0004) in the mock APK on an emulator.

Usage: lock_smoke.py prepare DIR
       lock_smoke.py run --apk APK --out DIR [--serial emulator-PORT]

prepare makes DIR/tree, a temporary copy of this tree that bundles case 1 (free)
and one invented case, locked with "rewarded_ad". Build the mock APK there. It
needs tools/validator/requirements.txt. This tree is not changed.

run uninstalls the app, saved game included, installs APK and checks the lock
through the screen. It restarts adb as root to read the unlock file, and only
runs on an emulator named by --serial or ANDROID_SERIAL and verified. Each tap
is made once; what it should lead to is then waited for.
"""

import argparse
import json
import pathlib
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

import check_private_mechanism as mechanism
import emulator_play as play
import emulator_smoke as smoke
import sign_mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
# The invented case: an engine test fixture under an invented title.
CASE_ID = "fx_case"
TITLE = "پروندهٔ ساختگی آزمون قفل"
SUMMARY = "فقط برای آزمون خودکار قفل."
PACKAGE_NAME = "case_lock_smoke"
FOLDER = "scenarios/lock-smoke"
INTERNET = "android.permission.INTERNET"
DATA = f"/data/data/{smoke.PACKAGE}"
UNLOCKS = f"{DATA}/no_backup/saves/unlocks"
TIMEOUT = 600

# Labels from app/lib/ui/strings.dart (checked by test_lock_smoke.py).
LABELS = {
    "profileTitle": "کارنامهٔ شخصی",
    "startCase": "شروع پرونده",
    "continueCase": "ادامهٔ پرونده",
    "introFirstTitle": "شما کارآگاه این پرونده‌اید",
    "introSkip": "رد کردن",
    "navEvidence": "مدارک",
    "caseLocked": "قفل",
    "unlockWithAd": "باز کردن با دیدن یک تبلیغ",
    "caseUnlocked": "پرونده باز شد.",
    "adDismissed": "تبلیغ تا آخر دیده نشد؛ پرونده هنوز قفل است.",
    "standInAd": "تبلیغ آزمایشی",
    "standInAdFinish": "تا آخر دیدم",
    "standInAdClose": "بستن تبلیغ",
}


# --------------------------------------------------------------------- prepare


def add_to_lock(text):
    """pubspec.lock with the invented case's path package, in its sorted place.
    Every hosted version and hash stays as it is."""
    entry = (
        f"  {PACKAGE_NAME}:\n"
        "    dependency: transitive\n"
        "    description:\n"
        f'      path: "../{FOLDER}"\n'
        "      relative: true\n"
        "    source: path\n"
        '    version: "0.0.0"\n'
    )
    before = "  case_nilan_folio:\n"
    if text.count(before) != 1:
        raise ValueError("app/pubspec.lock: case 1's entry is not there once")
    return text.replace(before, entry + before)


def prepare(folder):
    tree = folder.resolve() / "tree"
    if tree.exists():
        raise ValueError(f"{tree} exists already")
    if tree.is_relative_to(ROOT):
        raise ValueError("DIR must be outside this tree")
    mechanism.copy_tree(tree)

    case = tree / FOLDER
    case.mkdir(parents=True)
    mechanism.make_case(case)
    data = json.loads((case / "case.json").read_text(encoding="utf-8"))
    if data["case"]["id"] != CASE_ID:
        raise ValueError(f"the fixture's case id is not {CASE_ID}")
    locale = case / "locales/fa.json"
    texts = json.loads(locale.read_text(encoding="utf-8"))
    texts[data["case"]["title_key"]] = TITLE
    texts[data["case"]["summary_key"]] = SUMMARY
    locale.write_text(json.dumps(texts, ensure_ascii=False), encoding="utf-8")
    (case / "pubspec.yaml").write_text(
        f"name: {PACKAGE_NAME}\npublish_to: none\n\n"
        "environment:\n  sdk: ^3.14.0\n\n"
        "flutter:\n  assets:\n    - case.json\n    - locales/\n    - assets/\n",
        encoding="utf-8",
    )

    listed = tree / "packages/bundled_cases"
    pubspec = (listed / "pubspec.yaml").read_text(encoding="utf-8")
    marker = "dependencies:\n"
    if pubspec.count(marker) != 1:
        raise ValueError("bundled_cases/pubspec.yaml: no single 'dependencies:'")
    (listed / "pubspec.yaml").write_text(
        pubspec.replace(
            marker, f"{marker}  {PACKAGE_NAME}:\n    path: ../../{FOLDER}\n"
        ),
        encoding="utf-8",
    )
    (listed / "access.json").write_text(
        json.dumps({"access_version": 1, "locked": {CASE_ID: "rewarded_ad"}}),
        encoding="utf-8",
    )
    lock = tree / "app/pubspec.lock"
    lock.write_text(add_to_lock(lock.read_text(encoding="utf-8")), encoding="utf-8")
    return tree


# ------------------------------------------------------------------------- run


def card(screen, title):
    """The nodes of the case card with this title, or []. A card's own text
    starts with its title; its buttons and lock lines are its descendants."""
    try:
        root = ET.fromstring(screen.xml)
    except ET.ParseError:
        return []
    # screen.nodes leaves out a node without bounds and all below it. If a
    # dump has one, places differ, so it counts as not readable: wait or fail.
    elements = list(root.iter("node"))
    if len(elements) != len(screen.nodes) or any(
        play.clean(e.get("content-desc") or e.get("text") or "") != n.text
        for e, n in zip(elements, screen.nodes)
    ):
        return []
    for index, element in enumerate(elements):
        if title in screen.nodes[index].lines:
            return screen.nodes[index : index + sum(1 for _ in element.iter("node"))]
    return []


def in_card(screen, title, label, button=False):
    for node in card(screen, title):
        if LABELS[label] in node.lines and (
            not button or (node.clickable and node.enabled)
        ):
            return node
    return None


def open_button(screen, title):
    return in_card(screen, title, "startCase", True) or in_card(
        screen, title, "continueCase", True
    )


class LockCheck:
    def __init__(self, player, free_title):
        self.player = player
        self.free = free_title

    def step(self, name):
        self.player.step = name
        print(f"LOCK| {name}", flush=True)

    def launch(self):
        self.player.launch()
        self.home()

    def restart(self):
        time.sleep(2)  # Saves are written in the background.
        self.player.fresh = False
        self.player.phone.force_stop()
        self.launch()

    def home(self):
        self.player.wait(
            "the home screen",
            lambda s: s.line(LABELS["profileTitle"]),
            timeout=120,
        )

    def free_is_open(self):
        self.player.scroll_to(
            "case 1's button to open it", lambda s: open_button(s, self.free)
        )
        if in_card(self.player.screen, self.free, "caseLocked") or in_card(
            self.player.screen, self.free, "unlockWithAd"
        ):
            self.player.fail("case 1 shows a lock")
        self.player.shot("case-1-open")

    def locked(self, shot):
        self.player.scroll_to(
            "the locked case's button for the ad",
            lambda s: in_card(s, TITLE, "unlockWithAd", True),
        )
        self.player.scroll_to(
            "the locked label", lambda s: in_card(s, TITLE, "caseLocked")
        )
        if open_button(self.player.screen, TITLE):
            self.player.fail("the locked case has a button to open it")
        self.player.shot(shot)

    def no_unlock_file(self):
        found = unlock_files()
        if found:
            self.player.fail(f"an unlock file is stored: {sorted(found)}")

    def start_ad(self):
        button = self.player.scroll_to(
            "the button for the ad",
            lambda s: in_card(s, TITLE, "unlockWithAd", True),
        )
        self.player.tap(button)
        self.player.wait(
            "the stand-in ad screen",
            lambda s: s.line(LABELS["standInAd"])
            and s.button(LABELS["standInAdFinish"])
            and s.button(LABELS["standInAdClose"]),
        )
        self.player.shot("ad")

    def dismissed(self, shot):
        self.home()
        self.player.scroll_to(
            "the message that the case is still locked",
            lambda s: in_card(s, TITLE, "adDismissed"),
        )
        self.locked(shot)
        self.no_unlock_file()

    def open_without_ad(self, title, name):
        """Taps the card's button and goes to the case screen and back."""
        button = self.player.scroll_to(
            f"the button to open {name}", lambda s: open_button(s, title)
        )
        self.player.tap(button)

        def arrived(screen):
            if screen.line(LABELS["standInAd"]):
                self.player.fail(f"{name} showed an ad screen")
            if screen.line(LABELS["introFirstTitle"]):
                return "intro"
            return "case" if screen.line(LABELS["navEvidence"]) else None

        found = self.player.wait(f"{name}, opened", arrived)
        self.player.shot(f"{name.replace(' ', '-')}-{found}")
        if found == "intro":
            self.player.press("the button to skip", LABELS["introSkip"])
            self.player.wait(
                f"{name}'s case screen", lambda s: s.line(LABELS["navEvidence"])
            )
            self.player.shot(f"{name.replace(' ', '-')}-case")
        self.player.back()
        self.home()

    def run(self):
        player = self.player
        self.step("a. home after a fresh install")
        self.launch()
        self.free_is_open()
        self.locked("fresh-locked")
        self.no_unlock_file()

        self.step("b. case 1 opens without an ad")
        self.open_without_ad(self.free, "case 1")

        self.step("c. the ad closed by its button")
        self.start_ad()
        player.press("the button to close the ad", LABELS["standInAdClose"])
        self.dismissed("after-close")

        self.step("c. the ad left with Android back")
        self.start_ad()
        player.back()
        self.dismissed("after-back")

        self.step("c. still locked after a restart")
        self.restart()
        self.locked("restart-still-locked")
        self.no_unlock_file()

        self.step("d. the ad watched to the end")
        self.start_ad()
        player.press("the button that ends the ad", LABELS["standInAdFinish"])
        self.home()
        player.scroll_to(
            "the note that the case is open",
            lambda s: in_card(s, TITLE, "caseUnlocked"),
        )
        player.scroll_to(
            "the button to open the unlocked case",
            lambda s: open_button(s, TITLE),
        )
        if in_card(player.screen, TITLE, "unlockWithAd"):
            player.fail("the unlocked case still offers the ad")
        player.shot("unlocked")

        self.step("e. still open after a restart")
        self.restart()
        player.scroll_to(
            "the button to open the unlocked case",
            lambda s: open_button(s, TITLE),
        )
        if in_card(player.screen, TITLE, "caseLocked") or in_card(
            player.screen, TITLE, "unlockWithAd"
        ):
            player.fail("the case is locked again after a restart")
        player.shot("restart-open")
        self.check_stored()
        self.open_without_ad(TITLE, "unlocked case")

        self.step("f. going on with it after another restart, without an ad")
        self.restart()
        self.open_without_ad(TITLE, "unlocked case again")
        self.check_stored()

    def check_stored(self):
        found = unlock_files()
        if f"{UNLOCKS}.json" not in found:
            self.player.fail(f"no unlocks.json, only {sorted(found)}")
        for path in found:
            data = json.loads(smoke.adb_read("exec-out", "cat", path))
            if data.get("unlocked") != {CASE_ID: "rewarded_ad"}:
                self.player.fail(f"{path} holds {data.get('unlocked')!r}")


def unlock_files():
    """The paths of every unlock file under the app's data (needs root)."""
    return smoke.shell("find", DATA, "-type", "f", "-name", "'unlocks*'").split()


def apk_permissions(apk):
    """What aapt2 says the APK asks for."""
    said = subprocess.run(
        [sign_mock.build_tool("aapt2"), "dump", "permissions", apk],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    if f"package: {smoke.PACKAGE}" not in said.splitlines():
        raise smoke.SmokeFailure(f"aapt2 does not name {smoke.PACKAGE}: {said}")
    return said


def check_no_internet(apk):
    if INTERNET in apk_permissions(apk):
        raise smoke.SmokeFailure("the APK asks for the internet permission")
    said = smoke.shell_read("dumpsys", "package", smoke.PACKAGE)
    if f"Package [{smoke.PACKAGE}]" not in said:
        raise smoke.SmokeFailure("dumpsys does not show the installed app")
    if INTERNET in said:
        raise smoke.SmokeFailure("the installed app has the internet permission")


def free_title():
    case, texts = play.load_case(play.DEFAULT_CASE)
    return play.clean(texts[case["case"]["title_key"]])


def run(args):
    smoke.use_emulator(args.serial)
    args.out.mkdir(parents=True, exist_ok=True)
    phone = smoke.Phone(args.out)
    player = play.Player(phone, None, time.monotonic() + TIMEOUT)
    phone.wait_for_boot()
    smoke.become_root()  # The unlock file can only be read as root.
    smoke.adb("logcat", "-c", check=False)
    with phone.log.open("wb") as log:
        logcat = subprocess.Popen(
            smoke.command("logcat", "-v", "threadtime"), stdout=log
        )
    try:
        play.prepare(args.apk)  # Animations off, uninstall, install.
        player.deadline = time.monotonic() + TIMEOUT
        check_no_internet(args.apk)
        LockCheck(player, free_title()).run()
        crashes = smoke.crash_lines(phone.read_log(), phone.pids)
        if crashes:
            raise smoke.SmokeFailure(
                "crash or Flutter error:\n" + "\n".join(crashes[:40])
            )
    except smoke.SmokeFailure:
        phone.screenshot("lock-failure.png")
        (args.out / "lock-failure-ui.xml").write_text(phone.ui, encoding="utf-8")
        print(smoke.diagnostics(phone), file=sys.stderr)
        raise
    finally:
        time.sleep(2)
        logcat.terminate()
        logcat.wait(timeout=30)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("prepare").add_argument("dir", type=pathlib.Path)
    runner = actions.add_parser("run")
    runner.add_argument("--apk", required=True)
    runner.add_argument("--out", required=True, type=pathlib.Path)
    runner.add_argument("--serial", help="emulator-PORT, default: ANDROID_SERIAL")
    args = parser.parse_args(argv)
    try:
        if args.action == "prepare":
            print(prepare(args.dir))
            return 0
        run(args)
    except (smoke.SmokeFailure, sign_mock.Failed, OSError, ValueError,
            subprocess.CalledProcessError) as error:
        print(f"LOCK SMOKE FAIL: {error}", file=sys.stderr)
        return 1
    print(
        "LOCK SMOKE PASS: fresh install shows case 1 open and the invented case "
        "locked with no unlock file; case 1 opens without an ad; close button "
        "and Android back leave it locked with the message, also after a "
        "restart; a watched ad opens it; after a restart it is open without the "
        "lock label or an ad, and again after it was opened and the app "
        "restarted; unlocks.json names only it; no INTERNET "
        "permission in the APK or the installed app; no crash in the log"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
