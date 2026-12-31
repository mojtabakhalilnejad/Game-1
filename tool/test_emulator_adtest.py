import pathlib
import re
import unittest
from unittest import mock

import emulator_adtest as adtest
import emulator_smoke as smoke

ROOT = pathlib.Path(__file__).resolve().parent.parent
PACKAGE = smoke.PACKAGES["adtest"]
HEAD = "idx iface acct_tag_hex uid_tag_int cnt_set rx_bytes rx_packets tx_bytes tx_packets"


def row(iface, uid, sent, tag="0x0"):
    return f"2 {iface} {tag} {uid} 0 100 1 {sent} 1"


def node(text="", desc=""):
    return f'<hierarchy><node text="{text}" content-desc="{desc}"/></hierarchy>'


class ParsersTest(unittest.TestCase):
    def test_the_configure_line(self):
        line = "12-29 10:00:00.000  100  100 I {}: configuring the ad SDK"
        self.assertTrue(adtest.configured(line.format("GameAds")))
        self.assertFalse(adtest.configured(line.format("Other   ")))
        self.assertFalse(adtest.configured("12-29 10:00:00.000  1  1 I GameAds: x"))
        self.assertFalse(adtest.configured(""))

    def test_the_sdk_files(self):
        data = f"/data/data/{PACKAGE}"
        own = f"{data}\n{data}/shared_prefs\n"
        self.assertEqual(adtest.sdk_files(own + "find-exit=0", PACKAGE), [])
        for name in ("shared_prefs/AdiveryInstallation.xml", "cache/adivery-sentry",
                     "shared_prefs/com.adivery.sdk.impressions.xml"):
            listing = f"{own}{data}/{name}\nfind-exit=0"
            self.assertEqual(adtest.sdk_files(listing, PACKAGE), [f"{data}/{name}"])

    def test_no_listing_is_not_no_file(self):
        data = f"/data/data/{PACKAGE}"
        for listing in ("", "find-exit=0", "find-exit=1", f"{data}\nfind-exit=1",
                        "/data/data/other\nfind-exit=0"):
            with self.assertRaises(smoke.SmokeFailure, msg=listing):
                adtest.sdk_files(listing, PACKAGE)

    def test_sent_bytes_of_this_uid_alone(self):
        stats = "\n".join([
            HEAD, row("eth0", 10050, 7), row("wlan0", 10050, 5),
            row("lo", 10050, 900), row("eth0", 10051, 900),
            row("eth0", 10050, 900, "0x100000000"),
        ])
        self.assertEqual(adtest.sent_bytes(stats, 10050), 12)
        self.assertEqual(adtest.sent_bytes(HEAD, 10050), 0)
        for unreadable in ("", "cat: No such file", "idx iface"):
            with self.assertRaises(smoke.SmokeFailure):
                adtest.sent_bytes(unreadable, 10050)

    def test_uid(self):
        self.assertEqual(adtest.uid_of("    userId=10050\n  userId=10050"), 10050)
        for dump in ("", "userId=1 userId=2"):
            with self.assertRaises(smoke.SmokeFailure):
                adtest.uid_of(dump)

    def test_result_line(self):
        self.assertEqual(adtest.result_of(node("AdResult: earned")), "earned")
        self.assertEqual(
            adtest.result_of(node(desc="AdResult: unavailable")), "unavailable"
        )
        for xml in (node("AdResult: "), node("x"), "", "<broken"):
            self.assertIsNone(adtest.result_of(xml))

    def test_network_state(self):
        self.assertFalse(adtest.online("x\nActive default network: none\n"))
        self.assertTrue(adtest.online("Active default network: 100\n"))
        with self.assertRaises(smoke.SmokeFailure):
            adtest.online("")


class FakePhone:
    package = PACKAGE

    def __init__(self, test):
        self.test = test

    def read_log(self):
        line = "12-29 10:00:00.000  100  100 I GameAds : configuring the ad SDK"
        return line if self.test.asked else ""

    def __getattr__(self, name):
        return lambda *args, **kwargs: (0, 0)


