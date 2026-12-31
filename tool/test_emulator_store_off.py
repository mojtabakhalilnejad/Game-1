import contextlib
import io
import pathlib
import tempfile
import unittest
from unittest import mock

import emulator_smoke as smoke
import emulator_store_off as off

PACKAGE = smoke.PACKAGES["bazaar"]
STARTED = f"12-29 10:00:00.000  1  1 I ActivityTaskManager: START cmp={PACKAGE}/x\n"
CONFIGURE = "12-29 10:00:01.000  2  2 I GameAds : configuring the ad SDK\n"


class StoreOffTest(unittest.TestCase):
    def run_main(self, log=STARTED, files=(), sent=0, refused=False):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        if log is not None:
            pathlib.Path(folder.name, "logcat.txt").write_text(log)
        self.addCleanup(smoke.use_flavor, "mock")
        rooted = []
        use = smoke.NotVerified("no emulator") if refused else None
        with (
            mock.patch.object(off.smoke, "use_emulator", side_effect=use),
            mock.patch.object(off.smoke, "become_root", side_effect=rooted.append(1)),
            mock.patch.object(off.adtest, "files_now", return_value=list(files)),
            mock.patch.object(off.adtest, "sent_now", return_value=sent),
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            return off.main(["--flavor", "bazaar", "--out", folder.name])

    def test_each_sign_of_the_sdk_fails(self):
        self.assertEqual(self.run_main(), 0)
        self.assertEqual(self.run_main(log=STARTED + CONFIGURE), 1)
        self.assertEqual(self.run_main(files=["a/adivery"]), 1)
        self.assertEqual(self.run_main(sent=1), 1)

    def test_no_log_of_the_app_is_no_proof(self):
        self.assertEqual(self.run_main(log=None), 1)
        self.assertEqual(self.run_main(log="another app\n"), 1)

    def test_only_a_verified_emulator(self):
        self.assertEqual(self.run_main(refused=True), 1)

    def test_ci_runs_it_after_the_play(self):
        root = pathlib.Path(__file__).resolve().parent.parent
        workflow = (root / ".github/workflows/android.yml").read_text("utf-8")
        for flavor in off.FLAVORS:
            name = f"name: Play case 1 on the {flavor} APK"
            step = workflow.split(name)[1].split("- name:")[0]
            self.assertIn(f"apks/app-x86_64-{flavor}-release.apk", step)
            play = step.index(f"tool/emulator_play.py --flavor {flavor}")
            self.assertLess(
                play, step.index(f"tool/emulator_store_off.py --flavor {flavor}")
            )


if __name__ == "__main__":
    unittest.main()
