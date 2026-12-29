import pathlib
import unittest

import emulator_smoke as smoke

SHA = "0123456789abcdef0123456789abcdef01234567"


def line(message, tag="flutter", level="I", pid=100):
    return f"12-29 10:00:00.000  {pid}  {pid} {level} {tag:<8}: {message}"


def report(result="NOT ELIGIBLE", commit=SHA):
    return [
        "Benchmark report (one run)",
        f"Commit: {commit}",
        "",
        f"Result of this run: {result}",
        "  - emulator",
    ]


def log_of(lines, end=True):
    out = [line(f"BENCH| {text}") for text in lines]
    return "\n".join(out + ([line("BENCH| END")] if end else []))


class ReportTest(unittest.TestCase):
    def test_reads_the_report_between_other_lines(self):
        log = line("noise") + "\n" + log_of(report()) + "\n" + line("x", "art")
        self.assertEqual(smoke.report_from_log(log), "\n".join(report()))

    def test_unfinished_report_is_none(self):
        self.assertIsNone(smoke.report_from_log(log_of(report(), end=False)))

    def test_empty_line_without_trailing_space(self):
        log = log_of(report()).replace("BENCH| \n", "BENCH|\n")
        self.assertEqual(smoke.report_from_log(log), "\n".join(report()))

    def test_accepted_results(self):
        for result in ("NOT ELIGIBLE", "INVALID"):
            self.assertEqual(smoke.report_problems("\n".join(report(result)), SHA), [])

    def test_other_results_and_commits_fail(self):
        for result in ("PASS", "FAIL", "N/A"):
            text = "\n".join(report(result))
            self.assertEqual(len(smoke.report_problems(text, SHA)), 1, result)
        text = "\n".join(report(commit="unavailable"))
        self.assertEqual(len(smoke.report_problems(text, SHA)), 1)


class CrashTest(unittest.TestCase):
    def test_our_crashes_and_flutter_errors_are_found(self):
        for bad in (
            line(f"Process: {smoke.PACKAGE}, PID: 100", "AndroidRuntime", "E"),
            line(f"pid: 100  >>> {smoke.PACKAGE} <<<", "DEBUG", "F"),
            line("Fatal signal 11 (SIGSEGV)", "libc", "F"),
            line("[ERROR:flutter/runtime/x.cc(1)] Unhandled Exception: no", level="E"),
            line("Another exception was thrown: no"),
        ):
            self.assertEqual(smoke.crash_lines(bad, {100}), [bad])

    def test_other_processes_and_report_lines_are_ignored(self):
        log = "\n".join(
            [
                line("Process: com.android.phone, PID: 7", "AndroidRuntime", "E"),
                line("Fatal signal 6 (SIGABRT)", "libc", "F", pid=7),
                log_of(report()),
            ]
        )
        self.assertEqual(smoke.crash_lines(log, {100}), [])


class UiTest(unittest.TestCase):
    def test_finds_the_center_of_a_labelled_node(self):
        xml = (
            "<hierarchy><node text='' content-desc='' bounds='[0,0][720,1280]'>"
            f"<node text='' content-desc='{smoke.OPEN_CHAT}' "
            "bounds='[100,200][300,260]'/></node></hierarchy>"
        )
        self.assertEqual(smoke.find_center(xml, smoke.OPEN_CHAT), (200, 230))
        self.assertIsNone(smoke.find_center(xml, smoke.COPY_REPORT))
        self.assertIsNone(smoke.find_center("", smoke.OPEN_CHAT))

    def test_labels_match_the_app(self):
        root = pathlib.Path(__file__).resolve().parent.parent
        strings = (root / "app/lib/ui/strings.dart").read_text(encoding="utf-8")
        for label in (
            smoke.DEVELOPER_TOOLS,
            smoke.OPEN_CHAT,
            smoke.START_BENCHMARK,
            smoke.COPY_REPORT,
        ):
            self.assertIn(f"'{label}'", strings)
        report_dart = (root / "app/lib/proof/report.dart").read_text(encoding="utf-8")
        self.assertIn(f"'{smoke.PREFIX.strip()}'", report_dart)


if __name__ == "__main__":
    unittest.main()