class DriveTest(unittest.TestCase):
    """The judgement of drive(), with the device left out."""

    def run_drive(self, results, files=(), sent=0, early=False, api="27",
                  starts=(), after=("declined", "declined"), broken=False,
                  later="declined"):
        """[results] follow the two refusals, whose results are [after]. The
        SDK starts at "ask", or also at a step named in [starts]."""
        self.asked = early
        self.network = []
        self.steps = []
        answers = iter([*after, *results[:1], later, *results[1:]])

        def step(name, starting):
            def run(phone, *more):
                self.steps.append(name)
                if starting or name in starts:
                    self.asked = True
                if name == "probe" and broken:
                    raise smoke.SmokeFailure("the probe")
            return run

        def wait(phone, ad_screen=False):
            value = next(answers)
            if isinstance(value, Exception):
                raise value
            return value

        with mock.patch.multiple(
            adtest, ask=step("ask", True), decline=step("decline", False),
            back=step("back", False), wait_for_result=wait,
            probe=step("probe", False), follow_ad=step("video", False),
            one_ad_per_process=step("one ad", False),
            ad_in_front=lambda: False,
            set_network=self.network.append,
            files_now=lambda package: [] if not self.asked else list(files),
            sent_now=lambda package: sent, IDLE_SECONDS=0,
        ), mock.patch.multiple(
            adtest.smoke,
            shell=lambda *a, **k: f"{api}\n" if a[0] == "getprop" else "",
            start_app=lambda *a, **k: None,
            adb=lambda *a, **k: b"Success",
        ), mock.patch("builtins.print"):
            adtest.drive(FakePhone(self), "a.apk")

    def test_the_good_run(self):
        for api in ("24", "27"):
            self.run_drive(["unavailable", "earned"], api=api)
            self.assertEqual(self.network, [True, False, True])
            self.assertEqual(self.steps, ["decline", "back", "probe", "ask", "decline", "ask", "one ad"])

    def test_a_shown_ad_is_watched(self):
        self.run_drive(["unavailable", "ad shown"])
        self.assertEqual(self.steps[-2:], ["video", "one ad"])

    def test_declining_after_consent_must_say_declined(self):
        for said in ("earned", "unavailable", "dismissed"):
            with self.assertRaisesRegex(smoke.SmokeFailure, "after consent"):
                self.run_drive(["unavailable", "earned"], later=said)

    def test_declining_after_consent_shows_no_ad(self):
        phone = mock.Mock(read_log=mock.Mock(side_effect=[
            "", logged("GameAds ", "ad video: playing")]))
        with mock.patch.multiple(
            adtest, decline=lambda phone: None, wait_for_result=lambda p: "declined",
            sent_now=lambda package: 5, ad_in_front=lambda: False, IDLE_SECONDS=0,
        ), self.assertRaisesRegex(smoke.SmokeFailure, "yet an ad"):
            adtest.decline_after_consent(phone, PACKAGE)
        with mock.patch.multiple(
            adtest, decline=lambda phone: None, wait_for_result=lambda p: "declined",
            sent_now=lambda package: 5, ad_in_front=lambda: True, IDLE_SECONDS=0,
        ), self.assertRaisesRegex(smoke.SmokeFailure, "yet an ad"):
            adtest.decline_after_consent(
                mock.Mock(read_log=lambda: ""), PACKAGE)

    def test_a_failed_probe_fails(self):
        with self.assertRaisesRegex(smoke.SmokeFailure, "the probe"):
            self.run_drive(["unavailable", "earned"], broken=True)

    def test_the_probe_must_not_start_the_sdk(self):
        with self.assertRaisesRegex(smoke.SmokeFailure, "ran after the probe"):
            self.run_drive([], starts=["probe"])

    def test_no_api_level_fails(self):
        for api in ("", "REL"):
            with self.assertRaisesRegex(smoke.SmokeFailure, "no API level"):
                self.run_drive([], api=api)

    def test_any_one_sign_of_the_sdk_fails(self):
        line = "12-29 10:00:00.000  100  100 I GameAds : configuring the ad SDK"
        for log, files, sent in ((line, [], 0), ("", ["x"], 0), ("", [], 1)):
            phone = mock.Mock(read_log=lambda log=log: log)
            with mock.patch.multiple(
                adtest, files_now=lambda package, files=files: files,
                sent_now=lambda package, sent=sent: sent,
            ), self.assertRaisesRegex(smoke.SmokeFailure, "the ad SDK ran now"):
                adtest.still_off(phone, PACKAGE, "now")

    def test_a_refusal_that_starts_the_sdk_fails(self):
        for name in ("decline", "back"):
            with self.assertRaisesRegex(smoke.SmokeFailure, f"ran after {name}"):
                self.run_drive([], starts=[name])
            self.assertEqual(self.steps[-1], name)

    def test_a_refusal_must_say_declined(self):
        for index, name in enumerate(("decline", "back")):
            for said in ("dismissed", "unavailable", "earned"):
                after = ["declined", "declined"]
                after[index] = said
                with self.assertRaisesRegex(smoke.SmokeFailure, f"after {name}"):
                    self.run_drive([], after=after)

    def test_the_online_outcome_never_gates(self):
        for outcome in ("failed", "ad shown", smoke.SmokeFailure("no AdResult")):
            self.run_drive(["unavailable", outcome])

    def test_offline_must_say_unavailable(self):
        for said in ("earned", "failed", "dismissed"):
            with self.assertRaisesRegex(smoke.SmokeFailure, "not unavailable"):
                self.run_drive([said])

    def test_an_sdk_that_started_early_fails(self):
        with self.assertRaisesRegex(smoke.SmokeFailure, "before it was asked"):
            self.run_drive([], early=True)
        with self.assertRaisesRegex(smoke.SmokeFailure, "before it was asked"):
            self.run_drive([], sent=1)


