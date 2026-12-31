import contextlib
import hashlib
import io
import os
import pathlib
import re
import tempfile
import unittest
import zipfile

import check_apk_ads as checker
from test_check_apk_billing import make_dex

ROOT = pathlib.Path(__file__).resolve().parent.parent
# Invented ids.
IDS = ("11111111-2222-3333-4444-555555555555", "66666666-7777-8888-9999-000000000000")
OTHER = ("aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee", IDS[1])
CLEAN = make_dex(["La/B;"], ["ir.gameone.game_app/ads", "bazaar"])
VIDEO = (ROOT / "app/android/app/src/adtest/res/raw/ad_probe_video.mp4").read_bytes()
PROBE_CLASS = f"Lir/gameone/game_app/{checker.PROBE};"


def dex(*strings, ids=None, types=(checker.SDK_CLASS,)):
    """A store APK's dex: the SDK and the id string of [ids]."""
    return make_dex(list(types), [checker.packed(ids), *strings])


STORE = {"classes.dex": dex(ids=IDS), "lib/x/libapp.so": b"app"}
ADTEST = {
    "classes.dex": dex(ids=checker.TEST_IDS, types=(checker.SDK_CLASS, PROBE_CLASS)),
    "res/a.mp4": VIDEO,
    "lib/x/libapp.so": b"..AdResult: ..",
}


