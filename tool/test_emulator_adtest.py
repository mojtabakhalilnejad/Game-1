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

    def run_drive(self, results, files=(), sent=0, early=False):
        self.asked = early
        self.network = []
        answers = iter(results)

        def ask(phone):
            self.asked = True

        def wait(phone, ad_screen=False):
            value = next(answers)
            if isinstance(value, Exception):
                raise value
            return value

        with mock.patch.multiple(
            adtest, ask=ask, wait_for_result=wait, set_network=self.network.append,
            files_now=lambda package: [] if not self.asked else list(files),
            sent_now=lambda package: sent, IDLE_SECONDS=0,
        ), mock.patch.multiple(
            adtest.smoke, shell=lambda *a, **k: "", start_app=lambda *a, **k: None,
            adb=lambda *a, **k: b"Success",
        ), mock.patch("builtins.print"):
            adtest.drive(FakePhone(self), "a.apk")

    def test_the_good_run(self):
        self.run_drive(["unavailable", "earned"])
        self.assertEqual(self.network, [False, True])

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


class SourcesTest(unittest.TestCase):
    def test_the_strings_are_the_apps(self):
        strings = (ROOT / "app/lib/ui/strings.dart").read_text(encoding="utf-8")
        for text in (adtest.AD_TEST, adtest.ACCEPT):
            self.assertIn(f"'{text}'", strings)
        panel = (ROOT / "app/lib/proof/ad_test_panel.dart").read_text(encoding="utf-8")
        self.assertIn("'AdResult: ${result.name}'", panel)

    def test_the_log_line_is_the_native_sides(self):
        source = (ROOT / "app/android/app/src/adtest/kotlin/ir/gameone/game_app/"
                  "StoreAdsImpl.kt").read_text(encoding="utf-8")
        self.assertIn(f'Log.i(TAG, "{adtest.CONFIGURE_TEXT}")', source)
        self.assertIn(f'const val TAG = "{adtest.CONFIGURE_TAG}"', source)
        # Logged before the SDK is touched.
        self.assertLess(source.index("Log.i(TAG"), source.index("Adivery.configure("))
        self.assertEqual(len(re.findall(r"Adivery\.configure\(", source)), 1)


if __name__ == "__main__":
    unittest.main()