def logged(tag, message, pid=200, level="I"):
    return f"12-29 10:00:00.000  {pid}  {pid} {level} {tag}: {message}"


CRASHED = [
    logged("AndroidRuntime", f"Process: {PACKAGE}:probe, PID: 200", level="E"),
    logged("AndroidRuntime", "\tat android.view.IWindowSession$Stub$Proxy", level="E"),
]
AT_OPEN = adtest.VIDEO_AT_OPEN + " missing"
RUNS = {
    "open": [AT_OPEN, adtest.PROBE_WATCHED, "ad video: failed (1, 0)",
             adtest.PROBE_FAILED],
    "late": [AT_OPEN, adtest.PROBE_WATCHED, adtest.PROBE_LAST_PART,
             "ad video: file ready after 6000 ms", "ad video: completed",
             adtest.PROBE_REWARDED],
    "never": [AT_OPEN, adtest.PROBE_WATCHED, "ad video: file never ready",
              adtest.NOT_READY, adtest.PROBE_FAILED],
    "leave": [AT_OPEN, adtest.PROBE_WATCHED, "ad video: left before", adtest.NOT_READY,
              adtest.PROBE_FAILED],
}


class ProbeTest(unittest.TestCase):
    def test_only_the_probe_processs_crash_counts(self):
        self.assertEqual(adtest.probe_crashes("\n".join(CRASHED), PACKAGE), (1, True))
        other = [line.replace(":probe", "") for line in CRASHED]
        self.assertEqual(adtest.probe_crashes("\n".join(other), PACKAGE), (0, False))
        elsewhere = [CRASHED[0], CRASHED[1].replace("200  200", "201  201")]
        self.assertEqual(
            adtest.probe_crashes("\n".join(elsewhere), PACKAGE), (1, False)
        )

    def test_order(self):
        self.assertTrue(adtest.in_order(["a1", "b", "c"], ("a", "c")))
        self.assertFalse(adtest.in_order(["c", "a"], ("a", "c")))
        self.assertFalse(adtest.in_order(["a"], ("a", "a")))

    def run_probe(self, level, bare=CRASHED, changed=None):
        """probe() over a fake device whose modes log RUNS, or [changed]."""
        self.log, self.starts, self.keys = [], [], []
        runs = {**RUNS, **(changed or {})}
        order = iter(["open", "late", "never", "leave"])

        def start(phone, mode):
            self.starts.append(mode)
            if mode == "bare":
                self.log += bare
            else:
                self.log += [
                    line if line.startswith("12-") else logged("GameAds ", line)
                    for line in runs[next(order)]
                ]

        phone = mock.Mock(read_log=lambda: "\n".join(self.log))
        with mock.patch.multiple(
            adtest, start_probe=start, PROBE_SECONDS=0, SETTLE_SECONDS=0,
        ), mock.patch.object(adtest.time, "sleep"), mock.patch("builtins.print"), \
                mock.patch.object(adtest.smoke, "shell",
                                  lambda *a, **k: self.keys.append(a)):
            adtest.probe(phone, PACKAGE, level)

    def test_below_api_26_with_its_control(self):
        for level in (24, 25):
            self.run_probe(level)
            self.assertEqual(self.starts, ["bare", "open", "late", "never", "never"])
            self.assertEqual(self.keys, [("input", "keyevent", "4")])

    def test_from_api_26_without(self):
        self.run_probe(26)
        self.assertEqual(self.starts, ["open", "late", "never", "never"])

    def test_a_control_that_does_not_crash_fails(self):
        for bare in ([], CRASHED[:1]):
            with self.assertRaisesRegex(smoke.SmokeFailure, "did not crash"):
                self.run_probe(24, bare=bare)

    def test_our_view_crashing_fails(self):
        again = [line.replace("200  200", "400  400") for line in CRASHED]
        for mode, run in RUNS.items():
            with self.assertRaisesRegex(smoke.SmokeFailure, f"{mode} crashed"):
                self.run_probe(27, changed={mode: run + again})

    def test_every_needed_line_is_needed(self):
        for mode, run in RUNS.items():
            for missing in range(len(run)):
                with self.subTest(mode=mode, missing=run[missing]), \
                        self.assertRaises(smoke.SmokeFailure):
                    self.run_probe(
                        27, changed={mode: run[:missing] + run[missing + 1:]})

    def test_a_barred_line_fails(self):
        for mode, line in (("open", "ad video: file ready"),
                           ("late", "ad video: failed (1, 0)"),
                           ("never", "ad video: completed"),
                           ("leave", "ad video: file never ready")):
            with self.subTest(mode), self.assertRaisesRegex(
                smoke.SmokeFailure, f"{mode} did not go"
            ):
                self.run_probe(27, changed={mode: RUNS[mode] + [line]})

    def test_the_probe_is_started_by_name(self):
        said = []
        with mock.patch.object(adtest.smoke, "shell", lambda *a: said.append(a)):
            adtest.start_probe(mock.Mock(package=PACKAGE), "late")
        self.assertEqual(said, [
            ("am", "force-stop", PACKAGE),
            ("am", "start", "-n", f"{PACKAGE}/{adtest.PROBE}", "--es", "mode", "late"),
        ])


