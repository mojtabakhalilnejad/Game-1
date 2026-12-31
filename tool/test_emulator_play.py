import contextlib
import copy
import io
import pathlib
import re
import tempfile
import unittest
from unittest import mock
from xml.sax.saxutils import quoteattr

import emulator_play as play
import emulator_smoke as smoke

ROOT = pathlib.Path(__file__).resolve().parent.parent
CASE, TEXTS = play.load_case(play.DEFAULT_CASE)


def node(text="", top=0, bottom=100, children="", **flags):
    """One node of a uiautomator dump, 720 wide."""
    values = {"clickable": False, "checkable": False, "scrollable": False}
    values["enabled"] = True
    values.update(flags)
    cls = values.pop("cls", "android.view.View")
    attribute = "text" if cls.endswith("EditText") else "content-desc"
    # Android writes a newline in an attribute as &#10;.
    quoted = quoteattr(text, {"\n": "&#10;"})
    marks = " ".join(f'{k}="{str(v).lower()}"' for k, v in values.items())
    return (
        f'<node {attribute}={quoted} class="{cls}" {marks} '
        f'bounds="[0,{top}][720,{bottom}]">{children}</node>'
    )


def button(text, top=0, bottom=100):
    return node(text, top, bottom, clickable=True)


def dump(*nodes):
    return "<hierarchy>" + "".join(nodes) + "</hierarchy>"


def chat(*messages):
    """A chat list from y=100 to y=900 holding these messages."""
    lines = "".join(
        node(text, 100 + 100 * i, 200 + 100 * i) for i, text in enumerate(messages)
    )
    return node(top=100, bottom=900, scrollable=True, children=lines)


class FakePhone:
    """Shows screens[at]; on_command says where a command leads."""

    def __init__(self, screens, on_command=lambda at, command: at):
        self.screens, self.on_command = screens, on_command
        self.at, self.commands, self.dumps = 0, [], 0
        self.ui = ""

    def shell(self, *command, **_):
        self.commands.append(command)
        self.at = self.on_command(self.at, command)
        return ""

    def tap(self, point):
        self.shell("input", "tap", str(point[0]), str(point[1]))

    def dump(self):
        self.dumps += 1
        self.ui = self.screens[self.at]
        return self.ui

    def check_alive(self):
        pass

    def force_stop(self):
        self.shell("am", "force-stop", "app")

    def new_launch(self):
        pass

    def screenshot(self, name):
        pass


