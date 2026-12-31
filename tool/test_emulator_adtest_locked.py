import contextlib
import io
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


class JudgeTest(unittest.TestCase):
    def test_a_reward_that_lasts_is_proven(self):
        line = locked.judge(True, "earned", True, True)
        self.assertTrue(line.startswith("PROVEN:"), line)

    def test_no_reward_and_still_locked_is_not_proven(self):
        for result in ("unavailable", "dismissed", "failed", "restartNeeded", None):
            line = locked.judge(False, result, False, False)
            self.assertTrue(line.startswith("NOT PROVEN:"), line)
            self.assertIn(result or "no result", line)

    def fails(self, message, *args):
        with self.assertRaisesRegex(SmokeFailure, message):
            locked.judge(*args)

    def test_open_without_a_reward_fails(self):
        self.fails("without a reward", False, "earned", True, True)
        self.fails("without a reward", False, "dismissed", True, False)
        self.fails("after the restart", False, "dismissed", False, True)

    def test_a_reward_that_left_it_locked_fails(self):
        self.fails("stayed locked", True, None, False, False)

    def test_an_unlock_lost_by_the_restart_fails(self):
        self.fails("unlock lost", True, "earned", True, False)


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

    def run_drive(self, result, reward, open_now, open_after, configured=0):
        log, seen = [], []
        state = {"open": False}
        button = Screen(screen((locked.START, 200))).nodes[0]

        def start(phone, what):
            seen.append("start")
            if "no network" in what:
                state["open"] = open_after
                log.extend([adtest.CONFIGURE_TEXT] * configured)

        def watch(phone):
            seen.append("watch")
            state["open"] = open_now
            if reward:
                log.append(locked.REWARDED + " {}")
            return 0, result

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

    def test_earned_is_entered_only_after_the_offline_restart(self):
        seen, out = self.run_drive("earned", True, True, True)
        self.assertEqual(
            seen,
            ["network True", "start", "watch", "intro", "network False",
             "start", "intro"],
        )
        self.assertIn("locked case: PROVEN", out)

    def test_no_ad_passes_as_not_proven(self):
        out = self.run_drive("unavailable", False, False, False)[1]
        self.assertIn("locked case: NOT PROVEN", out)
        self.assertIn("::warning::", out)

    def test_wrong_and_lost_unlocks_fail(self):
        for case in (("dismissed", False, True, True), ("earned", True, True, False),
                     ("unavailable", False, False, True)):
            with self.subTest(case), self.assertRaises(SmokeFailure):
                self.run_drive(*case)

    def test_the_sdk_after_the_restart_fails(self):
        with self.assertRaisesRegex(SmokeFailure, "configured"):
            self.run_drive("earned", True, True, True, configured=1)


class SourcesTest(unittest.TestCase):
    def read(self, path):
        return (ROOT / path).read_text(encoding="utf-8")

    def test_the_labels_are_the_apps(self):
        # Adjacent literals are one string.
        strings = re.sub(r"'\s+'", "", self.read("app/lib/ui/strings.dart"))
        for label in (locked.LOCKED, locked.WATCH, locked.START, locked.INTRO,
                      locked.SKIP, locked.EVIDENCE, *locked.CARD_RESULTS):
            self.assertIn(f"'{label}'", strings, label)

    def test_the_reward_line_is_the_sdk_adapters(self):
        source = self.read(
            "app/android/app/src/ads/kotlin/ir/gameone/game_app/StoreAdsImpl.kt"
        )
        self.assertIn('"ad closed: rewarded=$rewarded', source)
        self.assertEqual(locked.REWARDED, "ad closed: rewarded=true")
        self.assertEqual(adtest.CONFIGURE_TAG, "GameAds")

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