class CheckApkAdsTest(unittest.TestCase):
    def apk(self, entries):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = os.path.join(folder.name, "app.apk")
        with zipfile.ZipFile(path, "w") as apk:
            for name, data in entries.items():
                apk.writestr(name, data)
        return path

    def check(self, flavor, entries, ids=None, signing=False):
        return checker.check(flavor, self.apk(entries), ids, signing)

    def assert_problem(self, problems, said):
        self.assertTrue(any(said in p for p in problems), (said, problems))
        # No id of a store is ever printed.
        for value in (*IDS, *OTHER):
            self.assertNotIn(value, " ".join(problems))

    def test_adtest_must_hold_the_sdk_the_test_ids_and_the_probe(self):
        self.assertEqual(self.check("adtest", ADTEST), [])
        for name, said in (("res/a.mp4", "no probe video"),
                           ("lib/x/libapp.so", "no test panel")):
            self.assert_problem(
                self.check("adtest", {**ADTEST, name: b"x"}), said)
        both = (checker.SDK_CLASS, PROBE_CLASS)
        for data, said in (
            (dex(ids=IDS, types=both), "not the test ids"),
            (dex(types=both), "not the test ids"),
            (dex(ids=checker.TEST_IDS), "no probe"),
            (dex(ids=checker.TEST_IDS, types=(PROBE_CLASS,)), "no L"),
            (dex(checker.packed(IDS), ids=checker.TEST_IDS, types=both),
             "2 ad id strings"),
        ):
            self.assert_problem(
                self.check("adtest", {**ADTEST, "classes.dex": data}), said)

    def test_a_store_holds_the_sdk_and_exactly_the_given_ids(self):
        for flavor in checker.STORES:
            self.assertEqual(self.check(flavor, STORE, IDS), [])
            self.assertEqual(self.check(flavor, STORE, IDS, signing=True), [])
            placeholder = {**STORE, "classes.dex": dex()}
            self.assertEqual(self.check(flavor, placeholder), [])
            for entries, ids, said in (
                (STORE, OTHER, "do not match"),
                (STORE, None, "not the placeholder"),
                (placeholder, IDS, "do not match"),
                ({**STORE, "classes.dex": CLEAN}, IDS, "no Lcom/adivery"),
                ({**STORE, "classes.dex": CLEAN}, IDS, "0 ad id strings"),
                ({**STORE, "classes2.dex": make_dex([], [checker.packed(None)])},
                 IDS, "2 ad id strings"),
                ({**STORE, "classes2.dex": make_dex([PROBE_CLASS])}, IDS,
                 "holds the ad probe"),
                ({**STORE, "res/b": VIDEO}, IDS, "probe video"),
                ({**STORE, "lib/x/libapp.so": b"AdResult: "}, IDS, "test panel"),
                ({**STORE, "lib/x/libapp.so": checker.TEST_IDS[0].encode()}, IDS,
                 "test ids"),
                ({**STORE, "assets/a": checker.TEST_IDS[1].encode("utf-16-le")}, IDS,
                 "test ids"),
                ({**STORE, "classes.dex": dex(ids=checker.TEST_IDS)}, None,
                 "test ids"),
            ):
                self.assert_problem(self.check(flavor, entries, ids), said)

    def test_signing_refuses_a_placeholder_and_ids_nothing_vouches_for(self):
        placeholder = {**STORE, "classes.dex": dex()}
        for flavor in checker.STORES:
            for ids in (None, IDS):
                self.assert_problem(
                    self.check(flavor, placeholder, ids, signing=True), "never signed")
            self.assert_problem(
                self.check(flavor, STORE, None, signing=True), "no ad ids to compare")
            self.assert_problem(
                self.check(flavor, STORE, OTHER, signing=True), "do not match")

    def test_mock_holds_nothing_of_it(self):
        self.assertEqual(self.check("mock", {"classes.dex": CLEAN}), [])
        for trace in ("Lcom/adivery/sdk/A;", "com.adivery.sdk.TRACK",
                      "Lio/sentry/Sentry;", "io.sentry.dsn", checker.packed(None)):
            entries = {"classes.dex": CLEAN, "classes2.dex": make_dex([trace])}
            self.assertTrue(self.check("mock", entries), trace)
        for name, data in (("assets/adivery_dana_normal.ttf", b""),
                           ("META-INF/sentry.x", b""),
                           ("res/b", VIDEO),
                           ("lib/x/libapp.so", b"AdResult: "),
                           ("assets/a", checker.TEST_IDS[0].encode())):
            self.assertTrue(self.check("mock", {"classes.dex": CLEAN, name: data}), name)

    def test_the_ids_file(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = pathlib.Path(folder.name, "ads.properties")

        def read(text):
            path.write_text(text)
            return checker.read_ids(path)

        good = f"# ids\n\nbazaar.app={IDS[0]}\n bazaar.rewarded = {IDS[1]}\n"
        self.assertEqual(read(good), {"bazaar": IDS})
        self.assertEqual(read(""), {})
        value = IDS[0]
        for text, said in (
            (f"bazaar.app={value}\n", "needs both"),
            (f"bazaar.app={value}\nbazaar.rewarded={value}\n", "the same"),
            (good + f"bazaar.app={value}\n", "repeated"),
            (f"google.app={value}\n", "not one of"),
            (f"{value}\n", "not one of"),
            (f"myket.app={value.replace('-', '')}\n", "not an id"),
            (f"myket.app=ABCDEF01-2222-3333-4444-555555555555\n", "not an id"),
            (f"myket.app=NO-AD-ID\n", "not an id"),
            (f"myket.app={checker.TEST_IDS[0]}\n", "test id"),
            (f"myket.rewarded={checker.TEST_IDS[1]}\n", "test id"),
        ):
            with self.assertRaises(ValueError, msg=text) as raised:
                read(text)
            self.assertIn(said, str(raised.exception))
            self.assertNotIn(value, str(raised.exception))
            self.assertNotIn(checker.TEST_IDS[0], str(raised.exception))
        path.unlink()
        path.symlink_to(os.devnull)
        with self.assertRaises(ValueError):
            checker.read_ids(path)

    def test_the_command_reads_the_file_and_prints_no_id(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        ids = pathlib.Path(folder.name, "ads.properties")
        ids.write_text(f"bazaar.app={IDS[0]}\nbazaar.rewarded={IDS[1]}\n")
        store = self.apk(STORE)
        for argv, code, said in (
            (["bazaar", "--ids", str(ids), store], 0, "match those of --ids"),
            # No ids of myket in the file: the placeholder is what it expects.
            (["myket", "--ids", str(ids), store], 1, "not the placeholder"),
            (["bazaar", store], 1, "not the placeholder"),
            (["bazaar", "--ids", str(ids) + ".no", store], 2, "is not a file"),
        ):
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                self.assertEqual(checker.main(argv), code, out.getvalue())
            self.assertIn(said, out.getvalue())
            for value in IDS:
                self.assertNotIn(value, out.getvalue())

    def test_no_dex_fails(self):
        for flavor in checker.FLAVORS:
            self.assertEqual(self.check(flavor, {"a": b""}), ["no dex files"])

    def test_exit_codes(self):
        good, sdk = self.apk({"classes.dex": CLEAN}), self.apk(ADTEST)
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(checker.main(["mock", good]), 0)
            self.assertEqual(checker.main(["mock", good, sdk]), 1)
            self.assertEqual(checker.main(["adtest", sdk]), 0)
            self.assertEqual(checker.main(["mock", good + ".missing"]), 2)

    def test_the_build_and_the_app_spell_it_the_same_way(self):
        app = ROOT / "app/android/app"
        gradle = (app / "build.gradle.kts").read_text(encoding="utf-8")
        self.assertIn(f'"{checker.packed(None)}"', gradle)
        self.assertIn(f'"{checker.MARKER}${{ids[0]}}:${{ids[1]}}"', gradle)
        kotlin = (app / "src/ads/kotlin/ir/gameone/game_app/AdIds.kt").read_text(
            encoding="utf-8")
        self.assertIn(f'NONE = "{checker.PLACEHOLDER}"', kotlin)
        load = (app / "src/ads/kotlin/ir/gameone/game_app/StoreAdsImpl.kt").read_text(
            encoding="utf-8")
        # Before anything of the SDK runs.
        load = load[load.index("override fun load("):load.index("override fun show(")]
        self.assertLess(load.index("if (!AdIds.usable) return false"),
                        load.index("Adivery."))
        import private_cases
        self.assertIn(
            private_cases.ADS_ENV.replace("{}", "${flavor.uppercase()}"), gradle)
        self.assertEqual(
            checker.PROBE_VIDEO, hashlib.sha256(VIDEO).hexdigest())
        panel = (ROOT / "app/lib/proof/ad_test_panel.dart").read_text(encoding="utf-8")
        self.assertIn(f"'{checker.PANEL.decode()}${{result.name}}'", panel)

    def test_the_ids_are_those_of_the_adtest_source_alone(self):
        found = []
        for path in (ROOT / "app").rglob("*"):
            if path.suffix in (".kt", ".dart", ".kts", ".xml") and path.is_file() \
                    and "build" not in path.relative_to(ROOT).parts:
                text = path.read_text(encoding="utf-8", errors="replace")
                if any(i in text for i in checker.TEST_IDS):
                    found.append(path)
        self.assertEqual([p.name for p in found], ["AdTestIds.kt"])
        self.assertIn("adtest", found[0].parts)
        ids = re.findall(r'"([0-9a-f-]{36})"', found[0].read_text(encoding="utf-8"))
        self.assertEqual(tuple(ids), checker.TEST_IDS)


if __name__ == "__main__":
    unittest.main()
