import contextlib
import copy
import hashlib
import io
import os
import pathlib
import subprocess
import tempfile
import unittest
from unittest import mock

import emulator_play as play
import emulator_smoke as smoke
import test_device_guard as guard
import test_emulator_play as screens
import upgrade_check as upgrade

ROOT = pathlib.Path(__file__).resolve().parent.parent
REPO = "owner/repo"
CERT = "ab" * 32


def run(number, sha=None, **changes):
    return {
        "id": 100 + number,
        "run_number": number,
        "event": "push",
        "head_branch": "main",
        "conclusion": "success",
        "path": upgrade.WORKFLOW,
        "head_repository": {"full_name": REPO},
        "head_sha": sha or f"{number:040x}",
        **changes,
    }


def artifact(sha, **changes):
    return {"name": upgrade.ARTIFACT + sha, "expired": False, **changes}


class FindTest(unittest.TestCase):
    def find(self, runs, artifacts, number=20):
        def api(path):
            if "/workflows/android.yml/runs?" in path:
                return {"workflow_runs": runs}
            run_id = int(path.split("/runs/")[1].split("/")[0])
            return {"artifacts": artifacts.get(run_id, [])}

        return upgrade.find_previous(REPO, number, api)

    def test_the_newest_earlier_one(self):
        runs = [run(n) for n in (25, 20, 12, 11, 13)]
        all_of_them = {r["id"]: [artifact(r["head_sha"])] for r in runs}
        found = self.find(runs, all_of_them)
        self.assertEqual(found["run_id"], 113)
        self.assertEqual(found["name"], upgrade.ARTIFACT + f"{13:040x}")

    def test_a_run_started_by_hand_counts(self):
        one = run(12, event="workflow_dispatch")
        found = self.find([one], {one["id"]: [artifact(one["head_sha"])]})
        self.assertEqual(found["run_id"], 112)

    def test_pages_are_read_without_an_event_filter_until_one_is_found(self):
        pull_requests = [run(15, event="pull_request")] * upgrade.PER_PAGE
        good = run(12, event="workflow_dispatch")
        asked = []

        def api(path, last):
            if "/artifacts?" in path:
                return {"artifacts": [artifact(good["head_sha"])]}
            asked.append(path)
            self.assertNotIn("event=", path)
            self.assertIn("branch=main&status=success", path)
            page = int(path.rsplit("=", 1)[1])
            return {"workflow_runs": [good] if page == last else pull_requests}

        for last, pages, found in (
            (3, 3, True),
            (upgrade.RUN_PAGES, upgrade.RUN_PAGES, True),
            (upgrade.RUN_PAGES + 1, upgrade.RUN_PAGES, False),
        ):
            asked.clear()
            answer = upgrade.find_previous(REPO, 20, lambda p: api(p, last))
            self.assertEqual(answer is not None, found, last)
            self.assertEqual(len(asked), pages)

    def test_an_expired_artifact_is_not_checked_never_a_pass(self):
        one = run(2)

        def api(path):
            if "/artifacts?" in path:
                return {"artifacts": [artifact(one["head_sha"], expired=True)]}
            return {"workflow_runs": [one]}

        with tempfile.TemporaryDirectory() as temporary:
            top = pathlib.Path(temporary)
            env = {
                "GITHUB_REPOSITORY": REPO,
                "GITHUB_RUN_NUMBER": "3",
                "GITHUB_OUTPUT": str(top / "output"),
                "GITHUB_STEP_SUMMARY": str(top / "summary"),
            }
            real, out = upgrade.find_previous, io.StringIO()
            with (
                mock.patch.dict(os.environ, env),
                mock.patch.object(
                    upgrade, "find_previous", lambda r, n: real(r, n, api)
                ),
                contextlib.redirect_stdout(out),
            ):
                self.assertEqual(upgrade.main(["find"]), 0)
            self.assertEqual((top / "output").read_text(), "found=false\n")
            for text in (out.getvalue(), (top / "summary").read_text()):
                self.assertIn("NOT checked", text)
                self.assertNotIn("PASS", text)

    def test_runs_that_never_count(self):
        for changes in (
            {"event": "pull_request"},
            {"event": "schedule"},
            {"event": "workflow_dispatch", "head_branch": "other"},
            {"head_branch": "other"},
            {"head_repository": {"full_name": "attacker/fork"}},
            {"head_repository": None},
            {"conclusion": "failure"},
            {"path": ".github/workflows/other.yml"},
            {"head_sha": "x\nfound=true"},
        ):
            bad = run(12, **changes)
            found = self.find([bad], {bad["id"]: [artifact(bad["head_sha"])]})
            self.assertIsNone(found, changes)

    def test_only_the_runs_own_artifact_name(self):
        one = run(12)
        for listed in (
            [],
            [artifact("f" * 40)],
            [artifact(one["head_sha"] + "-x")],
            [artifact(one["head_sha"], expired=True)],
        ):
            self.assertIsNone(self.find([one], {one["id"]: listed}), listed)

    def test_no_earlier_build_is_said_and_is_no_pass(self):
        with tempfile.TemporaryDirectory() as temporary:
            top = pathlib.Path(temporary)
            env = {
                "GITHUB_REPOSITORY": REPO,
                "GITHUB_RUN_NUMBER": "1",
                "GITHUB_OUTPUT": str(top / "output"),
                "GITHUB_STEP_SUMMARY": str(top / "summary"),
            }
            out = io.StringIO()
            with (
                mock.patch.dict(os.environ, env),
                mock.patch.object(upgrade, "find_previous", return_value=None),
                contextlib.redirect_stdout(out),
            ):
                self.assertEqual(upgrade.main(["find"]), 0)
            self.assertEqual((top / "output").read_text(), "found=false\n")
            self.assertIn("no earlier build, upgrade NOT checked", out.getvalue())
            self.assertIn("NOT checked", (top / "summary").read_text())
            self.assertNotIn("PASS", out.getvalue())

    def test_an_api_failure_is_a_failure_not_no_build(self):
        env = {"GITHUB_REPOSITORY": REPO, "GITHUB_RUN_NUMBER": "3"}
        with (
            mock.patch.dict(os.environ, env),
            mock.patch.object(
                upgrade, "find_previous", side_effect=upgrade.Failed("403")
            ),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            self.assertEqual(upgrade.main(["find"]), 1)


class CompareTest(unittest.TestCase):
    def compare(self, old=CERT, new=CERT, codes=(4005, 4006)):
        values = {"old": (old, codes[0]), "new": (new, codes[1])}
        with (
            mock.patch.object(
                upgrade.sign_mock, "signer", lambda apk: (values[apk][0], [])
            ),
            mock.patch.object(
                upgrade.sign_mock,
                "badging",
                lambda apk: (smoke.PACKAGE, values[apk][1], "0.1.0"),
            ),
        ):
            return upgrade.compare_builds("old", "new", CERT)

    def test_same_key_and_higher_code(self):
        self.assertTrue(self.compare())

    def test_rotated_key_cannot_be_checked(self):
        self.assertFalse(self.compare(old="cd" * 32))

    def test_failures(self):
        with self.assertRaisesRegex(upgrade.Failed, "certificate"):
            self.compare(new="cd" * 32)
        for codes in ((4006, 4006), (4007, 4006)):
            with self.assertRaisesRegex(upgrade.Failed, "versionCode"):
                self.compare(codes=codes)


class RehearsalRunTest(unittest.TestCase):
    def test_two_signers_fail_a_rehearsal_and_are_unchecked_otherwise(self):
        for options, code, words in (
            ([], 0, "NOT checked"),
            (["--rehearsal"], 1, "FAILED: REHEARSAL"),
        ):
            out = io.StringIO()
            with (
                tempfile.TemporaryDirectory() as temporary,
                mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": ""}),
                mock.patch.object(upgrade.smoke, "use_emulator"),
                mock.patch.object(upgrade.sign_mock, "expected_certificate"),
                mock.patch.object(upgrade, "compare_builds", return_value=False),
                contextlib.redirect_stdout(out),
                contextlib.redirect_stderr(out),
            ):
                argv = ["run", "--old", "a", "--new", "b", "--old-source", str(ROOT),
                        "--out", temporary, *options]  # fmt: skip
                self.assertEqual(upgrade.main(argv), code)
            self.assertIn(words, out.getvalue())
            self.assertNotIn("PASS", out.getvalue())


class Device:
    """A fake of the device's answers around one update."""

    def __init__(self):
        self.commands = []
        self.updated = False
        self.after = {}
        self.save = b"save"

    def shell(self, *command, **_):
        self.commands.append(("shell", *command))
        now = {"code": 4005, "installed": "2026-12-30 01:00:00", "user": 10050,
               "save": self.save, "inode": "7"}  # fmt: skip
        if self.updated:
            now.update({"code": 4006, **self.after})
        self.now = now
        if command[:2] == ("dumpsys", "package"):
            return (
                f"  userId={now['user']}\n    versionCode={now['code']} minSdk=24\n"
                f"    firstInstallTime={now['installed']}\n"
            )
        if command[0] == "find":
            return f"{upgrade.SAVES}/case.json"
        if command[0] == "ls":
            return f"{now['inode']} {upgrade.DATA}"
        return ""

    def adb(self, *args, **_):
        self.commands.append(args)
        if args[0] == "install":
            self.updated = "-r" in args
            return b"Success"
        if args[:2] == ("exec-out", "cat"):
            return self.now["save"]
        return b""


class SavesReadTest(unittest.TestCase):
    """The reads of the saves through a fake adb that loses commands."""

    def saves(self, lose):
        data = b"\x00save\xff\n"
        ran, left = [], dict(lose)

        def adb(args, **kwargs):
            command = args[3:]
            ran.append(command)
            name = command[1]
            if left.get(name):
                left[name] -= 1
                return subprocess.CompletedProcess(args, 255, b"", b"")
            out = {
                "find": f"{upgrade.SAVES}/case.json\n".encode(),
                "cat": data,
                "ls": f"7 {upgrade.DATA}\n".encode(),
            }[name]
            return subprocess.CompletedProcess(args, 0, out, b"")

        printed = io.StringIO()
        with (
            mock.patch.object(smoke, "_serial", "emulator-5554"),
            mock.patch.object(smoke, "unanswered", []),
            mock.patch.object(smoke, "use_emulator"),
            mock.patch.object(smoke.time, "sleep"),
            mock.patch.object(smoke.subprocess, "run", side_effect=adb),
            contextlib.redirect_stdout(printed),
        ):
            found = upgrade.saved_files()
        self.assertEqual(
            found["files"],
            {f"{upgrade.SAVES}/case.json": hashlib.sha256(data).hexdigest()},
        )
        return [c[1] for c in ran], printed.getvalue()

    def test_a_lost_find_cat_or_ls_is_asked_again(self):
        ran, printed = self.saves({"find": 1, "cat": 1, "ls": 1})
        self.assertEqual(ran, ["find", "find", "cat", "cat", "ls", "ls"])
        self.assertEqual(printed.count("ADB-RETRY"), 3)

    def test_empty_or_invalid_answers_fail(self):
        good = {
            "find": f"{upgrade.SAVES}/case.json\n",
            "cat": "save",
            "ls": f"7 {upgrade.DATA}\n",
        }
        for name, said, reason in (
            ("find", "", "no saved game"),
            ("find", "find: No such file or directory\n", "no saved game"),
            ("ls", "", "no inode"),
            ("ls", "ls: error\n", "no inode"),
            ("dumpsys", "", "names no code"),
            ("dumpsys", "Unable to find package\n", "names no code"),
        ):
            answers = {**good, name: said}

            def adb(args, **kwargs):
                return subprocess.CompletedProcess(
                    args, 0, answers[args[4]].encode(), b""
                )

            read = upgrade.package_state if name == "dumpsys" else upgrade.saved_files
            with (
                mock.patch.object(smoke, "_serial", "emulator-5554"),
                mock.patch.object(smoke.subprocess, "run", side_effect=adb),
                self.assertRaisesRegex(upgrade.Failed, reason, msg=(name, said)),
            ):
                read()

    def test_a_find_that_stays_silent_fails_and_is_no_empty_save(self):
        with self.assertRaisesRegex(smoke.SmokeFailure, "find .*asked 3 times"):
            self.saves({"find": 3})


class UpgradeTest(unittest.TestCase):
    def setUp(self):
        self.device = Device()
        self.route = play.plan_route(*play.load_case(play.DEFAULT_CASE))
        self.player = mock.MagicMock()
        self.player.done = {s.puzzle["id"] for s in self.route.steps if s.puzzle}
        self.player.done.add("ending")
        for patch in (
            mock.patch.object(upgrade.smoke, "shell", self.device.shell),
            mock.patch.object(upgrade.smoke, "adb", self.device.adb),
            mock.patch.object(upgrade.play, "Player", return_value=self.player),
            mock.patch.object(upgrade, "installed_certificate", return_value=CERT),
            mock.patch.object(upgrade, "look_at_state"),
            mock.patch.object(upgrade, "reopen"),
            mock.patch.object(upgrade.time, "sleep"),
            # In CI this would put a pass of the fake device in the job summary.
            mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": ""}),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def check(self, rehearsal=False):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            upgrade.check_upgrade(
                mock.MagicMock(), "old.apk", "new.apk", self.route,
                dict(play.LABELS), self.route, pathlib.Path("."), rehearsal,
            )  # fmt: skip
        return out.getvalue()

    def test_stop_in_the_middle_update_in_place_and_finish(self):
        said = self.check()
        self.assertIn("PASS, versionCode 4005 to 4006", said)
        installs = [c for c in self.device.commands if c[0] in ("install", "uninstall")]
        self.assertEqual(
            installs,
            [("uninstall", smoke.PACKAGE), ("install", "old.apk"),
             ("install", "-r", "new.apk")],
        )  # fmt: skip
        stop = upgrade.middle_step(self.route)
        self.assertGreaterEqual(stop, len(self.route.steps) // 2)
        self.assertEqual(
            self.player.play_steps.call_args_list,
            [
                mock.call(0, stop, restarts=False),
                mock.call(stop, len(self.route.steps), restarts=False),
            ],
        )
        self.player.ending.assert_called_once_with(False)
        self.assertIn("0 added items checked for absence", said)
        self.assertEqual(
            upgrade.look_at_state.call_args.kwargs["added"], ([], [])
        )

    def test_after_the_update_only_what_was_played_is_expected(self):
        # The new case says more, and shows a picture, before the resume point.
        case, texts = play.load_case(play.DEFAULT_CASE)
        added = copy.deepcopy(case)
        nodes = {n["id"]: n for n in added["nodes"]}
        start = added["case"]["start_node"]
        added["evidence"].append(
            {**added["evidence"][0], "id": "ev_later", "title_key": "t.later"}
        )
        added["nodes"].append(
            {"id": "n_later", "type": "message", "text_key": "t.later",
             "thread": nodes[start]["thread"], "from": nodes[start]["from"],
             "effects": [{"add_evidence": "ev_later"}], "next": start}
        )  # fmt: skip
        added["case"]["start_node"] = "n_later"
        new = play.plan_route(added, {**texts, "t.later": "later"})
        kept = play.plan_route(case, {**texts, "t.later": "later"})
        with contextlib.redirect_stdout(io.StringIO()):
            upgrade.check_upgrade(
                mock.MagicMock(), "old.apk", "new.apk", self.route,
                dict(play.LABELS), new, pathlib.Path("."), kept_route=kept,
            )  # fmt: skip
        stop = upgrade.middle_step(self.route)
        resumed = upgrade.reopen.call_args.args[1]
        self.assertIn("later", new.steps[stop].history)
        self.assertEqual(resumed.history, self.route.steps[stop].history)
        self.assertEqual(resumed.pictured, self.route.steps[stop].pictured)
        self.assertEqual(upgrade.look_at_state.call_args.args[1], resumed)

    def test_a_rehearsal_does_not_read_as_the_real_pass(self):
        with tempfile.TemporaryDirectory() as temporary:
            summary = pathlib.Path(temporary) / "summary"
            with mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(summary)}):
                said = self.check(rehearsal=True)
            for text in (said, summary.read_text()):
                self.assertIn("REHEARSAL with a throwaway key", text)
                self.assertNotIn("PASS", text)
                self.assertNotIn("Upgrade check:", text)

    def test_anything_lost_or_replaced_fails(self):
        for change, reason in (
            ({"code": 4005}, "versionCode"),
            ({"installed": "2026-12-30 02:00:00"}, "not an update in place"),
            ({"user": 10051}, "not an update in place"),
            ({"save": b"new game"}, "saved game changed"),
            ({"inode": "8"}, "saved game changed"),
        ):
            self.device.updated, self.device.after = False, change
            with self.assertRaisesRegex(upgrade.Failed, reason):
                self.check()

    def test_an_unfinished_game_fails(self):
        self.player.done = set()
        self.player.fail.side_effect = upgrade.Failed("not done")
        with self.assertRaisesRegex(upgrade.Failed, "not done"):
            self.check()

    def test_the_resume_point_is_the_same_visit_of_the_node(self):
        stop = upgrade.middle_step(self.route)
        self.assertEqual(upgrade.same_step(self.route, stop, self.route), stop)


