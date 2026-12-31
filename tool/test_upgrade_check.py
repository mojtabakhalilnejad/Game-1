import contextlib
import copy
import hashlib
import io
import json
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

CASE_ID = play.load_case(play.DEFAULT_CASE)[0]["case"]["id"]
SAVE = f"{upgrade.SAVES}/{CASE_ID}/save.json"
TEXTS = upgrade.record_texts(play.ROOT)


def expect(kind=upgrade.NO_RUN_ID, old_format=1):
    return upgrade.Expectation(kind, old_format, 2, CASE_ID, TEXTS)


def save(version, run_id=None):
    body = {"save_version": version}
    if version > 1:
        body["run_id"] = run_id
    return json.dumps(body).encode()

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

    def test_the_old_build_needs_no_flavor_marker(self):
        # An older mock APK has none: no APK's manifest is judged here.
        judged = AssertionError("the manifest was checked")
        with (
            mock.patch.object(
                upgrade.sign_mock.check_apk_manifest, "problems_in",
                side_effect=judged,
            ),
            mock.patch.object(
                upgrade.sign_mock, "check_identity", side_effect=judged
            ),
        ):  # fmt: skip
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


class RehearsalCertificateTest(unittest.TestCase):
    def test_each_mode_reads_its_own_certificate_and_refuses_the_others(self):
        own = {"MOCK_CERT_SHA256": CERT}
        rehearsal = {"REHEARSAL_CERT_SHA256": CERT}
        fixed = {"REHEARSAL_CERT_SHA256": upgrade.sign_mock.MOCK_CERT}
        for env, options, words in (
            (own, ["--rehearsal"], "refuses to run with MOCK_CERT_SHA256"),
            (own | rehearsal, ["--rehearsal"], "refuses to run"),
            (rehearsal, [], "refuses to run with REHEARSAL_CERT_SHA256"),
            (own | rehearsal, [], "refuses to run"),
            (fixed, ["--rehearsal"], "fixed mock certificate"),
            ({}, ["--rehearsal"], "REHEARSAL_CERT_SHA256 is unset"),
        ):
            out = io.StringIO()
            with (
                tempfile.TemporaryDirectory() as temporary,
                mock.patch.dict(os.environ, env, clear=True),
                mock.patch.object(upgrade.smoke, "use_emulator"),
                mock.patch.object(upgrade, "compare_builds") as compare,
                contextlib.redirect_stderr(out),
            ):
                argv = ["run", "--old", "a", "--new", "b", "--old-source", str(ROOT),
                        "--out", temporary, *options]  # fmt: skip
                self.assertEqual(upgrade.main(argv), 1, env)
            self.assertIn(words, out.getvalue())
            compare.assert_not_called()


class FlavorTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(upgrade.use_flavor, "mock")

    def test_the_default_is_mock(self):
        self.assertEqual(smoke.PACKAGE, "ir.gameone.game_app.mock")
        self.assertEqual(upgrade.SAVES, f"/data/data/{smoke.PACKAGE}/no_backup/saves")

    def test_the_allow_list_holds_the_chosen_package_only(self):
        mock_id, store_id = smoke.PACKAGES["mock"], smoke.PACKAGES["bazaar"]

        def reads(package):
            data = f"/data/data/{package}"
            return (
                ("shell", "dumpsys", "package", package),
                ("shell", "pm", "path", package),
                ("shell", "find", f"{data}/no_backup/saves", "-type", "f"),
                ("shell", "ls", "-d", "-i", data),
                ("exec-out", "cat", f"{data}/no_backup/saves/case.json"),
                ("pull", f"/data/app/~~a==/{package}-b==/base.apk", "installed.apk"),
            )

        for flavor, own, other in (
            ("mock", mock_id, store_id),
            ("bazaar", store_id, mock_id),
            ("myket", store_id, mock_id),
        ):
            upgrade.use_flavor(flavor)
            self.assertEqual(upgrade.DATA, f"/data/data/{own}")
            for command in reads(own):
                smoke.require_read(command)
            for command in (*reads(other), *reads("*"), *reads(".*")):
                with self.assertRaises(ValueError, msg=(flavor, command)):
                    smoke.require_read(command)
            self.assertEqual(smoke.Phone(pathlib.Path(".")).package, own)

    def test_a_store_flavor_needs_a_rehearsal(self):
        for argv in (
            ["run", "--flavor", "bazaar"],
            ["run", "--flavor", "myket", "--old", "a", "--new", "b"],
            ["find", "--flavor", "bazaar"],
            ["find", "--flavor", "bazaar", "--rehearsal"],
            ["run", "--rehearsal", "--flavor", "other"],
        ):
            with (
                mock.patch.object(upgrade, "run") as run_,
                mock.patch.object(upgrade, "find") as find_,
                contextlib.redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit),
            ):
                upgrade.main(argv)
            run_.assert_not_called()
            find_.assert_not_called()

    def test_a_rehearsal_takes_a_store_flavor(self):
        argv = ["run", "--rehearsal", "--flavor", "bazaar", "--old", "a",
                "--new", "b", "--old-source", "c", "--out", "d"]  # fmt: skip
        with mock.patch.object(upgrade, "run", return_value=0):
            self.assertEqual(upgrade.main(argv), 0)
        self.assertEqual(smoke.PACKAGE, "ir.baazistudio.lastvisit")


