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
                  starts=(), after=("declined", "declined"), broken=False):
        """[results] follow the two refusals, whose results are [after]. The
        SDK starts at "ask", or also at a step named in [starts]."""
        self.asked = early
        self.network = []
        self.steps = []
        answers = iter([*after, *results])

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
            probe=step("probe", False), watch_video=step("video", False),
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
            self.assertEqual(self.steps, ["decline", "back", "probe", "ask", "ask"])

    def test_a_shown_ad_is_watched(self):
        self.run_drive(["unavailable", "ad shown"])
        self.assertEqual(self.steps[-1], "video")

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
REPLACED = [
    logged("GameAds ", adtest.PROBE_WATCHED, pid=300),
    logged("GameAds ", "ad video: failed (1, 0)", pid=300),
    logged("GameAds ", adtest.PROBE_REPLACED, pid=300),
]


class ProbeTest(unittest.TestCase):
    def test_only_the_probe_processs_crash_counts(self):
        self.assertEqual(adtest.probe_crashes("\n".join(CRASHED), PACKAGE), (1, True))
        other = [line.replace(":probe", "") for line in CRASHED]
        self.assertEqual(adtest.probe_crashes("\n".join(other), PACKAGE), (0, False))
        elsewhere = [CRASHED[0], CRASHED[1].replace("200  200", "201  201")]
        self.assertEqual(
            adtest.probe_crashes("\n".join(elsewhere), PACKAGE), (1, False)
        )

    def run_probe(self, level, bare=CRASHED, watched=REPLACED):
        self.log, self.starts = [], []

        def start(phone, bare_):
            self.starts.append(bare_)
            self.log += bare if bare_ else watched

        phone = mock.Mock(read_log=lambda: "\n".join(self.log))
        with mock.patch.multiple(
            adtest, start_probe=lambda phone, bare: start(phone, bare),
            PROBE_SECONDS=0, SETTLE_SECONDS=0,
        ), mock.patch.object(adtest.time, "sleep"), mock.patch("builtins.print"):
            adtest.probe(phone, PACKAGE, level)

    def test_below_api_26_with_its_control(self):
        for level in (24, 25):
            self.run_probe(level)
            self.assertEqual(self.starts, [True, False])

    def test_from_api_26_without(self):
        self.run_probe(26)
        self.assertEqual(self.starts, [False])

    def test_a_control_that_does_not_crash_fails(self):
        for bare in ([], CRASHED[:1]):
            with self.assertRaisesRegex(smoke.SmokeFailure, "did not crash"):
                self.run_probe(24, bare=bare)

    def test_our_view_crashing_fails(self):
        again = [line.replace("200  200", "400  400") for line in CRASHED]
        for level in (24, 27):
            with self.assertRaisesRegex(smoke.SmokeFailure, "our video view crashed"):
                self.run_probe(level, watched=REPLACED + again)

    def test_every_sign_of_our_view_is_needed(self):
        for missing in range(3):
            watched = REPLACED[:missing] + REPLACED[missing + 1:]
            with self.assertRaisesRegex(smoke.SmokeFailure, "did not run through"):
                self.run_probe(27, watched=watched)

    def test_the_probe_is_started_by_name(self):
        said = []
        with mock.patch.object(adtest.smoke, "shell", lambda *a: said.append(a)):
            adtest.start_probe(mock.Mock(package=PACKAGE), True)
            adtest.start_probe(mock.Mock(package=PACKAGE), False)
        start = ("am", "start", "-n", f"{PACKAGE}/{adtest.PROBE}")
        stop = ("am", "force-stop", PACKAGE)
        self.assertEqual(said, [stop, (*start, "--ez", "bare", "true"), stop, start])

    def test_the_videos_lines_are_those_of_this_ad(self):
        old = logged("GameAds ", "ad video: failed (1, 0)")
        new = logged("GameAds ", "ad video: completed")
        phone = mock.Mock(read_log=lambda: f"{old}\n{new}")
        with mock.patch.multiple(
            adtest, VIDEO_SECONDS=0, SETTLE_SECONDS=0
        ), mock.patch("builtins.print") as said:
            adtest.watch_video(phone, 1)
        said.assert_called_once_with("ADTEST| video: ['ad video: completed']")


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
        for text in (adtest.AD_TEST, adtest.ACCEPT, adtest.DECLINE):
            self.assertIn(f"'{text}'", strings)
        panel = (ROOT / "app/lib/proof/ad_test_panel.dart").read_text(encoding="utf-8")
        self.assertIn("'AdResult: ${result.name}'", panel)
        results = (ROOT / "packages/billing/lib/src/rewarded_ads.dart").read_text(
            encoding="utf-8")
        self.assertIn("\n  declined,\n", results)

    def test_the_probe_and_the_video_lines_are_the_native_sides(self):
        sources = ROOT / "app/android/app/src/adtest/kotlin/ir/gameone/game_app"
        probe = (sources / "AdVideoProbeActivity.kt").read_text(encoding="utf-8")
        watch = (sources / "AdScreenWatch.kt").read_text(encoding="utf-8")
        impl = (sources / "StoreAdsImpl.kt").read_text(encoding="utf-8")
        self.assertEqual(adtest.PROBE, "ir.gameone.game_app." + "AdVideoProbeActivity")
        self.assertIn('"probe: watched view ${video is WatchedVideoView}"', probe)
        self.assertIn(f'"{adtest.PROBE_REPLACED}"', probe)
        self.assertIn(f'"{adtest.VIDEO_FAILED} ($what, $extra)"', watch)
        self.assertIn('"ad video: completed"', watch)
        self.assertIn('"ad closed: rewarded=', impl)
        manifest = (ROOT / "app/android/app/src/adtest/AndroidManifest.xml").read_text(
            encoding="utf-8")
        self.assertIn('android:name=".AdVideoProbeActivity"\n'
                      '            android:exported="false"\n'
                      '            android:process=":probe"', manifest)

if __name__ == "__main__":
    unittest.main()
