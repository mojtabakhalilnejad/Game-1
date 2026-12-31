import contextlib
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
SDK = make_dex([checker.SDK_CLASS], list(checker.TEST_IDS))
CLEAN = make_dex(["La/B;"], ["ir.gameone.game_app/ads", "bazaar"])


class CheckApkAdsTest(unittest.TestCase):
    def apk(self, entries):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = os.path.join(folder.name, "app.apk")
        with zipfile.ZipFile(path, "w") as apk:
            for name, data in entries.items():
                apk.writestr(name, data)
        return path

    def check(self, flavor, entries):
        return checker.check(flavor, self.apk(entries))

    def test_adtest_must_hold_the_sdk_and_both_ids(self):
        self.assertEqual(self.check("adtest", {"classes.dex": SDK}), [])
        self.assertTrue(self.check("adtest", {"classes.dex": CLEAN}))
        for missing in checker.TEST_IDS:
            ids = [i for i in checker.TEST_IDS if i != missing]
            dex = make_dex([checker.SDK_CLASS], ids)
            self.assertEqual(
                self.check("adtest", {"classes.dex": dex}), [f"no test id {missing}"]
            )
        dex = make_dex(["La/B;"], list(checker.TEST_IDS))
        self.assertTrue(self.check("adtest", {"classes.dex": dex}))

    def test_another_flavor_holds_nothing_of_it(self):
        for flavor in ("mock", "bazaar", "myket"):
            self.assertEqual(self.check(flavor, {"classes.dex": CLEAN}), [])
            for trace in ("Lcom/adivery/sdk/A;", "com.adivery.sdk.TRACK",
                          "Lio/sentry/Sentry;", "io.sentry.dsn"):
                entries = {"classes.dex": CLEAN, "classes2.dex": make_dex([trace])}
                self.assertTrue(self.check(flavor, entries), trace)
            for name in ("assets/adivery_dana_normal.ttf", "META-INF/sentry.x"):
                entries = {"classes.dex": CLEAN, name: b""}
                self.assertTrue(self.check(flavor, entries), name)
            for test_id in checker.TEST_IDS:
                for encoding in ("utf-8", "utf-16-le"):
                    entries = {
                        "classes.dex": CLEAN,
                        "lib/x/libapp.so": test_id.encode(encoding),
                    }
                    self.assertTrue(self.check(flavor, entries), encoding)

    def test_no_dex_fails(self):
        for flavor in checker.FLAVORS:
            self.assertEqual(self.check(flavor, {"a": b""}), ["no dex files"])

    def test_exit_codes(self):
        good, sdk = self.apk({"classes.dex": CLEAN}), self.apk({"classes.dex": SDK})
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(checker.main(["mock", good]), 0)
            self.assertEqual(checker.main(["mock", good, sdk]), 1)
            self.assertEqual(checker.main(["adtest", sdk]), 0)
            self.assertEqual(checker.main(["mock", good + ".missing"]), 2)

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