class Device:
    """A fake of the device's answers around one update."""

    def __init__(self):
        self.commands = []
        self.updated = False
        self.after = {}
        self.save = save(1)
        # What the new build has written by the ending.
        self.ended = save(2)
        self.finished = False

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
            return SAVE
        if command[0] == "ls":
            return f"{now['inode']} {upgrade.DATA}"
        return ""

    def adb(self, *args, **_):
        self.commands.append(args)
        if args[0] == "install":
            self.updated = "-r" in args
            return b"Success"
        if args[:2] == ("exec-out", "cat"):
            return self.ended if self.finished else self.now["save"]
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
            mock.patch.object(upgrade, "check_record"),
            mock.patch.object(upgrade.time, "sleep"),
            # In CI this would put a pass of the fake device in the job summary.
            mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": ""}),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def check(self, rehearsal=False, expected=None):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            upgrade.check_upgrade(
                mock.MagicMock(), "old.apk", "new.apk", self.route,
                dict(play.LABELS), self.route, pathlib.Path("."), rehearsal,
                expect=expected or expect(),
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
                expect=expect(),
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
            ({"save": save(1) + b" "}, "saved game changed"),
            ({"inode": "8"}, "saved game changed"),
        ):
            self.device.updated, self.device.after = False, change
            with self.assertRaisesRegex(upgrade.Failed, reason):
                self.check()

    def test_the_record_is_checked_after_the_ending(self):
        self.check()
        upgrade.check_record.assert_called_once()
        self.assertEqual(upgrade.check_record.call_args.args[2:], (expect(), None))

    def test_a_run_id_of_the_old_save_is_handed_on(self):
        self.device.save = save(2, "run-1")
        expected = expect(upgrade.COUNTED, 2)
        self.check(expected=expected)
        self.assertEqual(upgrade.check_record.call_args.args[3], "run-1")

    def test_an_old_save_unlike_its_source_fails(self):
        for old, expected in (
            (save(2, "run-1"), expect()),
            (save(1), expect(upgrade.COUNTED, 2)),
            (save(2, None), expect(upgrade.COUNTED, 2)),
        ):
            self.device.updated, self.device.save = False, old
            with self.assertRaisesRegex(upgrade.Failed, "--old-source writes"):
                self.check(expected=expected)

    def test_a_save_rewritten_by_the_first_start_fails(self):
        def reopened(*_):
            self.device.finished = True

        upgrade.reopen.side_effect = reopened
        with self.assertRaisesRegex(upgrade.Failed, "at the first start"):
            self.check()

    def test_an_unfinished_game_fails(self):
        self.player.done = set()
        self.player.fail.side_effect = upgrade.Failed("not done")
        with self.assertRaisesRegex(upgrade.Failed, "not done"):
            self.check()

    def test_the_resume_point_is_the_same_visit_of_the_node(self):
        stop = upgrade.middle_step(self.route)
        self.assertEqual(upgrade.same_step(self.route, stop, self.route), stop)


def logged(tag, message):
    return f"12-31 02:16:15.161  1623  1651 W {tag}: {message}"


