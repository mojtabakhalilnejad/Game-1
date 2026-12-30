"""Agreement with the engine: the validator's side of the shared expectations."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import test_validate
import parity  # noqa: E402, test_validate puts it on the path

ROOT = Path(__file__).resolve().parents[3]
FIXTURES = ROOT / "packages/engine/test/fixtures"


def read(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class SharedPackagesTest(unittest.TestCase):
    """The same packages as the engine's parity_packages_test.dart."""

    def test_verdicts(self):
        shared = read("packages.json")
        base = read(shared["base"])
        self.assertGreater(len(shared["cases"]), 20)
        for case in shared["cases"]:
            with self.subTest(case["name"]), tempfile.TemporaryDirectory() as tmp:
                package = parity.apply(base, case["ops"])
                self.assertEqual(parity.verdict(package, Path(tmp)), case["validator"])


class SharedTextTest(unittest.TestCase):
    """The same bytes as the app's text_parity_test.dart."""

    def files(self, shared, case):
        found = {"case": (FIXTURES / shared["base"]).read_bytes(),
                 "locale": shared["locale"].encode("utf-8")}
        data = found[case.get("file", "locale")]
        if "at" in case:
            at = case["at"].encode("utf-8")
            self.assertIn(at, data)
            data = data.replace(at, bytes.fromhex(case["put"]), 1)
        if "utf16" in case:
            mark = b"\xff\xfe" if case["utf16"] == "le" else b"\xfe\xff"
            data = mark + data.decode("utf-8").encode("utf-16-" + case["utf16"])
        found[case.get("file", "locale")] = bytes.fromhex(case.get("prefix", "")) + data
        return found

    def test_verdicts(self):
        shared = read("text_packages.json")
        for case in shared["cases"]:
            with self.subTest(case["name"]), tempfile.TemporaryDirectory() as tmp:
                root, files = Path(tmp), self.files(shared, case)
                (root / "locales").mkdir()
                (root / "case.json").write_bytes(files["case"])
                (root / "locales/fa.json").write_bytes(files["locale"])
                try:
                    report, _ = test_validate.validate.validate(root)
                    codes = {f["code"] for f in report.findings if f["severity"] == "error"}
                except test_validate.validate.IOProblem:
                    codes = {"unreadable"}
                expected = set() if case["validator"] == "ok" else {case["validator"]}
                self.assertEqual(codes, expected)


class AutomaticChainTest(test_validate.ValidatorTest):
    """One action passes through at most 1000 nodes in the engine."""


    def loop(self, rounds):
        self.node("check")["cases"] = [
            {"when": {"flag": "asked", "op": "gte", "value": rounds}, "next": "blame"}]
        self.node("check")["else"] = "again"
        self.node("check")["effects"] = [{"add_to_flag": "asked", "by": 1}]
        # "lock" is solved by then, has no on_solve and no condition names it,
        # so the engine passes through it on every round.
        self.case["nodes"].append({"id": "again", "type": "branch", "else": "lock",
                                   "cases": [{"when": {"visited": "intro"}, "next": "lock"}]})
        self.node("lock")["next"] = "check"

    def test_long_loop_through_a_solved_puzzle(self):
        self.loop(600)
        self.assertIn("AUTOMATIC_CHAIN_TOO_LONG", self.found())

    def test_short_loop_through_a_solved_puzzle(self):
        self.loop(20)
        self.assertEqual(self.codes(), [])

    def test_loop_that_never_ends(self):
        self.node("check")["else"] = "spin"
        self.node("check")["cases"][0]["when"]["value"] = 5
        self.case["nodes"].append({"id": "spin", "type": "branch", "else": "check",
                                   "cases": [{"when": {"visited": "spin"}, "next": "check"}]})
        self.assertIn("AUTOMATIC_CHAIN_TOO_LONG", self.found())


class ExportTest(unittest.TestCase):
    def test_graph_refuses_a_symlinked_case(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "case.json").symlink_to(ROOT / "scenarios/nilan-folio/case.json")
            err = io.StringIO()
            with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as stop:
                parity.main(["graph", tmp])
            self.assertEqual(stop.exception.code, 2)
            self.assertIn("symlink", err.getvalue())

    def test_generator_is_deterministic(self):
        self.assertEqual(parity.scenario(7), parity.scenario(7))
        self.assertNotEqual(parity.scenario(7), parity.scenario(8))

    def test_tracking_less_gives_the_same_findings(self):
        for item in parity.scenarios(0, 100):
            with self.subTest(seed=item["seed"]):
                self.assertEqual(item["narrow_codes"], item["graph"]["codes"])

    def test_case_1(self):
        case = json.loads((ROOT / "scenarios/nilan-folio/case.json").read_text(encoding="utf-8"))
        narrow = parity.graph(case, full=False)
        self.assertEqual(narrow["validator_states"], 2721)
        self.assertEqual(narrow["codes"], [])
        self.assertEqual(len(narrow["endings"]), 3)


def load_tests(loader, tests, pattern):
    """AutomaticChainTest borrows the helpers of ValidatorTest, not its tests."""
    suite = unittest.TestSuite()
    for case in (SharedPackagesTest, SharedTextTest, ExportTest):
        suite.addTests(loader.loadTestsFromTestCase(case))
    for name in vars(AutomaticChainTest):
        if name.startswith("test_"):
            suite.addTest(AutomaticChainTest(name))
    return suite
