import contextlib
import io
import json
import pathlib
import re
import unittest
from unittest import mock
from xml.sax.saxutils import quoteattr

import emulator_adtest as adtest
import emulator_adtest_locked as locked
from emulator_play import Screen
from emulator_smoke import SmokeFailure

ROOT = pathlib.Path(__file__).resolve().parent.parent
ONE = "پروندهٔ یک"


def screen(*nodes):
    """A dump of (text, top) nodes."""
    return "<hierarchy>" + "".join(
        f'<node content-desc={quoteattr(text)} '
        f'bounds="[0,{top}][700,{top + 40}]" />'
        for text, top in nodes
    ) + "</hierarchy>"


def home(*screens, one=ONE):
    return locked.read_home([Screen(screen(*s)) for s in screens], one)


CARD = (("x", 100), (locked.LOCKED, 150), (locked.WATCH, 200))
OPEN = (("x", 100), (locked.UNLOCKED, 150), (locked.START, 200))
CASE_ONE = ((ONE, 600), (locked.START, 700))


FULL = "ad closed: rewarded=true {unchecked=false, players=1, completed=1}"


def close_line(rewarded="true", unchecked="false", players=1, completed=1):
    return (f"ad closed: rewarded={rewarded} {{unchecked={unchecked}, "
            f"players={players}, completed={completed}}}")


# Each is less than proof.
SHORT = (
    ("unavailable", [], "said unavailable"),
    (None, [], "said nothing"),
    ("earned, not stored", [FULL], "not stored"),
    ("earned", [], "0 close lines"),
    ("earned", [FULL, FULL], "2 close lines"),
    ("earned", ["ad closed: rewarded=true {}"], "cannot be read"),
    ("earned", [close_line(rewarded="false")], "no reward"),
    ("earned", [close_line(unchecked="true")], "could not be checked"),
    ("earned", [close_line(players=0, completed=0)], "no video"),
    ("earned", [close_line(players=2, completed=1)], "1 of 2"),
    ("dismissed", [FULL], "said dismissed"),
)


class JudgeTest(unittest.TestCase):
    def test_a_complete_ad_that_lasts_is_proven(self):
        for line in (FULL, close_line(players=3, completed=3)):
            found = locked.judge("earned", [line], True, True)
            self.assertTrue(found.startswith("PROVEN:"), found)

    def test_anything_less_and_still_locked_is_not_proven(self):
        for result, closed, why in SHORT:
            with self.subTest(why):
                line = locked.judge(result, closed, False, False)
                self.assertTrue(line.startswith("NOT PROVEN:"), line)
                self.assertIn(why, line)

    def test_anything_less_that_opened_fails(self):
        for result, closed, why in SHORT:
            for opened, when in (((True, True), "after the ad"),
                                 ((False, True), "after the restart")):
                with self.subTest(why, when=when), self.assertRaisesRegex(
                    SmokeFailure, f"wrong unlock: open {when}"
                ):
                    locked.judge(result, closed, *opened)

    def test_proof_that_left_it_locked_or_was_lost_fails(self):
        with self.assertRaisesRegex(SmokeFailure, "left the case locked"):
            locked.judge("earned", [FULL], False, False)
        with self.assertRaisesRegex(SmokeFailure, "unlock lost"):
            locked.judge("earned", [FULL], True, False)


PACKAGE = "ir.gameone.game_app.adtest"
DATA = f"/data/data/{PACKAGE}"
UNLOCK_PATH = f"{DATA}/no_backup/saves/unlocks.json"


def unlock_file(unlocked):
    return json.dumps({"format": 1, "unlocked": unlocked, "crc32": 1})