class HungInstallTest(unittest.TestCase):
    """install() over a fake subprocess.run, through the real adb()."""

    SERIAL = "emulator-5554"
    ERROR = "adb install -r new.apk: no answer in 300 s"
    REPORT = [
        ["get-state"],
        ["logcat", "-d", "-v", "threadtime"],
        ["shell", "dumpsys", "package", "installs"],
        ["shell", "dumpsys", "package", smoke.PACKAGE],
        ["shell", "df", "-k", "/data"],
    ]

    def install(self, answer, install=None):
        """(calls, stderr, error). answer(command) is bytes, an exit code, a result or
        an exception, for the report's commands; install is for the install."""
        calls, printed, error = [], io.StringIO(), None

        def ran(line, timeout, **_):
            self.assertEqual(line[:3], ["adb", "-s", self.SERIAL])
            command = line[3:]
            calls.append(command)
            if command[0] == "install":
                said = install or subprocess.TimeoutExpired(line, timeout)
            else:
                self.assertLessEqual(timeout, upgrade.HANG_SECONDS)
                said = answer(command)
            if isinstance(said, BaseException):
                raise said
            if isinstance(said, subprocess.CompletedProcess):
                return said
            if isinstance(said, int):
                return subprocess.CompletedProcess(line, said, b"", b"broken")
            return subprocess.CompletedProcess(line, 0, said, b"")

        with (
            mock.patch.object(smoke, "_serial", self.SERIAL),
            mock.patch.object(smoke.subprocess, "run", side_effect=ran),
            contextlib.redirect_stderr(printed),
        ):
            try:
                upgrade.install("new.apk", "-r")
            except smoke.SmokeFailure as raised:
                error = raised
        return calls, printed.getvalue(), error

    def test_a_hang_is_reported_and_fails_with_the_same_error(self):
        answers = {
            "get-state": b"device\n",
            "logcat": f"{logged('PackageManager', 'scanning')}\n"
            f"{logged('flutter ', 'other')}\n".encode(),
            "installs": b"noise\n  Active install sessions:\n    Session 7:\n",
            smoke.PACKAGE: b"  secret\n  versionCode=4005 minSdk=24\n"
            b"  lastUpdateTime=2026-12-30 01:00:00\n",
            "/data": b"/dev/block/vdc 900 100 800 2% /data\n",
        }

        def answer(command):
            return answers.get(command[-1], answers.get(command[0]))

        calls, said, error = self.install(answer)
        self.assertIs(type(error), smoke.TimedOut)
        self.assertEqual(str(error), self.ERROR)
        self.assertEqual(calls, [["install", "-r", "new.apk"], *self.REPORT])
        for text in ("device", "scanning", "Session 7", "versionCode=4005",
                     "lastUpdateTime=", "800 2% /data"):  # fmt: skip
            self.assertIn(text, said)
        for text in ("other", "noise", "secret", "unreadable"):
            self.assertNotIn(text, said)

    def test_a_report_that_hangs_or_fails_keeps_the_error(self):
        for fault in (
            subprocess.TimeoutExpired("adb", 10),
            1,
            OSError("no adb"),
            RuntimeError("unexpected"),
            b"",
        ):
            with self.subTest(fault=fault):
                calls, said, error = self.install(lambda _: fault)
                self.assertEqual(str(error), self.ERROR)
                # Each command still ran, and the install only once.
                self.assertEqual(calls[1:], self.REPORT)
                self.assertEqual([c[0] for c in calls].count("install"), 1)
                self.assertEqual(said.count("INSTALL-HANG"), len(self.REPORT))

    def test_the_failure_of_the_run_is_the_installs(self):
        def run(_):
            upgrade.install("new.apk", "-r")

        printed = io.StringIO()
        argv = ["run", "--old", "a", "--new", "b", "--old-source", "c", "--out", "d"]
        with (
            mock.patch.object(upgrade, "run", run),
            mock.patch.object(smoke, "_serial", self.SERIAL),
            mock.patch.object(
                smoke.subprocess,
                "run",
                side_effect=subprocess.TimeoutExpired("adb", 1),
            ),
            contextlib.redirect_stderr(printed),
        ):
            self.assertEqual(upgrade.main(argv), 1)
        # Every command of the report got no answer.
        self.assertEqual(
            printed.getvalue().count("unreadable: no answer in"), len(self.REPORT)
        )
        self.assertEqual(
            printed.getvalue().splitlines()[-1],
            f"FAILED: upgrade check: {self.ERROR}",
        )
        self.assertIn("INSTALL-HANG", printed.getvalue())

    def test_an_answered_install_gives_no_report(self):
        for said, fails in ((b"Success", False), (b"Failure [X]", True), (1, True)):
            with self.subTest(said=said):
                calls, printed, error = self.install(None, install=said)
                self.assertEqual(calls, [["install", "-r", "new.apk"]])
                self.assertEqual(printed, "")
                self.assertEqual(error is not None, fails)

    def test_each_answer_is_limited(self):
        tail = "versionCode= " + "x" * 900
        many = ["Active install sessions:"]
        many += [f"  {logged('installd', n)} {tail}" for n in range(500)]
        many += [logged("installd", f"{n} {tail}") for n in range(500)]
        answer = "\n".join(many).encode()
        # An exit code, so each section also has its line of why.
        for said in (answer, subprocess.CompletedProcess([], 1, answer, b"e\n" * 500)):
            with self.subTest(failed=said is not answer):
                _, printed, _ = self.install(lambda _: said)
                self.assert_bounded(printed)
                self.assertIn(f"W installd: 499 {tail[:20]}", printed)

    def assert_bounded(self, printed):
        sections = []
        for line in printed.split("\n")[:-1]:
            self.assertLessEqual(len(line), 400)
            self.assertTrue(line.isprintable(), repr(line))
            if "INSTALL-HANG" in line:
                sections.append([])
            sections[-1].append(line)
        self.assertEqual(len(sections), len(self.REPORT))
        self.assertLessEqual(max(map(len, sections)), upgrade.HANG_LINES)

    def test_why_a_command_failed_is_one_short_clean_line(self):
        long = "no\x1b[31m\r\n\x00\tadb\u2028" * 200

        class Loud(Exception):
            def __repr__(self):
                return long

        for fault, start in (
            (OSError(long), "unreadable: no [31m"),
            (subprocess.CompletedProcess([], 1, b"", long.encode()), "unreadable: "),
            (Loud(), "INSTALL-HANG adb state: no [31m"),
        ):
            with self.subTest(start=start):
                _, printed, error = self.install(lambda _: fault)
                self.assertEqual(str(error), self.ERROR)
                self.assert_bounded(printed)
                self.assertEqual(
                    sum(s.startswith(start[:12]) for s in printed.split("\n")),
                    len(self.REPORT),
                )
                self.assertIn(start, printed)

    def test_only_lines_with_a_tag_about_installing_are_printed(self):
        wanted = [
            "12-31 02:16:15.161  1623  1651 W PackageManager: Package a desires b",
            "12-31 02:16:15.162  1623  1651 I PackageManager.DexOptimizer: "
            "Running dexopt",
            logged("FastPrintWriter", "PackageManagerService.onShellCommand"),
            logged("adbd    ", "padded"),
            *(logged(tag, "told") for tag in sorted(upgrade.INSTALL_TAGS)),
        ]
        unwanted = [
            logged("flutter ", "PackageManager installd dex2oat adbd"),
            logged("Game    ", "x PackageManager: y"),
            logged("NotPackageManager", "a"),
            logged("PackageManagerX", "b"),
            "PackageManager: no time or tag",
            "--------- beginning of PackageManager",
        ]
        log = "\n".join(unwanted + wanted).encode()
        _, printed, _ = self.install(
            lambda command: log if command[0] == "logcat" else b""
        )
        section = printed.split("about installing ---\n")[1]
        section = section.split("--- INSTALL-HANG")[0]
        self.assertEqual(section.splitlines(), wanted)

    def test_only_the_active_sessions_are_printed(self):
        for pad in ("", "  "):
            active = [
                "Active install sessions:",
                "  Session 7:",
                "    stageDir=/data/app/vmdl7.tmp",
            ]
            dump = [
                "noise",
                *active,
                "  ",
                "Historical install sessions:",
                "  Session 3:",
                "Legacy install sessions:",
                "  {}",
            ]
            answer = "".join(f"{pad}{line}\n" for line in dump).encode()
            with self.subTest(pad=pad):
                _, printed, _ = self.install(
                    lambda command: answer if command[-1] == "installs" else b""
                )
                section = printed.split("install sessions ---\n")[1]
                section = section.split("--- INSTALL-HANG")[0].splitlines()
                # The last line is why the command is unreadable, if it is.
                self.assertEqual(section, [pad + line for line in active])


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


