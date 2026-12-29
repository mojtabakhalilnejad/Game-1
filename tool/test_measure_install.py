import contextlib
import io
import json
import pathlib
import tempfile
import unittest
from unittest import mock

import measure_install as measure


def size(installed=26_000_000, lib=16_000_000):
    keys = ("apk", "oat", "code_dir", "data", "all")
    return {**dict.fromkeys(keys, 1), "installed": installed, "lib": lib}


def result(**kwargs):
    install = {"peak": 2, "kept": 1, "samples": 9, "seconds": 1.5}
    return {
        "download": 10,
        "install": install,
        "update": install,
        "size": size(**kwargs),
        "size_after_update": size(**kwargs),
        "cold_start_ms": [5, 4, 3, 2, 1],
        "cold_start_median_ms": 3,
    }


class ParseTest(unittest.TestCase):
    def test_df_line(self):
        line = "/dev/block/vdc  793488 100 793000  1% /data\r"
        self.assertEqual(measure.free_bytes(line), 793000 * 1024)
        for bad in ("", "Filesystem 1K-blocks Used Available Use% Mounted on",
                    "df: /data: Permission denied"):  # fmt: skip
            self.assertIsNone(measure.free_bytes(bad), bad)

    def test_du_and_total_time(self):
        self.assertEqual(measure.du_bytes("12\t/a\n8\t/b"), 20 * 1024)
        self.assertEqual(measure.du_bytes(""), 0)
        answer = "Status: ok\nThisTime: 7\nTotalTime: 410\nWaitTime: 500"
        self.assertEqual(measure.total_time(answer), 410)
        with self.assertRaises(measure.smoke.SmokeFailure):
            measure.total_time("Status: ok")

    def test_home_label_is_the_apps(self):
        root = pathlib.Path(__file__).resolve().parent.parent
        strings = (root / "app/lib/ui/strings.dart").read_text(encoding="utf-8")
        self.assertIn(f"startCase = '{measure.HOME_LABEL}'", strings)

    def test_application_ids_match_gradle(self):
        root = pathlib.Path(__file__).resolve().parent.parent
        gradle = (root / "app/android/app/build.gradle.kts").read_text()
        self.assertIn(f'applicationId = "{measure.package_of("bazaar")}"', gradle)
        self.assertEqual(gradle.count("applicationIdSuffix"), 1)
        self.assertEqual(measure.package_of("mock"), measure.smoke.PACKAGE)


class InstallTest(unittest.TestCase):
    def test_peak_is_the_least_free_space_seen(self):
        line = "/dev/block/vdc 9 1 {} 1% /data\n"

        def popen(args, stdout):
            stdout.write((line.format(900) + line.format(400) + "junk\n").encode())
            stdout.flush()
            return mock.Mock(**{"poll.return_value": 0})

        with (
            tempfile.TemporaryDirectory() as out,
            mock.patch.object(measure.smoke, "adb"),
            mock.patch.object(measure.smoke, "shell", return_value="Success"),
            mock.patch.object(
                measure, "read_free", side_effect=[1000 * 1024, 700 * 1024]
            ),
            mock.patch.object(measure.subprocess, "Popen", side_effect=popen),
        ):
            found = measure.install("a.apk", pathlib.Path(out), update=True)
        self.assertEqual(found["peak"], 600 * 1024)
        self.assertEqual(found["kept"], 300 * 1024)
        self.assertEqual(found["samples"], 2)


class JudgeTest(unittest.TestCase):
    def test_limit_and_unpacked_libraries(self):
        limit = measure.check_apk_native.INSTALLED_LIMIT
        self.assertEqual(measure.problems_of("compressed", result()), [])
        over = result(installed=limit + 1)
        self.assertEqual(len(measure.problems_of("compressed", over)), 2)
        # The baseline is for comparison only, but must really be uncompressed.
        self.assertEqual(measure.problems_of("baseline", result(lib=0)), [])
        self.assertEqual(len(measure.problems_of("baseline", result())), 2)
        self.assertEqual(len(measure.problems_of("compressed", result(lib=0))), 2)

    def test_runs_every_apk_and_reports_a_failed_one(self):
        def run_variant(flavor, variant, apk, out):
            if (flavor, variant) == ("myket", "compressed"):
                return None, ["broken"]
            return result(), []

        stdout, stderr = io.StringIO(), io.StringIO()
        with tempfile.TemporaryDirectory() as folder:
            root = pathlib.Path(folder)
            for flavor in measure.FLAVORS:
                (root / f"app-x86_64-{flavor}-release.apk").touch()
            argv = ["x", "--compressed", folder, "--baseline", folder]
            with (
                mock.patch.object(measure.sys, "argv", [*argv, "--out", folder]),
                mock.patch.object(measure.smoke.Phone, "wait_for_boot"),
                mock.patch.object(measure.smoke, "adb"),
                mock.patch.object(measure.time, "sleep"),
                mock.patch.object(measure.smoke, "shell", side_effect=["0", "24"]),
                mock.patch.object(measure, "run_variant", side_effect=run_variant),
                contextlib.redirect_stdout(stdout),
                contextlib.redirect_stderr(stderr),
            ):
                self.assertEqual(measure.main(), 1)
            saved = json.loads((root / "results.json").read_text())
        self.assertEqual(list(saved), list(measure.FLAVORS))
        self.assertIn("MEASURE API 24", stdout.getvalue())
        self.assertIn("failed", stdout.getvalue())
        self.assertIn("FAILED: myket compressed: broken", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