def screen(*nodes):
    return "<hierarchy>" + "".join(
        f'<node text="{text}" content-desc="{desc}" resource-id="{name}" '
        f'bounds="{bounds}"/>' for text, desc, name, bounds in nodes
    ) + "</hierarchy>"


class FollowTest(unittest.TestCase):
    def test_close_controls(self):
        box = "[10,20][30,40]"
        for node in (("×", "", "", box), ("", "بستن", "", box), ("", "Close", "", box),
                     ("", "", "x:id/ad_close", box)):
            page = ("", "", "", "[0,0][720,1280]")
            self.assertEqual(adtest.close_control(screen(page, node)), (20, 30), node)
        for node in (("Install", "", "", box), ("Closed offer", "", "", box),
                     ("×", "", "", "[0,0][0,0]"), ("×", "", "", "")):
            self.assertIsNone(adtest.close_control(screen(node)), node)
        self.assertIsNone(adtest.close_control("<broken"))

    def test_a_dialog_is_no_close_button(self):
        # The end page of the test ad on API 27.
        page = ("", "", "", "[0,0][720,1280]")
        dialog = ("", "", "close-dialog", "[0,0][720,1280]")
        button = ("بستن", "", "", "[92,784][342,866]")
        self.assertEqual(adtest.close_control(screen(page, dialog, button)), (217, 825))
        self.assertIsNone(adtest.close_control(screen(page, dialog)))
        by_id = ("", "", "close", "[600,42][720,162]")
        self.assertEqual(adtest.close_control(screen(page, dialog, by_id)), (660, 102))
        self.assertEqual(
            adtest.close_control(screen(page, dialog, by_id, button)), (217, 825))

    def test_the_outcomes_are_told_apart(self):
        one = [AT_OPEN, "ad video: completed"]
        two = one * 2
        for messages, result, said in (
            (one, "earned", "completed, earned ("),
            (two, "dismissed", "completed, not earned ("),
            (two, None, "not closed ("),
            (one + [AT_OPEN], "dismissed", "closed before the videos completed ("),
            ([AT_OPEN, "ad video: failed (1, 0)"], "dismissed", "video failed ("),
            ([], "earned", "closed before the videos completed ("),
        ):
            self.assertTrue(
                adtest.verdict(messages, result).startswith(said), (messages, said))

    def test_a_video_is_playing_until_it_ends(self):
        self.assertFalse(adtest.playing([]))
        self.assertTrue(adtest.playing([AT_OPEN]))
        for end in ("ad video: completed", "ad video: failed (1, 0)"):
            self.assertFalse(adtest.playing([AT_OPEN, end]))
            self.assertTrue(adtest.playing([AT_OPEN, end, AT_OPEN]))

    def test_the_pages_nodes(self):
        xml = screen(("x" * 50, "", "", "[0,0][1,1]"), ("", "", "", "[0,0][2,2]"))
        self.assertEqual(adtest.page_nodes(xml), [("x" * 40, "", "", "[0,0][1,1]", "")])
        self.assertEqual(adtest.page_nodes("<broken"), [])

    def follow(self, screens, front=True, logs=None):
        """follow_ad() on a clock that each sleep moves by 5 s. [screens] are
        the dumps, the last one staying; [logs] the video lines at each."""
        clock = [0]
        seen = [0]
        old = logged("GameAds ", AT_OPEN)
        logs = logs or [[AT_OPEN, "ad video: completed"]]
        phone = mock.Mock(ui="")
        phone.read_log = lambda: "\n".join([old] + [
            logged("GameAds ", line) for line in logs[min(seen[0], len(logs)) - 1]])

        def dump():
            phone.ui = screens[min(seen[0], len(screens) - 1)]
            seen[0] += 1
            return phone.ui

        def sleep(seconds):
            clock[0] += seconds

        phone.dump = dump
        keys = []
        fake = mock.Mock(monotonic=lambda: clock[0], sleep=sleep)
        with mock.patch.multiple(
            adtest, time=fake, ad_in_front=lambda: front, SETTLE_SECONDS=5,
            END_PAGE_SECONDS=10, FOLLOW_SECONDS=100,
        ), mock.patch.object(adtest.smoke, "shell",
                             lambda *a: keys.append((a, clock[0]))), \
                mock.patch("builtins.print") as said:
            adtest.follow_ad(phone, 1)
        return phone, keys, [call.args[0] for call in said.call_args_list]

    def test_it_taps_the_close_control_and_reads_the_result_after_it(self):
        close = screen(("×", "", "", "[0,0][10,10]"))
        phone, keys, said = self.follow([close, node("AdResult: earned")])
        self.assertEqual(keys, [])
        phone.tap.assert_called_once_with((5, 5))
        self.assertTrue(said[0].startswith("ADTEST| end page 1: "))
        self.assertEqual(said[-2:], [
            "ADTEST| closed with: ['close control at (5, 5)']",
            "ADTEST| online outcome: completed, earned "
            "(AdResult: earned, videos 1, completed 1)",
        ])

    def test_nothing_is_pressed_while_a_video_plays(self):
        close = screen(("×", "", "", "[0,0][10,10]"))
        second = [AT_OPEN, "ad video: completed", AT_OPEN]
        phone, keys, said = self.follow(
            [close] * 8 + [node("AdResult: dismissed")], logs=[second])
        phone.tap.assert_not_called()
        self.assertEqual(keys, [])

    def test_back_only_after_the_page_had_its_time(self):
        phone, keys, said = self.follow(
            [node("page")] * 3 + [node("AdResult: dismissed")])
        self.assertEqual(keys, [(("input", "keyevent", "4"), 10)])
        phone.tap.assert_not_called()

    def test_it_gives_up_after_the_limit_and_its_tries(self):
        phone, keys, said = self.follow([node("page")])
        self.assertEqual(len(keys), adtest.CLOSE_TRIES)
        self.assertIn("not closed (AdResult: None", said[-1])

    def test_nothing_is_pressed_on_the_app_behind(self):
        phone, keys, said = self.follow([node("x")], front=False)
        self.assertEqual(keys, [])
        phone.tap.assert_not_called()
        self.assertIn("not closed", said[-1])