class ReopenTest(screens.PlayerCase):
    def test_an_offer_to_start_again_is_a_lost_save(self):
        home = screens.dump(
            screens.button(play.LABELS["continueCase"]),
            screens.button(play.LABELS["startCase"], 200, 300),
        )
        phone = screens.FakePhone([home])
        player = self.player(phone)
        player.launch = lambda: None
        with self.assertRaisesRegex(smoke.SmokeFailure, "save is lost"):
            upgrade.reopen(player, None)


class StateTest(screens.PlayerCase):
    def test_leaves_the_chat_for_the_tabs_and_returns_to_the_messages(self):
        """Screens as in the app: the tabs are not on the chat."""
        title, labels = "piece", play.LABELS
        tabs = (
            screens.button(labels["navMessages"], 900, 1000),
            screens.button(labels["navEvidence"], 1000, 1100),
        )
        chat = screens.dump(screens.chat("one", "two"))
        shown = {
            "chat": chat,
            "messages": screens.dump(*tabs),
            "evidence": screens.dump(screens.button(title), *tabs),
        }
        order = list(shown)

        def on_command(at, command):
            here = order[at]
            if command[:3] == ("input", "keyevent", "4"):
                self.assertEqual(here, "chat")
                return order.index("messages")
            if command[:2] == ("input", "tap"):
                y = int(command[3])
                return order.index("evidence" if y > 1000 else "messages")
            return at

        phone = screens.FakePhone([shown[n] for n in order], on_command)
        player = self.player(phone)
        player.offered = lambda step: None
        player.check_history = lambda step, when: None
        step = play.Step("choice", "n", history=["one"], pictured=[title])
        upgrade.look_at_state(player, step, "before the update")
        self.assertEqual(order[phone.at], "messages")