class FilesTest(unittest.TestCase):
    """What is read as root, from a made-up device."""

    def stored(self, files, find_exit=0, cat_exit=0):
        def shell(command):
            if command.startswith("find "):
                listing = "\n".join([DATA, *files])
                return f"{listing}\nexit={find_exit}\n"
            self.assertTrue(command.startswith(f"cat {UNLOCK_PATH};"), command)
            return f"{files[UNLOCK_PATH]}exit={cat_exit}\n"

        with mock.patch.object(locked.smoke, "shell", side_effect=shell):
            return locked.stored_unlocks(PACKAGE, "fx_case")

    def test_the_unlock_file_or_none(self):
        self.assertEqual(self.stored({}), {})
        how = {"fx_case": "rewarded_ad"}
        self.assertEqual(self.stored({UNLOCK_PATH: unlock_file(how)}), how)
        # Another case's save is not this one's.
        self.assertEqual(self.stored({f"{DATA}/no_backup/saves/other/save.json": ""}), {})

    def test_any_save_of_the_case_fails(self):
        for name in ("save.json", "save.backup.json", "save.kept-2.json"):
            with self.subTest(name), self.assertRaisesRegex(SmokeFailure, "a save"):
                self.stored({f"{DATA}/no_backup/saves/fx_case/{name}": ""})

    def test_no_answer_is_not_an_empty_one(self):
        with self.assertRaisesRegex(SmokeFailure, "app's data"):
            self.stored({}, find_exit=1)
        with self.assertRaisesRegex(SmokeFailure, "unlock file cannot"):
            self.stored({UNLOCK_PATH: unlock_file({})}, cat_exit=1)
        with self.assertRaisesRegex(SmokeFailure, "not an unlock file"):
            self.stored({UNLOCK_PATH: "{}"})


class HomeTest(unittest.TestCase):
    def test_locked_above_a_free_case_one(self):
        is_locked, button = home(CARD + CASE_ONE)
        self.assertTrue(is_locked)
        self.assertIsNone(button)

    def test_open_gives_the_invented_cards_button_not_case_ones(self):
        is_locked, button = home(OPEN + CASE_ONE)
        self.assertFalse(is_locked)
        self.assertEqual(button.bounds[1], 200)

    def test_case_one_may_be_on_a_later_screen(self):
        self.assertTrue(home(CARD, CASE_ONE)[0])

    def test_missing_cards_fail(self):
        with self.assertRaisesRegex(SmokeFailure, "invented"):
            home(CASE_ONE)
        with self.assertRaisesRegex(SmokeFailure, "no card of case 1"):
            home(CARD)

    def test_a_locked_case_one_fails(self):
        with self.assertRaisesRegex(SmokeFailure, "case 1 is locked"):
            home(CARD + CASE_ONE + ((locked.WATCH, 800),))

    def test_what_the_card_says(self):
        for text, name in locked.CARD_RESULTS.items():
            self.assertEqual(locked.card_result(screen((text, 100))), name)
        self.assertIsNone(locked.card_result(screen(*CARD)))


class DriveTest(unittest.TestCase):
    """The order of the steps, with a made-up app in place of the device."""

    def run_drive(self, result="earned", line=FULL, open_now=True, open_after=True,
                  stored=None, configured=0):
        log, seen = [], []
        state = {"open": False}
        button = Screen(screen((locked.START, 200))).nodes[0]
        if stored is None:
            stored = {"fx_case": "rewarded_ad"} if open_now else {}

        def start(phone, what):
            seen.append("start")
            if "no network" in what:
                state["open"] = open_after
                log.extend([adtest.CONFIGURE_TEXT] * configured)

        def watch(phone):
            seen.append("watch")
            state["open"] = open_now
            if line:
                log.append(line)
            return 0, result

        def files(package, case):
            seen.append("files")
            return stored

        out = io.StringIO()
        with (
            mock.patch.object(adtest, "install_fresh"),
            mock.patch.object(
                adtest, "set_network",
                side_effect=lambda on: seen.append(f"network {on}"),
            ),
            mock.patch.object(adtest, "ad_in_front", return_value=False),
            mock.patch.object(adtest, "ad_messages", side_effect=lambda _: list(log)),
            mock.patch.object(locked, "start", side_effect=start),
            mock.patch.object(locked, "watch", side_effect=watch),
            mock.patch.object(locked, "stored_unlocks", side_effect=files),
            mock.patch.object(
                locked, "home",
                side_effect=lambda _: (
                    not state["open"], button if state["open"] else None
                ),
            ),
            mock.patch.object(
                locked, "open_intro", side_effect=lambda *a: seen.append("intro")
            ),
            mock.patch.object(locked.smoke, "shell"),
            mock.patch.object(locked.smoke, "find_center", return_value=None),
            contextlib.redirect_stdout(out),
        ):
            locked.drive(mock.Mock(), "apk")
        return seen, out.getvalue()

    def test_nothing_is_opened_before_the_offline_restart(self):
        seen, out = self.run_drive()
        self.assertEqual(
            seen,
            ["network True", "start", "watch", "files", "network False",
             "start", "intro"],
        )
        self.assertIn("locked case: PROVEN", out)
        self.assertNotIn("::warning::", out)

    def test_no_ad_passes_as_not_proven(self):
        out = self.run_drive("unavailable", None, False, False)[1]
        self.assertIn("locked case: NOT PROVEN", out)
        self.assertIn("::warning::", out)

    def test_an_incomplete_video_passes_only_if_locked(self):
        line = close_line(players=2, completed=1)
        out = self.run_drive("dismissed", line, False, False)[1]
        self.assertIn("locked case: NOT PROVEN", out)
        with self.assertRaisesRegex(SmokeFailure, "wrong unlock"):
            self.run_drive("earned", line, True, True)

    def test_the_unlock_file_must_match_the_card(self):
        for stored, open_now in (({}, True), ({"fx_case": "rewarded_ad"}, False),
                                 ({"fx_case": "rewarded_ad", "a": "rewarded_ad"}, True)):
            with self.subTest(stored), self.assertRaisesRegex(
                SmokeFailure, "unlock file opens"
            ):
                self.run_drive(open_now=open_now, open_after=open_now, stored=stored)

    def test_a_lost_unlock_fails(self):
        with self.assertRaisesRegex(SmokeFailure, "unlock lost"):
            self.run_drive(open_after=False)

    def test_the_sdk_after_the_restart_fails(self):
        with self.assertRaisesRegex(SmokeFailure, "configured"):
            self.run_drive(configured=1)