class OneAdTest(unittest.TestCase):
    """one_ad_per_process() with the device left out."""

    def run_check(self, results, front=()):
        answers, self.steps = iter(results), []
        ads = iter(front)
        phone = mock.Mock(package=PACKAGE, dump=lambda: "")
        phone.wait_for = lambda label: self.steps.append(label)
        with mock.patch.multiple(
            adtest, ask=lambda phone: self.steps.append("ask"),
            wait_for_result=lambda phone, ad_screen=False: next(answers),
            result_of=lambda xml: next(answers),
            ad_in_front=lambda: next(ads, False), SETTLE_SECONDS=0,
        ), mock.patch.multiple(
            adtest.smoke, start_app=lambda *a: None,
            shell=lambda *a, **k: self.steps.append(a[0]),
        ), mock.patch("builtins.print"):
            adtest.one_ad_per_process(phone)

    def test_a_second_try_is_refused(self):
        self.run_check(["ad shown", "restartNeeded", "restartNeeded"])
        self.assertEqual(
            self.steps,
            ["ask", adtest.RESTART, "input", "am", "ask", adtest.RESTART],
        )

    def test_a_second_ad_or_another_answer_fails(self):
        for again in ("ad shown", "unavailable", "dismissed"):
            with self.assertRaisesRegex(smoke.SmokeFailure, "second try"):
                self.run_check(["ad shown", "restartNeeded", again])
        with self.assertRaisesRegex(smoke.SmokeFailure, "started an ad"):
            self.run_check(["ad shown", "earned", "restartNeeded"], [True])
        with self.assertRaisesRegex(smoke.SmokeFailure, "left by Back"):
            self.run_check(["ad shown", "dismissed"])

    def test_no_ad_is_not_a_failure(self):
        self.run_check(["unavailable"])
        self.assertEqual(self.steps, ["ask"])