class AbsenceTest(screens.PlayerCase):
    """After the update: what the new case added before the save is not there."""

    def look(self, chat, older=(), added=((), ()), history=("kept one",)):
        """A chat, and an evidence list whose end shows only after a swipe."""
        labels = play.LABELS
        tabs = (
            screens.button(labels["navMessages"], 900, 1000),
            screens.button(labels["navEvidence"], 1000, 1100),
        )

        def evidence(*titles):
            cards = "".join(
                screens.button(f"{t}\nkind", 100 + 100 * i, 200 + 100 * i)
                for i, t in enumerate(titles)
            )
            area = screens.node(top=100, bottom=800, scrollable=True, children=cards)
            return screens.dump(area, *tabs)

        shown = [
            screens.dump(screens.chat(*chat)),
            screens.dump(*tabs),
            evidence("newest"),
            evidence("oldest", *older),
        ]

        def on_command(at, command):
            if command[:3] == ("input", "keyevent", "4"):
                return 1
            if command[:2] == ("input", "tap"):
                return 2 if int(command[3]) > 1000 else 1
            if command[:2] == ("input", "swipe") and at >= 2:
                down = int(command[3]) > int(command[5])
                return 3 if down else 2
            return at

        player = self.player(screens.FakePhone(shown, on_command))
        player.offered = lambda step: None
        step = play.Step(
            "choice", "n", history=list(history), pictured=["newest", "oldest"]
        )
        upgrade.look_at_state(player, step, "after the update", added=added)

    def test_passes_when_absent(self):
        # The title may be said in the chat; only the list must not have it.
        self.look(["kept one", "piece"], added=(["new one"], ["piece"]))

    def test_a_new_message_that_shows_fails(self):
        with self.assertRaisesRegex(smoke.SmokeFailure, "message added.*new one"):
            self.look(["sender\nnew one", "kept one"], added=(["new one"], []))

    def test_a_new_title_at_the_far_end_of_the_list_fails(self):
        with self.assertRaisesRegex(smoke.SmokeFailure, "evidence added.*piece"):
            self.look(["kept one"], older=["piece"], added=([], ["piece"]))

    def test_nothing_new_is_no_failure(self):
        self.look(["kept one"], older=["piece"])

    def test_a_new_text_inside_a_kept_one_is_no_alarm(self):
        kept = ["yes, at once"]
        self.look(["sender\nyes, at once"], added=(["yes"], []), history=kept)
        with self.assertRaisesRegex(smoke.SmokeFailure, "message added"):
            self.look(
                ["yes, at once", "yes"], added=(["yes"], []), history=kept
            )

    def test_a_new_text_around_a_kept_one_is_seen(self):
        with self.assertRaisesRegex(smoke.SmokeFailure, "message added"):
            self.look(["yes", "yes, at once"], added=(["yes, at once"], []),
                      history=["yes"])  # fmt: skip

    def test_a_kept_piece_that_is_gone_fails(self):
        with self.assertRaisesRegex(smoke.SmokeFailure, "'oldest' is not in"):
            with mock.patch.object(play.Player, "swipe"):
                self.look(["kept one"])