class RecordApp(screens.FakePhone):
    """The app after the ending, and its files: just enough of the screens of
    the report, the home screen and the personal record. Fault names a bug."""

    OLD = {"player_id": "old", "nickname": None, "closed_runs": []}

    def __init__(self, kind, fault=None, total=90, run_id="run-1"):
        super().__init__([""])
        self.kind, self.fault, self.total = kind, fault, total
        self.run_id = None if kind == upgrade.NO_RUN_ID else run_id
        self.view, self.typed, self.deleted = "case", "", False
        self.focused = False
        self.record = {}
        version = save(2, self.run_id)
        folder = f"{upgrade.SAVES}/{CASE_ID}"
        self.saves = {f"{folder}/{n}": version
                      for n in ("save.json", "save.backup.json")}  # fmt: skip
        if kind != upgrade.NO_RUN_ID:
            self.record["profile.json"] = dict(self.OLD)
            self.record["results.json"] = self.results()

    def results(self):
        counted = self.kind == upgrade.COUNTED
        return {"results": [{
            "run_id": self.run_id,
            "status": "counted" if counted else "not_counted",
            "reason": None if counted else "versionsChanged",
            "total": self.total if counted else None,
        }]}  # fmt: skip

    # -------------------------------------------------------------- screens

    def shown_total(self):
        return self.total + (1 if self.fault == "wrong total" else 0)

    def has_results(self):
        if self.fault == "stray result":
            return True
        if self.deleted:
            return self.fault == "back after restart" and self.restarted
        return self.kind != upgrade.NO_RUN_ID

    def buttons(self):
        """[(label, content, action)] from the top."""
        t = TEXTS
        nothing = lambda: None  # noqa: E731
        if self.view == "case":
            if self.kind == upgrade.CHANGED:
                card = play.LABELS["reportOldVersion"]
            else:
                card = play.persian(f"{self.total} از 100")
            if self.kind == upgrade.NO_RUN_ID:
                line = expect().not_counted("noRunId")
            elif self.deleted:
                line = expect().not_counted("profileDeleted")
            elif self.kind == upgrade.CHANGED:
                line = expect().not_counted("versionsChanged")
            else:
                line = t["standingNewBest"]
            return [(play.LABELS["caseEnded"], None, nothing), (card, None, nothing),
                    (line, None, nothing), (t["returnHome"], None, self.to("home"))]
        if self.view == "home":
            return [("\n" + t["profileTitle"], None, self.to("record")),
                    (t["openCase"], None, self.to("case"))]
        if self.view == "dialog":
            return [(t["deleteQuestion"], None, nothing),
                    ("cancel", None, self.to("record")),
                    (t["delete"], None, self.delete)]
        rows = [(t["onThisPhone"], None, nothing), ("field", None, self.focus),
                (t["saveNickname"], None, self.store)]
        if not self.has_results():
            rows.append((t["noResultsTitle"], None, nothing))
        else:
            rows.append((t["historyHeading"], None, nothing))
            if self.kind == upgrade.CHANGED:
                rows.append(("case\n" + t["noBest"], None, nothing))
                rows.append((expect().not_counted("versionsChanged"), None, nothing))
            else:
                total = play.persian(f"{self.shown_total()} از 100")
                rows.append((t["bestHeading"], None, nothing))
                rows.append(("case\n" + total, None, nothing))
                rows.append((t["score"] + total, None, nothing))
        if "profile.json" in self.record:
            rows.append((t["deleteProfile"], None, self.to("dialog")))
        return rows

    def dump(self):
        out = []
        for i, (label, _, _) in enumerate(self.buttons()):
            top, bottom = 100 * i + 40, 100 * i + 100
            if label == "field":
                count = play.persian(f"{len(self.typed)} از 24") + " نویسه"
                out.append(screens.node(
                    self.typed, top, bottom, clickable=True,
                    focused=self.focused,
                    cls="android.widget.EditText",
                    children=screens.node(count, bottom - 20, bottom),
                ))  # fmt: skip
            else:
                out.append(screens.button(label, top, bottom))
        self.ui = screens.dump(*out)
        return self.ui

    # ------------------------------------------------------------- commands

    restarted = False

    def to(self, view):
        def go():
            self.view = view

        return go

    def focus(self):
        self.focused = True

    def store(self):
        self.record.setdefault("profile.json", dict(self.OLD))
        self.record["profile.json"]["nickname"] = self.typed

    def delete(self):
        self.view = "record"
        if self.fault == "delete does nothing":
            return
        self.deleted, self.typed = True, ""
        new = {"player_id": "new", "nickname": None,
               "closed_runs": [self.run_id] if self.run_id else []}  # fmt: skip
        self.record = {name: dict(new) for name in upgrade.PROFILES}
        if self.fault == "save changed":
            self.saves[next(iter(self.saves))] += b" "

    def shell(self, *command, **_):
        self.commands.append(command)
        if command[:2] == ("input", "tap"):
            y = int(command[3])
            at = (y - 40) // 100
            rows = self.buttons()
            if 0 <= at < len(rows):
                rows[at][2]()
        elif command[:3] == ("input", "text", upgrade.NICKNAME):
            self.typed = command[2]
        elif command[:2] == ("am", "force-stop"):
            self.view, self.restarted = "home", True
            if self.fault == "back after restart":
                self.record["results.json"] = self.results()
        elif command[0] == "find":
            return "\n".join(
                [f"{upgrade.SAVES}/{n}" for n in self.record] + list(self.saves)
            )
        return ""

    def adb(self, *args, **_):
        if args[:2] == ("exec-out", "cat"):
            name = args[2][len(upgrade.SAVES) + 1 :]
            if name in self.record:
                return json.dumps(self.record[name]).encode()
            return self.saves[args[2]]
        return b""