class SourcesTest(unittest.TestCase):
    def read(self, path):
        return (ROOT / path).read_text(encoding="utf-8")

    def test_the_labels_are_the_apps(self):
        # Adjacent literals are one string.
        strings = re.sub(r"'\s+'", "", self.read("app/lib/ui/strings.dart"))
        for label in (locked.LOCKED, locked.WATCH, locked.START, locked.INTRO,
                      locked.SKIP, locked.EVIDENCE, *locked.CARD_RESULTS):
            self.assertIn(f"'{label}'", strings, label)

    def test_the_close_line_is_the_sdk_adapters(self):
        ads = "app/android/app/src/ads/kotlin/ir/gameone/game_app/"
        self.assertIn('"ad closed: rewarded=$rewarded $facts"',
                      self.read(ads + "StoreAdsImpl.kt"))
        facts = self.read(ads + "AdScreenWatch.kt").split("fun facts()")[1]
        self.assertEqual(
            re.findall(r'"(\w+)" to', facts.split("\n    )")[0]),
            ["unchecked", "players", "completed"],
        )
        self.assertEqual(adtest.CONFIGURE_TAG, "GameAds")

    def test_the_file_names_are_the_apps(self):
        main = self.read(
            "app/android/app/src/main/kotlin/ir/gameone/game_app/MainActivity.kt"
        )
        self.assertIn('File(noBackupFilesDir, "saves")', main)
        self.assertEqual(locked.SAVES, "no_backup/saves")
        unlocks = self.read("packages/engine/lib/src/unlock_files.dart")
        for text in ("_Paths.named(saves.root, 'unlocks')", "_unlockFormat = 1;",
                     f"_unlockMethods = {{'{locked.UNLOCK_HOW}'}}",
                     "'format': _unlockFormat,", "'unlocked': {"):
            self.assertIn(text, unlocks)
        saves = self.read("packages/engine/lib/save_files.dart")
        for text in ("directory = '$root/$caseId',", "name = 'save'",
                     "String get main => '$directory/$name.json';",
                     rf"r'[/\\]{locked.SAVE_NAME.pattern}$'"):
            self.assertIn(text, saves)
        self.assertEqual(locked.invented_id(), "fx_case")

    def test_ci_builds_the_apk_apart_and_runs_the_step_after_the_adtest(self):
        workflow = self.read(".github/workflows/android.yml")
        build = workflow.split("\n  adtest:\n")[1].split("\n  adtest-emulator:\n")[0]
        self.assertIn("tool/build_adtest_locked.py", build)
        self.assertIn("name: adtest-locked-apk-", build)
        emulator = workflow.split("\n  adtest-emulator:\n")[1].split("\n  emulator:\n")[0]
        self.assertLess(
            emulator.index("tool/emulator_adtest.py "),
            emulator.index("tool/emulator_adtest_locked.py "),
        )
        self.assertEqual(workflow.count("name: adtest-locked-apk-"), 2)


if __name__ == "__main__":
    unittest.main()
