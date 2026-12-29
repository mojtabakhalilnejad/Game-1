import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import validate  # noqa: E402


def fixture():
    """A small valid case: hub choice, code puzzle, branch, accusation, two endings."""
    hints = ["h.a", "h.b", "h.c"]
    msg = {"type": "message", "thread": "main", "from": "boss", "text_key": "t.x"}
    field = lambda i: {"id": i, "prompt_key": "t.x", "solution": "yes",
                       "options": [{"id": "yes", "label_key": "t.x"},
                                   {"id": "no", "label_key": "t.x"}]}
    person = lambda i: {"id": i, "name_key": "t.x", "role_key": "t.x"}
    ending = lambda i, kind: {"id": i, "kind": kind, "title_key": "t.x", "text_key": "t.x"}
    return {
        "schema_version": "0.1.0",
        "case": {"id": "demo", "version": "0.0.1",
                 "engine": {"min": "0.1.0", "max_exclusive": "0.2.0"},
                 "title_key": "t.x", "summary_key": "t.x", "theme": "noir",
                 "estimated_minutes": 5, "default_locale": "fa", "locales": ["fa"],
                 "access": {"type": "free"}, "start_chapter": "one", "start_node": "intro"},
        "characters": [person("boss"), person("player")],
        "assets": [{"id": "pic", "kind": "image", "path": "assets/pic.png",
                    "alt_key": "t.x", "status": "final"}],
        "flags": [{"id": "asked", "initial": 0}],
        "evidence": [{"id": "note", "kind": "document", "title_key": "t.x", "body_key": "t.x"}],
        "timeline": [],
        "chapters": [{"id": "one", "title_key": "t.x", "goal_key": "t.x"}],
        "threads": [{"id": "main", "title_key": "t.x", "characters": ["boss"],
                     "initially_unlocked": True}],
        "nodes": [
            {**msg, "id": "intro", "next": "hub"},
            {"id": "hub", "type": "choice", "thread": "main", "options": [
                {"id": "ask", "text_key": "t.x", "once": True, "next": "reply",
                 "effects": [{"add_evidence": "note"},
                             {"add_to_flag": "asked", "by": 1}]},
                {"id": "go", "text_key": "t.x", "next": "lock",
                 "when": {"has_evidence": "note"}}]},
            {**msg, "id": "reply", "next": "hub"},
            {"id": "lock", "type": "puzzle", "puzzle": "safe", "next": "check"},
            {"id": "check", "type": "branch", "else": "intro",
             "cases": [{"when": {"flag": "asked", "op": "gte", "value": 1}, "next": "blame"}]},
            {"id": "blame", "type": "puzzle", "puzzle": "accuse"},
            {"id": "win", "type": "ending", "ending": "good"},
            {"id": "lose", "type": "ending", "ending": "bad"}],
        "puzzles": [
            {"id": "safe", "type": "code", "prompt_key": "t.x", "hints": hints,
             "solutions": ["12"], "normalize_digits": True},
            {"id": "accuse", "type": "accusation", "prompt_key": "t.x", "hints": hints,
             "fields": [field("who"), field("why")],
             "outcomes": [{"requires_correct": ["who", "why"], "next": "win"},
                          {"requires_correct": [], "next": "lose"}]}],
        "endings": [ending("good", "full"), ending("bad", "wrong")],
    }


VECTORS = (Path(__file__).resolve().parents[3]
           / "packages/engine/test/fixtures/code_normalisation.json")

TEXTS = {k: "متن" for k in ("t.x", "h.a", "h.b", "h.c")}


class ValidatorTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "locales").mkdir()
        (self.root / "assets").mkdir()
        (self.root / "assets/pic.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        self.case, self.texts = fixture(), dict(TEXTS)

    def write(self):
        (self.root / "case.json").write_text(json.dumps(self.case), encoding="utf-8")
        (self.root / "locales/fa.json").write_text(json.dumps(self.texts), encoding="utf-8")

    def run_it(self, **kwargs):
        self.write()
        return validate.validate(self.root, **kwargs)

    def assertCode(self, code, severity="error", **kwargs):
        report, _ = self.run_it(**kwargs)
        found = {(f["code"], f["severity"]) for f in report.findings}
        self.assertIn((code, severity), found, report.findings)

    def node(self, ident):
        return next(n for n in self.case["nodes"] if n["id"] == ident)

    def options(self):
        return self.node("hub")["options"]

    def puzzle(self, i=0):
        return self.case["puzzles"][i]

    def test_valid_fixture(self):
        report, summary = self.run_it()
        self.assertEqual(report.findings, [])
        self.assertEqual(summary["endings_reached"], ["bad", "good"])
        self.assertEqual(summary["shortest_playthrough_nodes"], 8)
        self.assertEqual(summary["longest_simple_path_nodes"], 6)

    def test_schema_stops_early(self):
        del self.node("intro")["next"]
        report, summary = self.run_it()
        self.assertEqual({f["code"] for f in report.findings}, {"SCHEMA"})
        self.assertIn("'next'", report.findings[0]["message"])
        self.assertEqual(report.findings[0]["location"], "case.json:nodes/0")
        self.assertIsNone(summary)

    def test_duplicate_id(self):
        self.case["evidence"].append(dict(self.case["evidence"][0]))
        self.assertCode("DUPLICATE_ID")

    def test_duplicate_json_key(self):
        self.write()
        (self.root / "locales/fa.json").write_text(
            '{"t.x":"a","t.x":"b","h.a":"a","h.b":"b","h.c":"c"}', encoding="utf-8")
        report, _ = validate.validate(self.root)
        self.assertIn("DUPLICATE_KEY", {f["code"] for f in report.findings})

    def test_broken_references(self):
        changes = [
            lambda c: c["case"].update(start_node="nope"),
            lambda c: c["case"].update(start_chapter="nope"),
            lambda c: c["characters"][0].update(avatar="nope"),
            lambda c: c["threads"][0]["characters"].append("nope"),
            lambda c: c["nodes"][0].update({"from": "nope"}),
            lambda c: c["nodes"][1]["options"][0].update(next="nope"),
            lambda c: c["nodes"][1]["options"][1].update(
                when={"all": [{"not": {"visited": "nope"}}]}),
            lambda c: c["nodes"][4]["cases"][0].update(when={"puzzle_solved": "nope"}),
            lambda c: c["nodes"][0].update(effects=[{"reveal_timeline": "nope"}]),
            lambda c: c["puzzles"][0].update(on_solve=[{"unlock_thread": "nope"}]),
            lambda c: c["puzzles"][1]["outcomes"][0].update(next="nope"),
            lambda c: c["nodes"][6].update(ending="nope"),
        ]
        for i, change in enumerate(changes):
            with self.subTest(i):
                self.case = fixture()
                change(self.case)
                self.assertCode("BROKEN_REF")

    def test_texts(self):
        del self.texts["h.a"]
        self.texts.update({"extra": "x", "h.b": " "})
        self.assertCode("TEXT_MISSING")
        self.assertCode("TEXT_EMPTY")
        self.assertCode("TEXT_UNUSED", "warning")

    def test_asset_paths(self):
        for path in ("/etc/passwd", "../x.png", "a/../../x.png", "C:\\x.png"):
            with self.subTest(path):
                self.case["assets"][0]["path"] = path
                self.assertCode("ASSET_PATH")

    def test_asset_status(self):
        self.case["assets"][0]["path"] = "assets/none.png"
        self.assertCode("ASSET_MISSING")
        self.case["assets"][0]["status"] = "planned"
        self.assertCode("ASSET_PLANNED", "warning")
        self.assertCode("ASSET_PLANNED", release=True)

    def test_asset_format(self):
        for data in (b"", b"RIFF\0\0\0\0WEBP"):
            with self.subTest(data):
                (self.root / "assets/pic.png").write_bytes(data)
                self.assertCode("ASSET_FORMAT")
        (self.root / "assets/pic.gif").write_bytes(b"GIF89a")
        self.case["assets"][0]["path"] = "assets/pic.gif"
        self.assertCode("ASSET_FORMAT")

    def test_asset_budget(self):
        png = b"\x89PNG\r\n\x1a\n"
        (self.root / "assets/pic.png").write_bytes(
            png.ljust(validate.MEDIA_BUDGET + 1, b"\0"))
        self.assertCode("ASSET_BUDGET")

    def test_unreachable_and_no_ending(self):
        self.case["nodes"].append({"id": "lost", "type": "message", "thread": "main",
                                   "from": "boss", "text_key": "t.x", "next": "lost"})
        self.assertCode("NODE_UNREACHABLE")
        self.assertCode("NODE_NO_ENDING")

    def test_dead_end(self):
        del self.options()[1]
        self.assertCode("DEAD_END")
        report, _ = self.run_it()
        self.assertNotIn("SOFTLOCK", {f["code"] for f in report.findings})

    def test_softlock(self):
        self.options()[1]["when"] = {"not": {"has_evidence": "note"}}
        self.options().append({"id": "wait", "text_key": "t.x", "next": "reply"})
        self.assertCode("SOFTLOCK")

    def test_condition_never_true(self):
        self.options()[1]["when"] = {"flag": "asked", "op": "gte", "value": 5}
        self.assertCode("CONDITION_NEVER_TRUE")

    def test_puzzle_evidence_missing(self):
        self.case["evidence"].append(
            {"id": "photo", "kind": "photo", "title_key": "t.x", "body_key": "t.x"})
        self.case["puzzles"][0] = {
            "id": "safe", "type": "image_compare", "prompt_key": "t.x",
            "hints": ["h.a", "h.b", "h.c"], "evidence": ["note", "photo"],
            "regions": [{"id": i, "label_key": "t.x"} for i in ("r1", "r2", "r3")],
            "solution": "r1"}
        self.assertCode("PUZZLE_EVIDENCE_MISSING")

    def test_ending_never_reached(self):
        self.case["endings"].append({"id": "extra", "kind": "partial",
                                     "title_key": "t.x", "text_key": "t.x"})
        self.assertCode("ENDING_NEVER_REACHED")

    def test_exploration_cap(self):
        self.assertCode("EXPLORATION_INCOMPLETE", cap=3)

    def test_growing_counter_loop_terminates(self):
        self.node("reply")["effects"] = [{"add_to_flag": "asked", "by": 1}]
        self.options()[0]["once"] = False
        report, _ = self.run_it()
        self.assertEqual(report.findings, [])

    def test_solution_unknown(self):
        self.puzzle(1)["fields"][0]["solution"] = "maybe"
        self.assertCode("SOLUTION_UNKNOWN")

    def test_order_permutation(self):
        self.case["puzzles"][0] = {
            "id": "safe", "type": "order", "prompt_key": "t.x",
            "hints": ["h.a", "h.b", "h.c"],
            "items": [{"id": i, "label_key": "t.x"} for i in ("i1", "i2", "i3")],
            "solution": ["i1", "i2", "i2"]}
        self.assertCode("ORDER_NOT_PERMUTATION")

    def test_code_solutions(self):
        self.puzzle()["solutions"] = ["12", "۱۲", " "]
        self.assertCode("CODE_DUPLICATE")
        self.assertCode("CODE_EMPTY")

    def test_shared_normalisation_vectors(self):
        vectors = json.loads(VECTORS.read_text(encoding="utf-8"))
        self.assertEqual(vectors["max_code_points"], validate.MAX_CODE_LENGTH)
        for v in vectors["normalize"]:
            with self.subTest(v):
                self.assertEqual(validate.normalize_code(v["input"], v["digits"]), v["expected"])
        for v in vectors["match"]:
            with self.subTest(v):
                norm = lambda s: validate.normalize_code(s, v["digits"])
                self.assertEqual(norm(v["input"]) in map(norm, v["solutions"]), v["accepted"])

    def test_solutions_identical_or_empty_after_normalisation(self):
        for pair in (["\u0643\u064a", "\u06a9\u06cc"], ["ab", " A\u200cB "]):
            with self.subTest(pair):
                self.puzzle()["solutions"] = pair
                self.assertCode("CODE_DUPLICATE")
        self.puzzle()["solutions"] = ["\u200c\u0640\u200f"]
        self.assertCode("CODE_EMPTY")

    def test_solution_length(self):
        self.puzzle()["solutions"] = ["1" * 256]
        self.assertEqual(self.codes(), [])
        self.puzzle()["solutions"] = ["1" * 257]
        self.assertCode("CODE_TOO_LONG")

    def test_hint_states_answer(self):
        def found(solution, text):
            self.puzzle()["solutions"] = [solution]
            self.texts["h.b"] = text
            report, _ = self.run_it()
            return [f["severity"] for f in report.findings if f["code"] == "HINT_STATES_ANSWER"]

        self.assertEqual(found("1297", "it is \u06f1\u06f2\u06f9\u06f7."), ["error"])
        self.assertEqual(found("open sesame", "say Open  Sesame!"), ["error"])
        self.assertEqual(found("12", "number 12"), ["warning"])
        self.assertEqual(found("1297", "number 412970"), ["warning"])
        self.assertEqual(found("12", "number 4120"), [])
        self.assertEqual(found("1297", "four digits"), [])

    def test_hint_leak_is_only_checked_for_hints(self):
        self.texts["t.x"] = "12"
        self.assertEqual(self.codes(), [])

    def test_contradiction_opens_before_its_evidence(self):
        for ident in ("photo", "slip"):
            self.case["evidence"].append(
                {"id": ident, "kind": "photo", "title_key": "t.x", "body_key": "t.x"})
        self.case["puzzles"][0] = {
            "id": "safe", "type": "contradiction", "prompt_key": "t.x",
            "hints": ["h.a", "h.b", "h.c"], "statement_key": "t.x", "character": "boss",
            "candidates": ["note", "photo", "slip"], "solution": "photo"}
        self.assertCode("PUZZLE_EVIDENCE_MISSING")
        # Only the solution has to be in hand, not the other candidates.
        self.node("intro")["effects"] = [{"add_evidence": "photo"}]
        self.assertEqual(self.codes(), [])

    def test_outcomes(self):
        self.puzzle(1)["outcomes"] = [
            {"requires_correct": ["who"], "next": "win"},
            {"requires_correct": ["who", "why"], "next": "win"},
            {"requires_correct": ["where"], "next": "lose"}]
        self.assertCode("OUTCOME_SHADOWED")
        self.assertCode("OUTCOME_UNKNOWN_FIELD")
        self.assertCode("OUTCOME_NO_FALLBACK")

    def test_puzzle_next(self):
        self.node("blame")["next"] = "win"
        del self.node("lock")["next"]
        self.assertCode("ACCUSATION_HAS_NEXT")
        self.assertCode("PUZZLE_NO_NEXT")

    def test_flag_types(self):
        self.options()[0]["effects"].append({"set_flag": "asked", "value": True})
        self.assertCode("FLAG_TYPE")

    def test_engine(self):
        self.assertCode("ENGINE_UNSUPPORTED", engine="0.2.0")
        self.case["case"]["engine"]["max_exclusive"] = "0.1.0"
        self.assertCode("ENGINE_RANGE")

    def codes(self, **kwargs):
        report, _ = self.run_it(**kwargs)
        return [(f["code"], f["location"]) for f in report.findings]

    def message(self, ident, target, **extra):
        node = {"id": ident, "type": "message", "thread": "main", "from": "boss",
                "text_key": "t.x", "next": target, **extra}
        self.case["nodes"].append(node)
        return node

    def test_on_solve_applies_only_once(self):
        self.puzzle()["on_solve"] = [{"add_to_flag": "asked", "by": 1}]
        check = self.node("check")
        check["cases"][0]["when"]["value"] = 3
        check["else"] = "lock"
        report, _ = self.run_it()
        self.assertTrue(report.failed, report.findings)
        self.assertIn(("SOFTLOCK", "nodes[check]"), self.codes())

    def test_solved_puzzle_is_not_reopened(self):
        # A second visit must go straight to next without applying on_solve.
        self.puzzle()["on_solve"] = [{"set_flag": "asked", "value": 0}]
        self.message("raise", "lock", effects=[{"set_flag": "asked", "value": 1}])
        check = self.node("check")
        check["else"] = "raise"
        self.assertEqual(self.codes(), [])

    def test_accusation_reentry(self):
        self.puzzle(1)["outcomes"][1]["next"] = "retry"
        self.message("retry", "blame")
        self.assertIn(("ACCUSATION_REENTRY", "nodes[blame]"), self.codes())

    def test_branch_case_shadowed(self):
        cases = self.node("check")["cases"]
        cases.append({"when": dict(cases[0]["when"]), "next": "shadow"})
        self.message("shadow", "blame")
        self.assertIn(("CASE_NEVER_SELECTED", "nodes[check].cases[1]"), self.codes())

    def test_overlapping_case_that_is_sometimes_selected(self):
        self.node("check")["cases"] = [
            {"when": {"flag": "asked", "op": "gte", "value": 2}, "next": "blame"},
            {"when": {"flag": "asked", "op": "gte", "value": 1}, "next": "blame"}]
        self.options()[0]["once"] = False
        self.assertEqual(self.codes(), [])

    def test_node_never_reached(self):
        self.message("never", "blame")
        self.node("check")["else"] = "never"
        codes = self.codes()
        self.assertIn(("NODE_NEVER_REACHED", "nodes[never]"), codes)
        self.assertNotIn(("NODE_UNREACHABLE", "nodes[never]"), codes)
        self.assertNotIn("NODE_NEVER_REACHED", [c for c, _ in self.codes(cap=3)])

    def test_unreachable_node_reported_once(self):
        self.message("lost", "blame")
        codes = self.codes()
        self.assertEqual([c for c, where in codes if where == "nodes[lost]"],
                         ["NODE_UNREACHABLE"])

    def test_thread_locked(self):
        self.case["threads"][0]["initially_unlocked"] = False
        codes = self.codes()
        self.assertIn(("THREAD_LOCKED", "nodes[intro]"), codes)
        self.assertIn(("THREAD_LOCKED", "nodes[hub]"), codes)

    def test_thread_unlocked_by_own_effects(self):
        self.case["threads"][0]["initially_unlocked"] = False
        self.node("intro")["effects"] = [{"unlock_thread": "main"}]
        self.assertEqual(self.codes(), [])

    def test_thread_unlocked_on_one_route_only(self):
        self.case["threads"].append({"id": "side", "title_key": "t.x",
                                     "characters": ["boss"], "initially_unlocked": False})
        self.node("reply")["thread"] = "side"
        self.options()[0]["effects"].append({"unlock_thread": "side"})
        self.assertEqual(self.codes(), [])
        del self.options()[0]["effects"][-1]
        self.assertIn(("THREAD_LOCKED", "nodes[reply]"), self.codes())

    def test_exit_codes_and_json(self):
        self.write()
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(validate.main([str(self.root), "--json"]), 0)
            self.assertTrue(json.loads(out.getvalue())["ok"])
            self.assertEqual(validate.main([str(self.root), "--engine", "9.0.0"]), 1)
            self.assertEqual(validate.main([str(self.root / "missing")]), 2)


    def test_contradiction_needs_its_solution_collected(self):
        self.case["evidence"].append(dict(self.case["evidence"][0], id="late"))
        self.case["puzzles"][0] = {
            "id": "safe", "type": "contradiction", "prompt_key": "t.x",
            "hints": ["h.a", "h.b", "h.c"], "statement_key": "t.x", "character": "boss",
            "candidates": ["note", "late", "other"], "solution": "late"}
        self.case["evidence"].append(dict(self.case["evidence"][0], id="other"))
        self.assertIn("PUZZLE_EVIDENCE_MISSING", self.found())

    def found(self):
        return {code for code, _ in self.codes()}

    def nest(self, count):
        """Wraps the branch condition; its leaf is then at level 6 + count."""
        case = self.node("check")["cases"][0]
        for _ in range(count):
            case["when"] = {"not": case["when"]}

    def test_depth_limit(self):
        self.nest(validate.MAX_JSON_DEPTH - 6)
        self.assertNotIn("JSON_TOO_DEEP", self.found())  # and no recursion error

    def test_past_depth_limit(self):
        self.nest(validate.MAX_JSON_DEPTH - 5)
        self.assertEqual({"JSON_TOO_DEEP"}, self.found())

    def test_unsafe_number_stops_early(self):
        for value in (validate.MAX_SAFE_INTEGER + 1, 1.0):
            self.case["case"]["estimated_minutes"] = value
            self.assertEqual({"NUMBER_NOT_SAFE_INTEGER"}, self.found())

    def test_flag_overflow_on_an_unobserved_flag(self):
        self.case["flags"].append({"id": "big", "initial": validate.MAX_SAFE_INTEGER})
        self.node("intro")["effects"] = [{"add_to_flag": "big", "by": 1}]
        self.assertIn("FLAG_OUT_OF_RANGE", self.found())

    def test_flag_overflow_on_a_compared_flag(self):
        self.case["flags"][0]["initial"] = validate.MAX_SAFE_INTEGER
        self.assertIn("FLAG_OUT_OF_RANGE", self.found())

    def test_large_flag_within_range(self):
        self.case["flags"].append({"id": "big", "initial": validate.MAX_SAFE_INTEGER - 1})
        self.node("intro")["effects"] = [{"add_to_flag": "big", "by": 1}]
        self.assertNotIn("FLAG_OUT_OF_RANGE", self.found())


class StrictJsonVectorTest(unittest.TestCase):
    """The same vectors as the engine's strict_json_test.dart."""

    def verdict(self, text):
        report = validate.Report()
        try:
            validate.parse_strict(text, "v", report)
        except ValueError:
            return "invalid"
        names = {"DUPLICATE_KEY": "duplicate_key", "NUMBER_NOT_SAFE_INTEGER": "number",
                 "JSON_TOO_DEEP": "too_deep"}
        found = {names[f["code"]] for f in report.findings}
        return found.pop() if found else "ok"

    def test_vectors(self):
        path = Path(__file__).resolve().parents[3] / "packages/engine/test/fixtures/strict_json.json"
        vectors = json.loads(path.read_text(encoding="utf-8"))
        self.assertGreater(len(vectors), 20)
        for vector in vectors:
            with self.subTest(vector["name"]):
                self.assertEqual(vector["verdict"], self.verdict(vector["text"]))

if __name__ == "__main__":
    unittest.main()
