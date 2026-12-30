"""The run logic of lock_smoke.py on a fake app drawn as uiautomator dumps."""

import contextlib
import io
import json
import pathlib
import tempfile
import time
import unittest
from unittest import mock

import emulator_play as play
import emulator_smoke as smoke
import lock_smoke as lock
from test_emulator_play import button, dump, node

ROOT = pathlib.Path(__file__).resolve().parent.parent
FREE = "پروندهٔ آزاد"
L = lock.LABELS


class FakeApp:
    """Enough of the app for LockCheck. fault names one way it is wrong."""

    def __init__(self, fault=None):
        self.fault = fault
        self.screen, self.message, self.unlocked = "home", None, False
        self.stored, self.targets, self.ui = False, {}, ""
        self.played = False

    def draw(self):
        self.targets = {}
        parts = []

        def press(label, top, then):
            self.targets[(360, top + 20)] = then
            return button(label, top, top + 40)

        def card(title, top, open_case, locked):
            if locked:
                inside = node(L["caseLocked"], top, top + 40)
                if self.message:
                    inside += node(self.message, top + 40, top + 80)
                inside += press(L["unlockWithAd"], top + 100, "ad")
            else:
                inside = ""
                if title == lock.TITLE and self.message:
                    inside = node(self.message, top + 40, top + 80)
                inside += press(L["startCase"], top + 100, open_case)
            return node(f"{title}\nخلاصه", top, top + 200, inside)

        if self.screen == "home":
            parts.append(button(L["profileTitle"], 0, 50))
            locked = not (self.unlocked or self.fault == "never locked")
            parts.append(card(FREE, 100, "case", False))
            parts.append(card(lock.TITLE, 400, "case", locked))
        elif self.screen == "ad":
            parts.append(node(L["standInAd"], 0, 50))
            parts.append(press(L["standInAdFinish"], 100, "earned"))
            parts.append(press(L["standInAdClose"], 200, "dismissed"))
        else:
            parts.append(node(L["navEvidence"], 0, 50))
        self.ui = dump(*parts)
        return self.ui

    def leave_ad(self, earned):
        self.screen = "home"
        if earned or self.fault == "close unlocks":
            self.unlocked = True
            self.stored = self.fault != "not stored"
            self.message = L["caseUnlocked"]
        else:
            self.message = L["adDismissed"]

    # The parts of smoke.Phone that are used.
    def tap(self, point):
        then = self.targets[point]
        if then in ("earned", "dismissed"):
            self.leave_ad(then == "earned")
        elif then == "case" and self.fault == "free case shows an ad":
            self.screen = "ad"
        else:
            self.played = self.played or (self.unlocked and then == "case")
            self.screen = then

    def shell(self, *command, **_):
        if command == ("input", "keyevent", "4"):
            if self.screen == "ad":
                self.leave_ad(False)
            else:
                self.screen = "home"
        return ""

    def dump(self):
        return self.draw()

    def force_stop(self):
        self.screen, self.message = "home", None
        if (
            not self.stored
            or self.fault == "forgotten"
            or (self.fault == "locked again once played" and self.played)
        ):
            self.unlocked = False

    def new_launch(self):
        pass

    def check_alive(self):
        pass

    def screenshot(self, name):
        pass


class LockSmokeTest(unittest.TestCase):
    def check(self, fault=None):
        app = FakeApp(fault)
        app.attempt = mock.Mock(marks={"first-frame": 1, "library loaded": 2})
        player = play.Player(app, None, time.monotonic() + 3600)
        files = lambda: [f"{lock.UNLOCKS}.json"] if app.stored else []
        stored = json.dumps({"unlocked": {lock.CASE_ID: "rewarded_ad"}}).encode()
        clock = iter(range(0, 10**7, 5))
        with (
            mock.patch.object(smoke, "shell", app.shell),
            mock.patch.object(smoke, "start_app"),
            mock.patch.object(smoke, "adb_read", return_value=stored),
            mock.patch.object(lock, "unlock_files", files),
            mock.patch.object(time, "sleep"),
            mock.patch.object(time, "monotonic", lambda: next(clock)),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            lock.LockCheck(player, FREE).run()

    def test_a_right_app_passes(self):
        self.check()

    def test_each_fault_fails(self):
        for fault in (
            "never locked",
            "free case shows an ad",
            "close unlocks",
            "forgotten",
            "locked again once played",
            "not stored",
        ):
            with self.subTest(fault), self.assertRaises(smoke.SmokeFailure):
                self.check(fault)

    def test_a_card_holds_only_its_own_lines(self):
        screen = play.Screen(dump(
            node(f"{FREE}\nx", 0, 100, button("a", 0, 50)),
            node(f"{lock.TITLE}\ny", 100, 200, button("b", 100, 150)),
        ))
        self.assertEqual([n.lines[0] for n in lock.card(screen, FREE)], [FREE, "a"])

    def test_a_dump_with_a_node_without_bounds_is_not_read(self):
        whole = dump(
            node(f"{FREE}\nx", 0, 100, button("a", 0, 50)),
            node(f"{lock.TITLE}\ny", 100, 200, button("b", 100, 150)),
        )
        cut = whole.replace("<node ", '<node text="no bounds" /><node ', 1)
        self.assertNotEqual(cut, whole)
        self.assertEqual(lock.card(play.Screen(cut), FREE), [])
        self.assertEqual(lock.card(play.Screen(cut), lock.TITLE), [])

    def test_labels_are_those_of_the_app(self):
        strings = (ROOT / "app/lib/ui/strings.dart").read_text(encoding="utf-8")
        for name, label in L.items():
            self.assertRegex(strings, rf"static const {name} =\s*'{label}';")

    def test_the_lock_entry_goes_before_case_one(self):
        text = (ROOT / "app/pubspec.lock").read_text(encoding="utf-8")
        added = lock.add_to_lock(text)
        self.assertLess(
            added.index(lock.PACKAGE_NAME), added.index("case_nilan_folio:")
        )
        with self.assertRaises(ValueError):
            lock.add_to_lock(added.replace("  case_nilan_folio:\n", ""))


if __name__ == "__main__":
    unittest.main()