class ScrolledRecordApp(RecordApp):
    """The profile screen in a list that scrolls under an app bar. As on a
    device, a node's bounds are cut at the list's edges, a node outside them is
    not there, and a tap reaches the list only between them."""

    # From, to, in the list's content.
    FIELD, INPUT, COUNT = (72, 332), (180, 290), (300, 332)
    NOTE, SAVE, LAST = (16, 56), (348, 448), (1000, 1080)
    HEIGHT = 1098

    def __init__(self, offset, bottom=1000, deaf=False):
        super().__init__(upgrade.COUNTED)
        self.view, self.top, self.bottom = "record", 200, bottom
        self.offset, self.deaf = offset, deaf
        self.on_input, self.shots = 0, []

    def cut(self, span):
        """(top, bottom) on the screen, or None."""
        top, bottom = (self.top + y - self.offset for y in span)
        top, bottom = max(top, self.top), min(bottom, self.bottom)
        return (top, bottom) if top < bottom else None

    def dump(self):
        def shown(span, make):
            at = self.cut(span)
            return make(*at) if at else ""

        count = play.persian(f"{len(self.typed)} از 24") + " نویسه"
        rows = [
            shown(self.NOTE, lambda *at: screens.node(TEXTS["onThisPhone"], *at)),
            shown(self.FIELD, lambda *at: screens.node(
                self.typed, *at, clickable=True, focused=self.focused,
                cls="android.widget.EditText",
            )),
            shown(self.COUNT, lambda *at: screens.node(count, *at)),
            shown(self.SAVE, lambda *at: screens.button(TEXTS["saveNickname"], *at)),
            shown(self.LAST, lambda *at: screens.button(TEXTS["deleteProfile"], *at)),
        ]  # fmt: skip
        self.ui = screens.dump(screens.node(
            top=self.top, bottom=self.bottom, scrollable=True,
            children="".join(rows),
        ))  # fmt: skip
        return self.ui

    def screenshot(self, name):
        self.shots.append(name)

    def shell(self, *command, **options):
        if command[:2] == ("input", "tap"):
            self.commands.append(command)
            y = int(command[3])
            if not self.top <= y < self.bottom:
                return ""
            at = y - self.top + self.offset
            if self.INPUT[0] <= at < self.INPUT[1]:
                self.on_input += 1
                self.focused = not self.deaf
            elif self.SAVE[0] <= at < self.SAVE[1]:
                self.store()
            return ""
        if command[:2] == ("input", "swipe"):
            self.commands.append(command)
            moved = self.offset + int(command[3]) - int(command[5])
            limit = self.HEIGHT - (self.bottom - self.top)
            self.offset = max(0, min(limit, moved))
            return ""
        if command[:2] == ("input", "text") and not self.focused:
            self.commands.append(command)
            return ""
        return super().shell(*command, **options)