class RefusalsTest(unittest.TestCase):
    """What decline() and back() do to the screen."""

    def run_refusal(self, refuse):
        done = []
        phone = mock.Mock(wait_for=lambda label: label,
                          tap=lambda point: done.append(("tap", point)))
        with mock.patch.object(
            adtest.smoke, "shell", lambda *a, **k: done.append(a)
        ), mock.patch.object(adtest.time, "sleep"):
            refuse(phone)
        return done

    def test_decline_presses_the_button(self):
        self.assertEqual(self.run_refusal(adtest.decline),
                         [("tap", adtest.AD_TEST), ("tap", adtest.DECLINE)])

    def test_back_presses_back_on_the_sheet(self):
        self.assertEqual(self.run_refusal(adtest.back),
                         [("tap", adtest.AD_TEST), ("input", "keyevent", "4")])


class SourcesTest(unittest.TestCase):
    def test_the_strings_are_the_apps(self):
        strings = (ROOT / "app/lib/ui/strings.dart").read_text(encoding="utf-8")
        for text in (adtest.AD_TEST, adtest.ACCEPT, adtest.DECLINE,
                     adtest.RESTART):
            self.assertIn(f"'{text}'", strings)
        panel = (ROOT / "app/lib/proof/ad_test_panel.dart").read_text(encoding="utf-8")
        self.assertIn("'AdResult: ${result.name}'", panel)
        results = (ROOT / "packages/billing/lib/src/rewarded_ads.dart").read_text(
            encoding="utf-8")
        self.assertIn("\n  declined,\n", results)

    def impl(self):
        return (ROOT / "app/android/app/src/ads/kotlin/ir/gameone/game_app/"
                "StoreAdsImpl.kt").read_text(encoding="utf-8")

    def test_the_log_line_is_the_native_sides(self):
        source = self.impl()
        self.assertIn(f'Log.i(TAG, "{adtest.CONFIGURE_TEXT}")', source)
        self.assertIn(f'const val TAG = "{adtest.CONFIGURE_TAG}"', source)
        # Logged before the SDK is touched.
        self.assertLess(source.index("Log.i(TAG"), source.index("Adivery.configure("))
        self.assertEqual(len(re.findall(r"Adivery\.configure\(", source)), 1)

    def test_the_show_and_its_owner_are_wired_in(self):
        impl = self.impl()
        self.assertIn("val spent: Boolean get() = AdScreenWatch.spent", impl)
        load = impl.index("override fun load(")
        spent = impl.index("if (spent) return false", load)
        self.assertLess(spent, impl.index("Adivery.addPlacementListener("))
        self.assertIn("if (spent || !Adivery.isLoaded(", impl)
        self.assertIn("if (!AdScreenWatch.begin(one)) return false", impl)
        main = (ROOT / "app/android/app/src/main/kotlin/ir/gameone/game_app/"
                "MainActivity.kt").read_text(encoding="utf-8")
        self.assertIn('if (provider.spent) "spent" else provider.load(', main)
        dart = (ROOT / "app/lib/access/adivery_ads.dart").read_text(encoding="utf-8")
        self.assertIn("const adsSpent = 'spent';", dart)
        self.assertIn("val owner = listener ?: return false", impl)
        self.assertLess(impl.index("AdScreenWatch.begin("),
                        impl.index("Adivery.showAd("))
        self.assertIn("!AdScreenWatch.held) {", impl)
        # A listener only hands its close over, under its own name.
        self.assertIn("AdScreenWatch.close(this@Listener, isRewarded)", impl)
        self.assertEqual(impl.count('send("closed"'), 1)
        self.assertEqual(impl.count("closed(attempt, it)"), 1)

    def test_the_probe_and_the_video_lines_are_the_native_sides(self):
        source_sets = ROOT / "app/android/app/src"
        package = "kotlin/ir/gameone/game_app"
        probe = (source_sets / "adtest" / package / "AdVideoProbeActivity.kt").read_text(
            encoding="utf-8")
        sources = source_sets / "ads" / package
        watch = (sources / "AdScreenWatch.kt").read_text(encoding="utf-8")
        impl = (sources / "StoreAdsImpl.kt").read_text(encoding="utf-8")
        self.assertEqual(adtest.PROBE, "ir.gameone.game_app." + "AdVideoProbeActivity")
        self.assertIn('"probe: watched view ${video is WatchedVideoView}"', probe)
        self.assertIn('"probe: finished $status completed ', probe)
        self.assertIn(f'"{adtest.PROBE_LAST_PART}"', probe)
        for mode in ("bare", "open", "late", "never"):
            self.assertIn(f'"{mode}"', probe)
        self.assertIn(f'"{adtest.VIDEO_FAILED} ($what, $extra)"', watch)
        for line in (adtest.VIDEO_COMPLETED, adtest.NOT_READY):
            self.assertIn(f'"{line}"', watch)
        for start in (adtest.VIDEO_AT_OPEN, adtest.VIDEO_READY, adtest.VIDEO_NEVER,
                      adtest.VIDEO_LEFT):
            self.assertIn(f'"{start}', watch)
        self.assertIn('"ad closed: rewarded=', impl)
        manifest = (ROOT / "app/android/app/src/adtest/AndroidManifest.xml").read_text(
            encoding="utf-8")
        self.assertIn('android:name=".AdVideoProbeActivity"\n'
                      '            android:exported="false"\n'
                      '            android:process=":probe"', manifest)


if __name__ == "__main__":
    unittest.main()