class PlayerCase(unittest.TestCase):
    def player(self, phone):
        clock = [0.0]

        def now():
            clock[0] += 1
            return clock[0]

        for patch in (
            mock.patch.object(play.time, "monotonic", now),
            mock.patch.object(play.time, "sleep"),
            mock.patch.object(play.smoke, "shell", phone.shell),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            patch.__enter__()
            self.addCleanup(patch.__exit__, None, None, None)
        return play.Player(phone, play.plan_route(CASE, TEXTS), 10_000)


class RouteTest(unittest.TestCase):
    def setUp(self):
        self.route = play.plan_route(CASE, TEXTS)

    def test_the_case_reaches_the_full_ending_through_every_puzzle(self):
        self.assertEqual(self.route.ending["kind"], "full")
        played = [s.puzzle["id"] for s in self.route.steps if s.kind == "puzzle"]
        self.assertEqual(sorted(played), sorted(p["id"] for p in CASE["puzzles"]))
        self.assertEqual(len(played), 5)

    def test_the_replies_that_raise_trust_are_chosen(self):
        chosen = {s.text for s in self.route.steps if s.kind == "choice"}
        raising = [
            option
            for n in CASE["nodes"]
            for option in n.get("options", [])
            if any(e.get("by", 0) > 0 for e in option.get("effects", []))
        ]
        self.assertTrue(raising)
        for option in raising:
            self.assertIn(self.route.text(option["text_key"]), chosen)

    def test_the_app_is_closed_in_a_chat_and_in_a_puzzle(self):
        chat_step = self.route.steps[self.route.chat_restart]
        self.assertEqual(chat_step.kind, "choice")
        self.assertGreater(len(chat_step.history), 3)
        self.assertTrue(chat_step.pictured)
        puzzle_step = self.route.steps[self.route.puzzle_restart]
        self.assertEqual(puzzle_step.puzzle["type"], "code")

    def test_edited_texts_need_no_change_here(self):
        texts = {key: f"متن {key}" for key in TEXTS}
        route = play.plan_route(CASE, texts)
        self.assertEqual(
            [s.node for s in route.steps], [s.node for s in self.route.steps]
        )

    def test_route_mistakes_are_found_without_a_device(self):
        def broken(change):
            case = copy.deepcopy(CASE)
            change(case, {n["id"]: n for n in case["nodes"]})
            with self.assertRaises(play.RouteError) as caught:
                play.plan_route(case, TEXTS)
            return str(caught.exception)

        def other_outcome(case, nodes):
            accusation = next(
                p for p in case["puzzles"] if p["type"] == "accusation"
            )
            accusation["outcomes"] = accusation["outcomes"][-1:]

        def skipped_puzzle(case, nodes):
            nodes["a_note3"]["next"] = "e_t1"

        def loop(case, nodes):
            nodes["c1_02"]["next"] = "c1_01"

        def untypable(case, nodes):
            code = next(p for p in case["puzzles"] if p["type"] == "code")
            code["solutions"] = ["۱۲ ۹۷"]

        self.assertIn("not the full ending", broken(other_outcome))
        self.assertIn("never opens", broken(skipped_puzzle))
        self.assertIn("no ending", broken(loop))
        self.assertIn("cannot be typed", broken(untypable))
        texts = dict(TEXTS)
        del texts["node.c1_01"]
        with self.assertRaises(play.RouteError):
            play.plan_route(CASE, texts)

    def test_the_wrong_code_is_never_the_right_one(self):
        for code in ("1297", "0000", "0"):
            self.assertNotEqual(play.wrong_code(code), code)
            self.assertEqual(len(play.wrong_code(code)), len(code))

    def test_dry_run(self):
        out = io.StringIO()
        with (
            mock.patch.object(play.sys, "argv", ["x", "--dry-run"]),
            contextlib.redirect_stdout(out),
        ):
            self.assertEqual(play.main(), 0)
        self.assertIn(f"ending: {self.route.ending['id']}", out.getvalue())


class LabelTest(unittest.TestCase):
    def test_labels_match_the_app(self):
        strings = (ROOT / "app/lib/ui/strings.dart").read_text(encoding="utf-8")
        for name, label in play.LABELS.items():
            # A long label is on the line after its name.
            self.assertRegex(
                strings, rf"static const {name} =\s+'{re.escape(label)}';"
            )
        for template, dart in (
            (play.SHOW_HINT, {"number": "$number", "total": "$total"}),
            (play.MOVE_UP, {"item": "$item"}),
        ):
            self.assertIn(f"'{template.format(**dart)}'", strings)


class ScreenTest(unittest.TestCase):
    def test_lines_without_direction_marks(self):
        screen = play.Screen(dump(button("ترانه\n\u2066متن\u2069")))
        self.assertIsNotNone(screen.line("متن"))
        self.assertIsNone(screen.line("مت"))
        self.assertTrue(screen.holds("مت"))

    def test_disabled_and_plain_nodes_are_not_buttons(self):
        screen = play.Screen(
            dump(node("a"), node("b", clickable=True, enabled=False))
        )
        self.assertIsNone(screen.button("a"))
        self.assertIsNone(screen.button("b"))

    def test_a_node_scrolled_out_of_its_list_is_not_reachable(self):
        inside = button("in", 200, 300) + button("out", 880, 1000)
        screen = play.Screen(
            dump(node(top=100, bottom=900, scrollable=True, children=inside))
        )
        self.assertTrue(screen.button("in").reachable)
        self.assertFalse(screen.button("out").reachable)

    def test_a_broken_dump_is_an_empty_screen(self):
        self.assertEqual(play.Screen("ERROR: could not get idle state").nodes, [])


class PlayerTest(PlayerCase):
    def test_dumps_again_only_after_doing_something(self):
        phone = FakePhone([dump(button("a"))])
        player = self.player(phone)
        player.look()
        player.look()
        self.assertEqual(phone.dumps, 1)
        player.tap(player.screen.button("a"))
        player.look()
        self.assertEqual(phone.dumps, 2)

    def test_scrolls_to_what_is_below(self):
        def lists(label):
            return dump(node(scrollable=True, bottom=900, children=button(label)))

        phone = FakePhone(
            [lists("first"), lists("wanted")],
            lambda at, command: 1 if command[1] == "swipe" else at,
        )
        found = self.player(phone).scroll_to("it", lambda s: s.button("wanted"))
        self.assertEqual(found.text, "wanted")

    def test_a_screen_that_never_changes_fails_with_its_texts(self):
        player = self.player(FakePhone([dump(node("what is there"))]))
        with self.assertRaises(smoke.SmokeFailure) as caught:
            player.go("a thing", lambda s: None)
        self.assertIn("does not change", str(caught.exception))
        self.assertIn("what is there", str(caught.exception))

    def test_the_time_limit_stops_it(self):
        player = self.player(FakePhone([dump(node("x"))]))
        player.deadline = 0
        with self.assertRaisesRegex(smoke.SmokeFailure, "ran out of time"):
            player.look()

    def test_types_with_the_keyboard_and_expects_persian_digits(self):
        def field(text):
            return dump(
                node(play.LABELS["puzzleTitle"]),
                node(text, 200, 300, cls="android.widget.EditText"),
            )

        phone = FakePhone(
            [field(""), field("۱۲۹۷")],
            lambda at, command: 1 if command[1] == "text" else at,
        )
        self.player(phone).type_code("1297")
        self.assertIn(("input", "text", "1297"), phone.commands)

    def test_a_field_showing_latin_digits_fails(self):
        field = node("1297", 200, 300, cls="android.widget.EditText")
        player = self.player(FakePhone([dump(field)]))
        with self.assertRaisesRegex(smoke.SmokeFailure, "۱۲۹۷"):
            player.type_code("1297")

    def test_a_missing_message_after_reopening_fails(self):
        player = self.player(FakePhone([dump(chat("x\nfirst"))]))
        step = play.Step("choice", "n", history=["first", "second"])
        with self.assertRaisesRegex(smoke.SmokeFailure, "1 of 2.*after\n?.*"):
            player.check_history(step, "after")

    def scrolling(self, moved_by):
        """A chat at its end which only swipes of these durations move."""

        def command(at, sent):
            return 1 if sent[1] == "swipe" and sent[-1] in moved_by else at

        phone = FakePhone([dump(chat("new")), dump(chat("old", "new"))], command)
        player = self.player(phone)
        seen = player.transcript()
        return player.defects, seen

    def test_a_chat_that_only_a_flick_scrolls_is_a_defect(self):
        defects, seen = self.scrolling({"80"})
        self.assertEqual(len(defects), 1)
        self.assertIn("old", seen)

    def test_a_chat_that_a_swipe_scrolls_is_not(self):
        self.assertEqual(self.scrolling({"600", "80"})[0], [])

    def test_a_chat_with_nothing_above_is_not(self):
        self.assertEqual(self.scrolling(set())[0], [])

    def test_a_step_that_did_not_happen_fails_the_run(self):
        player = self.player(FakePhone([dump()]))
        player.done = player.required() - {"picture"}
        with self.assertRaisesRegex(smoke.SmokeFailure, "picture"):
            player.check_complete()
        self.assertEqual(
            len(player.required()), 9 + len(CASE["puzzles"]), player.required()
        )
        player.done = player.required()
        player.check_complete()

    def test_a_picture_that_is_a_placeholder_fails(self):
        step = play.Step("choice", "n", pictured=["title"])
        screen = dump(
            button(play.LABELS["navEvidence"]),
            button("title"),
            button(play.LABELS["enlarge"]),
            node(play.LABELS["imageUnavailable"]),
        )
        player = self.player(FakePhone([screen]))
        with self.assertRaisesRegex(smoke.SmokeFailure, "placeholder"):
            player.look_at_evidence(step)
        self.assertNotIn("picture", player.done)


class IntroAndReportTest(PlayerCase):
    def test_the_introduction_is_read_and_passed_to_start(self):
        labels = play.LABELS
        screens = [
            dump(button(labels["startCase"])),
            dump(node(labels["introFirstTitle"]), button(labels["introNext"], 200, 300)),
            dump(node("page two"), button(labels["introNext"], 300, 400)),
            dump(button(labels["introStart"], 400, 500)),
            dump(node("the case")),
        ]
        phone = FakePhone(
            screens,
            lambda at, command: at + 1 if command[1] == "tap" else at,
        )
        player = self.player(phone)
        player.go("the case", lambda s: s.line("the case"))
        self.assertIn("intro", player.done)

    def test_an_old_build_without_one_starts_the_case_at_once(self):
        phone = FakePhone(
            [dump(button(play.LABELS["startCase"])), dump(node("the case"))],
            lambda at, command: 1 if command[1] == "tap" else at,
        )
        player = self.player(phone)
        player.go("the case", lambda s: s.line("the case"))
        self.assertNotIn("intro", player.done)

    def card(self, text, may_lack_score):
        player = self.player(FakePhone([dump(node(text))]))
        player.report_card(may_lack_score)
        return player.done

    def test_the_report_card_needs_a_total(self):
        self.assertIn("report card", self.card("۸۳ از ۱۰۰", False))
        for text in ("۲۵ از ۲۵", play.LABELS["reportOldVersion"]):
            with self.assertRaisesRegex(smoke.SmokeFailure, "total"):
                self.card(text, False)

    def test_an_older_game_may_say_it_has_none(self):
        self.assertNotIn(
            "report card", self.card(play.LABELS["reportOldVersion"], True)
        )
        with self.assertRaisesRegex(smoke.SmokeFailure, "total"):
            self.card("nothing", True)


class MainTest(unittest.TestCase):
    def run_main(self, play_effect, *argv):
        stdout, stderr = io.StringIO(), io.StringIO()
        with (
            tempfile.TemporaryDirectory() as out,
            mock.patch.object(
                play.sys, "argv", ["x", "--apk", "a", "--out", out, *argv]
            ),
            mock.patch.object(smoke, "use_emulator"),
            mock.patch.object(smoke, "_serial", "emulator-5554"),
            mock.patch.object(smoke.Phone, "wait_for_boot"),
            mock.patch.object(smoke, "adb", return_value=b""),
            mock.patch.object(play, "prepare"),
            mock.patch.object(play.subprocess, "Popen"),
            mock.patch.object(play.Player, "play", play_effect),
            mock.patch.object(play.time, "sleep"),
            contextlib.redirect_stdout(stdout),
            contextlib.redirect_stderr(stderr),
        ):
            code = play.main()
        return code, stdout.getvalue(), stderr.getvalue()

    def test_a_failure_is_printed_with_diagnostics(self):
        def broken(player):
            raise smoke.SmokeFailure("broken")

        code, out, err = self.run_main(broken)
        self.assertEqual(code, 1)
        self.assertIn("FAILED: broken", err)
        self.assertIn("--- pids seen, per launch ---", err)
        self.assertIn("result: FAILED", out)

    def test_a_defect_fails_a_finished_run(self):
        def finished(player):
            player.done = player.required()
            player.defects.append("a fault")

        code, out, err = self.run_main(finished)
        self.assertEqual(code, 1)
        self.assertIn("FAILED: a fault", err)

    def test_a_clean_run_passes(self):
        def finished(player):
            player.done = player.required()

        code, out, _ = self.run_main(finished)
        self.assertEqual(code, 0)
        self.assertIn("result: PASS", out)

    def test_the_flavor_names_the_package(self):
        self.addCleanup(smoke.use_flavor, "mock")
        for flavor, package in [(None, "mock"), ("bazaar", "bazaar")]:
            seen = []

            def finished(player):
                seen.append((player.phone.package, smoke.PACKAGE))
                player.done = player.required()

            argv = ["--flavor", flavor] if flavor else []
            code, _, _ = self.run_main(finished, *argv)
            self.assertEqual(code, 0)
            self.assertEqual(seen, [(smoke.PACKAGES[package],) * 2])


if __name__ == "__main__":
    unittest.main()