class NicknameFieldTest(screens.PlayerCase):
    def store(self, app):
        player = self.player(app)
        for patch in (
            mock.patch.object(upgrade.smoke, "shell", app.shell),
            mock.patch.object(upgrade.smoke, "adb", app.adb),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        upgrade.set_nickname(player, expect(upgrade.COUNTED, 2))

    def stored(self, app):
        self.store(app)
        self.assertEqual(app.record["profile.json"]["nickname"], upgrade.NICKNAME)
        self.assertEqual(app.on_input, 1)

    def test_only_the_count_is_left_under_the_app_bar(self):
        # Where reading the screen to its end leaves the list.
        app = ScrolledRecordApp(offset=298)
        self.assertEqual(app.cut(app.FIELD), (200, 234))
        self.stored(app)

    def test_from_any_place_of_the_list(self):
        for offset in range(0, 299, 13):
            with self.subTest(offset):
                self.stored(ScrolledRecordApp(offset))

    def test_below_the_bottom_of_a_short_list(self):
        for offset in (0, 40, 298):
            with self.subTest(offset):
                self.stored(ScrolledRecordApp(offset, bottom=520))

    def test_a_field_that_never_fits_is_not_tapped(self):
        app = ScrolledRecordApp(offset=298, bottom=400)
        with self.assertRaisesRegex(smoke.SmokeFailure, "wholly into view"):
            self.store(app)
        self.assertEqual([c for c in app.commands if c[1] == "tap"], [])
        self.assertIn("nickname-field-out-of-view", app.shots[-1])

    def test_no_focus_is_said_and_nothing_is_typed_or_tapped_again(self):
        app = ScrolledRecordApp(offset=298, deaf=True)
        with self.assertRaisesRegex(smoke.SmokeFailure, "did not give it focus"):
            self.store(app)
        self.assertEqual(app.on_input, 1)
        self.assertEqual([c for c in app.commands if c[:2] == ("input", "text")], [])
        self.assertIn("nickname-field-not-focused", app.shots[-1])

    def test_a_keyboard_that_was_open_before_the_tap_is_no_focus(self):
        app = ScrolledRecordApp(offset=298, deaf=True)
        with (
            mock.patch.object(upgrade, "keyboard_open", lambda: True),
            self.assertRaisesRegex(smoke.SmokeFailure, "did not give it focus"),
        ):
            self.store(app)
        self.assertEqual([c for c in app.commands if c[:2] == ("input", "text")], [])

    def test_a_keyboard_that_the_tap_opened_tells_of_the_focus(self):
        player = mock.Mock()
        player.look.return_value.field.return_value = None
        with mock.patch.object(upgrade, "keyboard_open", lambda: True):
            upgrade.wait_focus(player, was_open=False)
        player.fail.assert_not_called()


class RecordTest(screens.PlayerCase):
    """check_record() with the real player, on the fake app."""

    def check(self, kind, fault=None):
        app = RecordApp(kind, fault)
        player = self.player(app)
        player.total = None if kind == upgrade.CHANGED else app.total
        player.launch = lambda: None
        for patch in (
            mock.patch.object(upgrade.smoke, "shell", app.shell),
            mock.patch.object(upgrade.smoke, "adb", app.adb),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        old_format = 1 if kind == upgrade.NO_RUN_ID else 2
        upgrade.check_record(player, app, expect(kind, old_format), app.run_id)
        return app

    def test_every_expectation_passes_and_deletes_once(self):
        for kind in (upgrade.NO_RUN_ID, upgrade.COUNTED, upgrade.CHANGED):
            with self.subTest(kind):
                app = self.check(kind)
                self.assertTrue(app.deleted and app.restarted)
                typed = [c for c in app.commands if c[:2] == ("input", "text")]
                self.assertEqual(len(typed), 1)

    def test_faults_fail(self):
        for kind, fault, reason in (
            (upgrade.COUNTED, "wrong total", "should show 90 of 100"),
            (upgrade.NO_RUN_ID, "stray result", "should be empty"),
            (upgrade.COUNTED, "delete does nothing", "was not deleted"),
            (upgrade.NO_RUN_ID, "delete does nothing", "was not deleted"),
            (upgrade.COUNTED, "save changed", "changed the case saves"),
            (upgrade.COUNTED, "back after restart", "should be empty"),
        ):
            with self.subTest((kind, fault)):
                with self.assertRaisesRegex(smoke.SmokeFailure, reason):
                    self.check(kind, fault)

    def test_the_stored_result_must_be_the_one_expected(self):
        row = {"run_id": "r", "status": "counted", "reason": None, "total": 90}
        record = {"results.json": {"results": [row]}}
        upgrade.check_stored(record, expect(upgrade.COUNTED, 2), 90, "r")
        for expected, total, run_id in (
            (expect(upgrade.COUNTED, 2), 89, "r"),
            (expect(upgrade.COUNTED, 2), 90, "other"),
            (expect(upgrade.CHANGED, 2), None, "r"),
            (expect(), 90, None),
        ):
            with self.assertRaises(upgrade.Failed):
                upgrade.check_stored(record, expected, total, run_id)

    def test_the_ending_needs_the_new_format_and_the_same_run(self):
        for said in (save(1), save(2, "other")):
            with (
                mock.patch.object(upgrade, "read_json",
                                  return_value=json.loads(said)),
                self.assertRaises(upgrade.Failed),
            ):  # fmt: skip
                upgrade.check_saves(expect(upgrade.COUNTED, 2), "run-1")


class ExpectationTest(unittest.TestCase):
    def source(self, top, migrations, engine=True):
        folder = top / "packages/engine/lib/src"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "save.dart").write_text(
            f"const List<SaveMigration> saveMigrations = [{migrations}];\n"
        )
        if engine:
            real = ROOT / "packages/engine/lib/src/version.dart"
            (folder / "version.dart").write_text(real.read_text("utf-8"))
        return top

    def test_it_is_decided_by_the_old_source(self):
        case, _ = play.load_case(play.DEFAULT_CASE)
        older = copy.deepcopy(case)
        older["case"]["version"] = "0.0.1"
        with tempfile.TemporaryDirectory() as temporary:
            top = pathlib.Path(temporary)
            for migrations, old, kind in (
                ("", case, upgrade.NO_RUN_ID),
                ("", older, upgrade.NO_RUN_ID),
                ("_addRunId", case, upgrade.COUNTED),
                ("_addRunId,", older, upgrade.CHANGED),
            ):
                self.source(top, migrations)
                self.assertEqual(upgrade.expectation(top, old, case).kind, kind)
        self.assertEqual(upgrade.save_format(ROOT), 2)

    def test_undecidable_fails(self):
        case, _ = play.load_case(play.DEFAULT_CASE)
        with tempfile.TemporaryDirectory() as temporary:
            top = pathlib.Path(temporary)
            with self.assertRaisesRegex(upgrade.Failed, "save format"):
                upgrade.expectation(top, case, case)
            self.source(top, "_addRunId", engine=False)
            with self.assertRaisesRegex(upgrade.Failed, "engine version"):
                upgrade.expectation(top, case, case)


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


class StoryApp(screens.FakePhone):
    """Both builds around a finished game, for --story finished: the package,
    the files and the screens. Playing is faked, the checks are not. fault
    names a bug."""

    def __init__(self, expected, route, fault=None):
        super().__init__([""])
        self.expect, self.route, self.fault = expected, route, fault
        self.build, self.game, self.view = None, None, "home"
        self.files, self.installs, self.tapped = {}, [], []
        self.starts = 0

    # ---------------------------------------------------------------- files

    def path(self, name):
        return f"{upgrade.SAVES}/{name}"

    def write_save(self, run_id):
        body = json.dumps({"save_version": 2, "run_id": run_id}).encode()
        for name in ("save.json", "save.backup.json"):
            self.files[self.path(f"{CASE_ID}/{name}")] = body

    def write_results(self, rows, number):
        body = {"format": number, "earlier_lost": False, "results": rows}
        self.files[self.path("results.json")] = json.dumps(body).encode()

    def rows(self):
        return json.loads(self.files[self.path("results.json")])["results"]

    def row(self, wanted, run_id):
        return {**wanted, "run_id": run_id, "player_id": "p", "finished_at": "now"}

    # --------------------------------------------------------------- playing

    def finish_old(self):
        row = self.row(self.expect.old_row, "run-old")
        if self.fault == "old row wrong":
            row["rubric_sha256"] = "0" * 64
        rows = [row, row] if self.fault == "two old rows" else [row]
        self.write_results(rows, 1)
        self.write_save("run-old")
        self.game, self.view = "old", "case"

    def finish_new(self):
        old = {**self.rows()[0], "hint_points": 0}
        new = self.row(self.expect.new_row, "run-new")
        for fault, row, change in (
            ("old row changed", old, {"total": 98}),
            ("old rubric changed", old, {"rubric_version": 2}),
            ("old run id changed", old, {"run_id": "other"}),
            ("new rubric old", new, {"rubric_version": 1}),
            ("new total wrong", new, {"total": 100}),
            ("no hint points", new, {"hint_points": 0}),
            ("same run id", new, {"run_id": "run-old"}),
            ("not counted", new, {"status": "not_counted"}),
        ):
            if self.fault == fault:
                row.update(change)
        rows = [old] if self.fault == "no new row" else [old, new]
        self.write_results(rows, 1 if self.fault == "old format kept" else 2)
        self.write_save("run-new")
        self.game, self.view = "new", "case"

    # -------------------------------------------------------------- screens

    def to(self, view):
        def go():
            self.view = view

        return go

    def start_over(self):
        self.game, self.view = "running", "case"

    def screen_rows(self):
        """[(label, action)] from the top."""
        t, labels = self.expect.texts, play.LABELS
        nothing = lambda: None  # noqa: E731
        if self.view == "home":
            button = t["openCase"] if self.game else labels["startCase"]
            if self.fault == "case not finished" and self.build == "new":
                button = labels["continueCase"] + "\n" + t["openCase"]
            return [("\n" + t["profileTitle"], self.to("record")),
                    (button, self.to("case"))]  # fmt: skip
        if self.view == "dialog":
            return [(t["startOverQuestion"], nothing),
                    ("cancel", self.to("case")),
                    (t["startOver"], self.start_over)]  # fmt: skip
        if self.view == "record":
            return self.record_rows()
        if self.game == "running":
            return [(labels["navEvidence"], nothing)]
        title = self.route.text(self.route.ending["title_key"])
        out = [(labels["caseEnded"], nothing), (title, nothing)]
        if self.game == "old":
            out.append((labels["reportOldVersion"], nothing))
            if self.fault != "no older line on the report":
                out.append((t["olderRubric"], nothing))
        else:
            total = self.expect.new_row["total"]
            out.append((play.persian(f"{total} از 100"), nothing))
            if self.fault != "no hint row":
                taken = t["hintsTaken"].replace("$count", "1")
                cost = t["hintDeduction"].replace("$points", "2")
                out.append((play.persian(f"{taken}\n{cost}"), nothing))
            out.append((t["standingNewBest"], nothing))
        return out + [(t["startOver"], self.to("dialog")),
                      (t["returnHome"], self.to("home"))]  # fmt: skip

    def record_rows(self):
        t = self.expect.texts
        out = [(t["onThisPhone"], lambda: None)]
        current = self.expect.new_row["rubric_sha256"]
        rows = self.rows()
        best = [r["total"] for r in rows if r["rubric_sha256"] == current]
        if self.fault == "old total as best":
            best = [r["total"] for r in rows]
        shown = play.persian(f"{max(best)} از 100") if best else t["noBest"]
        out.append((t["bestHeading"], lambda: None))
        out.append(("case\n" + shown, lambda: None))
        out.append((t["historyHeading"], lambda: None))
        for row in reversed(rows):
            lines = ["case", t["score"] + play.persian(f"{row['total']} از 100")]
            if row.get("hint_points"):
                lines.append(play.persian(
                    t["recordedHint"].replace("$points", str(row["hint_points"]))
                ))  # fmt: skip
            if row["rubric_sha256"] != current and self.fault != "no older label":
                lines.append(t["olderRubric"])
            lines.append(t["caseVersion"] + play.persian(row["case_version"]))
            out.append(("\n".join(lines), lambda: None))
        return out

    def dump(self):
        out = [
            screens.button(label, 100 * i + 40, 100 * i + 100)
            for i, (label, _) in enumerate(self.screen_rows())
        ]
        self.ui = screens.dump(*out)
        return self.ui

    # ------------------------------------------------------------- commands

    def shell(self, *command, **_):
        self.commands.append(command)
        if command[:2] == ("input", "tap"):
            at = (int(command[3]) - 40) // 100
            rows = self.screen_rows()
            if 0 <= at < len(rows):
                self.tapped.append(rows[at][0])
                rows[at][1]()
        elif command[:3] == ("input", "keyevent", "4"):
            self.view = "home"
        elif command[:2] == ("am", "force-stop"):
            self.view = "home"
        elif command[:2] == ("dumpsys", "package"):
            code = 4006 if self.build == "new" else 4005
            return (
                f"  userId=10050\n    versionCode={code} minSdk=24\n"
                "    firstInstallTime=2026-12-30 01:00:00\n"
            )
        elif command[0] == "find":
            return "\n".join(sorted(self.files))
        elif command[0] == "ls":
            return f"7 {upgrade.DATA}"
        return ""

    def adb(self, *args, **_):
        if args[0] == "install":
            self.installs.append(args[1:])
            self.build = "new" if "-r" in args else "old"
            return b"Success"
        if args[:2] == ("exec-out", "cat"):
            return self.files[args[2]]
        return b""

    def launched(self):
        self.view = "home"
        self.starts += 1
        # The second start of the new build is the one after the new run.
        if self.fault == "third row after reopening" and self.game == "new":
            rows = self.rows()
            self.write_results(rows + rows[-1:], 2)
        if self.fault == "first start writes" and self.build == "new":
            self.write_results(self.rows(), 2)


def finished_sources(top):
    """A checkout of the last build before hints cost points, as far as read."""
    case, texts = play.load_case(play.DEFAULT_CASE)
    old = copy.deepcopy(case)
    old["case"]["version"] = "0.5.0"
    old["scoring"]["version"] = 1
    del old["scoring"]["hint_cost"]
    folder = top / "packages/engine/lib/src"
    folder.mkdir(parents=True)
    (folder / "save.dart").write_text(
        "const List<SaveMigration> saveMigrations = [_addRunId];\n"
    )
    (folder / "version.dart").write_text("const engineVersion = '0.1.1';\n")
    (folder / "profile_files.dart").write_text("const _recordFormat = 1;\n")
    return old, texts


class FinishedExpectationTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.top = pathlib.Path(temporary.name)
        self.old, _ = finished_sources(self.top)
        self.new, _ = play.load_case(play.DEFAULT_CASE)

    def expectation(self, old=None, new=None):
        return upgrade.finished_expectation(
            self.top, old or self.old, new or self.new, "end", "end"
        )

    def test_values_come_from_the_sources(self):
        found = self.expectation()
        cost = self.new["scoring"]["hint_cost"]["points"]
        self.assertEqual((found.old_results, found.new_results), (1, 2))
        self.assertEqual((found.old_row["total"], found.new_row["total"]),
                         (100, 100 - cost))  # fmt: skip
        self.assertEqual(found.new_row["hint_points"], cost)
        self.assertNotIn("hint_points", found.old_row)
        self.assertEqual(found.old_row["rubric_version"], 1)
        self.assertEqual(found.new_row["rubric_version"],
                         self.new["scoring"]["version"])  # fmt: skip

    def test_the_hash_is_the_engines(self):
        """The engine's fixture of a result of case 1 0.5.0 holds it."""
        fixture = ROOT / "packages/engine/test/fixtures/records/case1_0.5.0"
        stored = json.loads((fixture / "results.json").read_text("utf-8"))
        scoring = copy.deepcopy(self.new["scoring"])
        scoring["version"] = 1
        del scoring["hint_cost"]
        self.assertEqual(upgrade.rubric_hash(scoring),
                         stored["results"][0]["rubric_sha256"])  # fmt: skip

    def test_a_pair_the_story_does_not_fit_fails(self):
        same = copy.deepcopy(self.new)
        same["case"]["version"] = "0.5.0"
        free = copy.deepcopy(self.new)
        del free["scoring"]["hint_cost"]
        for old, new, reason in (
            (self.new, None, "case version is the same"),
            (same, None, "rubric is the same"),
            (None, free, "no hint_cost"),
        ):
            with self.assertRaisesRegex(upgrade.Failed, reason):
                self.expectation(old, new)
        folder = self.top / "packages/engine/lib/src"
        (folder / "profile_files.dart").write_text("const _resultFormat = 3;\n")
        with self.assertRaisesRegex(upgrade.Failed, "results format 3"):
            self.expectation()
        (folder / "profile_files.dart").unlink()
        with self.assertRaisesRegex(upgrade.Failed, "results format"):
            self.expectation()
        (folder / "save.dart").write_text(
            "const List<SaveMigration> saveMigrations = [];\n"
        )
        with self.assertRaisesRegex(upgrade.Failed, "save format 1"):
            self.expectation()

    def test_a_rehearsal_cannot_run_this_story(self):
        argv = ["run", "--old", "a", "--new", "b", "--old-source", str(ROOT),
                "--out", "o", "--story", "finished", "--rehearsal"]  # fmt: skip
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            upgrade.main(argv)


class FinishedStoryTest(screens.PlayerCase):
    """check_finished_upgrade() with the real checks on the fake app."""

    def check(self, fault=None):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        top = pathlib.Path(temporary.name)
        out = top / "out"
        out.mkdir()
        old_case, texts = finished_sources(top / "old")
        new_case, _ = play.load_case(play.DEFAULT_CASE)
        old_route = play.plan_route(old_case, texts)
        route = play.plan_route(new_case, texts)
        expected = upgrade.finished_expectation(
            top / "old", old_case, new_case,
            old_route.ending["id"], route.ending["id"],
        )  # fmt: skip
        app = StoryApp(expected, route, fault)
        self.player(app)  # The fake clock and shell.
        hinted = []

        def puzzle(player, step, restart):
            self.assertTrue(restart)
            hinted.append(step.puzzle["id"])
            if fault != "no hint taken":
                player.done.add("hint")

        def ending(player, may_lack_score=False):
            if app.build == "old":
                app.finish_old()
                player.total = 90 if fault == "old report wrong" else 100
            else:
                app.finish_new()
                player.total = 100 if fault == "report has no cost" else 98
            player.fresh = False

        said = io.StringIO()
        with (
            mock.patch.object(upgrade.smoke, "shell", app.shell),
            mock.patch.object(upgrade.smoke, "adb", app.adb),
            mock.patch.object(play.Player, "play_steps", lambda *a, **k: None),
            mock.patch.object(play.Player, "puzzle", puzzle),
            mock.patch.object(play.Player, "ending", ending),
            mock.patch.object(play.Player, "launch", lambda player: (
                app.launched(), setattr(player, "fresh", False))),
            mock.patch.object(upgrade, "installed_certificate", return_value=CERT),
            mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": ""}),
            contextlib.redirect_stdout(said),
        ):  # fmt: skip
            upgrade.check_finished_upgrade(
                app, "old.apk", "new.apk", old_route, dict(play.LABELS), route,
                out, expect=expected,
            )  # fmt: skip
        return app, said.getvalue(), out, hinted

    def test_a_good_update_passes(self):
        app, said, out, hinted = self.check()
        self.assertIn("PASS (finished story), versionCode 4005 to 4006", said)
        self.assertEqual(app.installs, [("old.apk",), ("-r", "new.apk")])
        self.assertEqual(hinted, ["pz_lock_code"])
        self.assertEqual((out / "old-report.txt").read_text(), "100\n")
        self.assertEqual(json.loads((out / "old-results.json").read_text())["format"], 1)
        self.assertIn("run-old", (out / "old-save.json").read_text())
        question = upgrade.finished_texts(play.ROOT)["startOver"]
        # The card's button and the dialog's, each tapped once.
        self.assertEqual(app.tapped.count(question), 2)

    def test_wrong_outcomes_fail(self):
        for fault, reason in (
            ("old report wrong", "old report shows 90"),
            ("old row wrong", "rubric_sha256"),
            ("two old rows", "2 rows, expected format 1 and 1"),
            ("case not finished", "as finished"),
            ("first start writes", "first start changed"),
            ("no older line on the report", "of an older rubric"),
            ("no older label", "should have"),
            ("no hint taken", "no hint was taken"),
            ("report has no cost", "report shows 100, not 98"),
            ("no hint row", "hint row"),
            ("no new row", "did not get 2 row"),
            ("old format kept", "format 1 and 2 rows"),
            ("old row changed", "old result changed"),
            ("old rubric changed", "old result changed"),
            ("old run id changed", "old result changed"),
            ("new rubric old", "rubric_version"),
            ("new total wrong", "'total': 100"),
            ("no hint points", "hint_points"),
            ("not counted", "status"),
            ("same run id", "run id 'run-old'"),
            ("third row after reopening", "3 rows|changed the results"),
            ("old total as best", "best of the current rubric"),
        ):
            with self.subTest(fault):
                with self.assertRaisesRegex(smoke.SmokeFailure, reason):
                    self.check(fault)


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
