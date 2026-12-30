import os
import pathlib
import re
import subprocess
import tempfile
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parent / "check_page_16k.sh"
GOOD = {
    "getprop ro.build.version.sdk": "36",
    "getconf PAGE_SIZE": "16384",
    "getprop bionic.linker.16kb.app_compat.enabled": "false",
    "getprop pm.16kb.app_compat.disabled": "true",
}


class CheckPage16kTest(unittest.TestCase):
    def check(self, api="36", fails=False, **changes):
        """Runs the script with an adb that answers as GOOD with changes, which
        name the last word of the question."""
        with tempfile.TemporaryDirectory() as folder:
            lines = ["#!/bin/sh", 'case "$*" in']
            for question, answer in GOOD.items():
                for word, other in changes.items():
                    if question.endswith(word.replace("__", ".")):
                        answer = other
                # adb ends lines as a terminal does.
                lines.append(f"'shell {question}') printf '{answer}\\r\\n' ;;")
            lines += ["*) exit 9 ;;", "esac", f"exit {int(fails)}"]
            adb = pathlib.Path(folder, "adb")
            adb.write_text("\n".join(lines) + "\n")
            adb.chmod(0o755)
            done = subprocess.run(
                [str(SCRIPT), api],
                env={**os.environ, "PATH": f"{folder}:{os.environ['PATH']}"},
                capture_output=True,
                text=True,
            )
        return done.returncode, done.stdout, done.stderr

    def test_the_right_conditions_pass_and_are_printed(self):
        code, out, err = self.check()
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(
            out,
            "PAGE16K-CONDITIONS| sdk=36 page_size=16384 "
            "bionic.linker.16kb.app_compat.enabled=false "
            "pm.16kb.app_compat.disabled=true\n",
        )

    def test_any_other_condition_fails(self):
        for changes in (
            {"version__sdk": "35"},
            {"PAGE_SIZE": "4096"},
            {"app_compat__enabled": "true"},
            {"app_compat__enabled": ""},
            {"app_compat__disabled": "false"},
            {"app_compat__disabled": ""},
        ):
            with self.subTest(changes):
                code, out, err = self.check(**changes)
                self.assertEqual((code, out), (1, ""))
                self.assertIn("expected", err)

    def test_a_silent_or_failing_phone_fails(self):
        code, out, _ = self.check(fails=True)
        self.assertNotEqual(code, 0)
        self.assertEqual(out, "")


class WorkflowTest(unittest.TestCase):
    def test_every_guard_of_the_android_workflow_runs_before_the_upload(self):
        folder = SCRIPT.parent.parent / ".github/workflows"
        guard = r"^ +python3 (tool/check_apk_\w+\.py)"
        android = (folder / "android.yml").read_text(encoding="utf-8")
        job = android[android.index("\n  apk:\n") :]
        step = job[job.index("- name: Check sizes") :]
        wanted = re.findall(guard, step[: step.index("sha256sum")], re.M)
        self.assertIn("tool/check_apk_cases.py", wanted)

        text = (folder / "page-16k.yml").read_text(encoding="utf-8")
        before = text[: text.index("uses: actions/upload-artifact")]
        self.assertEqual(sorted(re.findall(guard, before, re.M)), sorted(wanted))
        self.assertIn("-gt 20000000", before)


if __name__ == "__main__":
    unittest.main()