class AddedByCaseOneTest(unittest.TestCase):
    def test_the_opening_messages_and_their_picture_are_what_was_added(self):
        """The case as it was before 0.4.0's new opening: without those nodes."""
        case, texts = play.load_case(play.DEFAULT_CASE)
        old = copy.deepcopy(case)
        added = ["c1_w1", "c1_w2", "c1_w3"]
        nodes = {n["id"]: n for n in old["nodes"]}
        for node in old["nodes"]:
            if node.get("next") == added[0]:
                node["next"] = nodes[added[-1]]["next"]
        old["nodes"] = [n for n in old["nodes"] if n["id"] not in added]
        old["evidence"] = [
            e for e in old["evidence"] if e["id"] != "ev_painting_wall"
        ]
        new_route = play.plan_route(case, texts)
        old_route = play.plan_route(old, texts)
        stop = upgrade.middle_step(old_route)
        resume = upgrade.same_step(old_route, stop, new_route)
        messages, titles = upgrade.added_items(
            new_route.steps[resume], old_route.steps[stop]
        )
        self.assertEqual(
            messages, [play.clean(texts[f"node.{ident}"]) for ident in added]
        )
        self.assertEqual(titles, ["تابلوی گل\u200cومرغ"])


class LabelTest(unittest.TestCase):
    def test_the_old_builds_labels_are_used_and_then_put_back(self):
        names = upgrade.old_labels(ROOT)
        self.assertEqual(names, play.LABELS)
        before = dict(play.LABELS)
        with upgrade.labels({**names, "startCase": "old"}):
            self.assertEqual(play.LABELS["startCase"], "old")
        self.assertEqual(play.LABELS, before)


class ScoredAlikeTest(unittest.TestCase):
    def test_a_total_is_expected_only_after_an_update_of_the_same_versions(self):
        case, _ = play.load_case(play.DEFAULT_CASE)
        older = copy.deepcopy(case)
        older["case"]["version"] = "0.0.1"
        self.assertTrue(upgrade.scored_alike(ROOT, case, case))
        self.assertFalse(upgrade.scored_alike(ROOT, older, case))
        # A sparse checkout without the engine: nothing is known.
        with tempfile.TemporaryDirectory() as temporary:
            empty = pathlib.Path(temporary)
            self.assertFalse(upgrade.scored_alike(empty, case, case))


class GuardTest(guard.FakeAdbCase):
    def test_a_phone_is_never_touched(self):
        self.configure({guard.USB: guard.phone()})
        argv = [
            "run", "--old", "a.apk", "--new", "b.apk", "--old-source", str(ROOT),
            "--out", str(self.dir / "out"), "--serial", guard.USB,
        ]  # fmt: skip
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(upgrade.main(argv), 1)
        self.assertEqual(self.calls(), [])


if __name__ == "__main__":
    unittest.main()
