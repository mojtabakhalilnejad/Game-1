import contextlib
import io
import json
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import validate  # noqa: E402


def picture(kind, size=(64, 64), frames=1):
    """A real image file, noisy so that its pixel data is most of it."""
    images = [Image.effect_noise(size, 40 + i).convert("RGB") for i in range(frames)]
    out = io.BytesIO()
    extra = {"save_all": True, "append_images": images[1:]} if frames > 1 else {}
    images[0].save(out, kind, **extra)
    return out.getvalue()


def png_header(width, height):
    """A PNG that declares a size and holds almost no pixel data."""
    def chunk(name, data):
        return (struct.pack(">I", len(data)) + name + data
                + struct.pack(">I", zlib.crc32(name + data)))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\0" * 8)) + chunk(b"IEND", b""))


def webp_header(width, height):
    body = (b"WEBPVP8X" + struct.pack("<I", 10) + bytes(4)
            + (width - 1).to_bytes(3, "little") + (height - 1).to_bytes(3, "little"))
    return b"RIFF" + struct.pack("<I", len(body)) + body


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
        (self.root / "assets/pic.png").write_bytes(picture("PNG"))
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

    def test_asset_path_not_in_plain_form(self):
        # The file exists, but the app looks a path up exactly as written.
        for path in ("./assets/pic.png", "assets/./pic.png", "assets//pic.png",
                     "assets/pic.png/"):
            with self.subTest(path):
                self.case["assets"][0]["path"] = path
                self.assertCode("ASSET_PATH")

    def test_asset_with_a_resolution_variant(self):
        # Flutter bundles these unasked and shows one instead on dense screens.
        for folder in ("2x", "3.0x"):
            with self.subTest(folder):
                (self.root / "assets" / folder).mkdir()
                variant = self.root / "assets" / folder / "pic.png"
                variant.write_bytes(b"never checked")
                self.assertCode("ASSET_PATH")
                variant.unlink()

    def unlisted(self):
        report, _ = self.run_it(release=True)
        return [f["location"] for f in report.findings
                if f["code"] == "PACKAGE_UNLISTED_FILE"]

    def test_named_files_are_accepted(self):
        (self.root / "assets/deep/er").mkdir(parents=True)
        (self.root / "assets/deep/er/two.png").write_bytes(picture("PNG"))
        self.case["assets"].append({**self.case["assets"][0], "id": "two",
                                    "path": "assets/deep/er/two.png"})
        (self.root / "pubspec.yaml").write_text("name: x\n")
        (self.root / "assets/empty").mkdir()
        self.assertEqual(self.run_it(release=True)[0].findings, [])

    def test_a_file_the_case_does_not_name(self):
        # Flutter would bundle these, and nothing else looks into them.
        for name, data in (
            ("assets/extra.png", b"not a picture"),
            ("assets/extra.png", picture("PNG")),
            ("assets/notes.txt", b"x"),
            ("assets/2x/pic.png", picture("PNG")),
            ("assets/2x/other.png", b"x"),
            ("assets/art3.5x/pic.png", b"x"),
            ("assets/nested/more/pic.png", picture("PNG")),
            ("assets/.hidden.png", b"x"),
            ("assets/.hidden/pic.png", b"x"),
            ("assets/PIC.PNG", picture("PNG")),
            ("assets/Pic.png", picture("PNG")),
            ("Assets/pic.png", b"x"),
            ("locales/en.json", b"{}"),
            ("locales/fa.JSON", b"{}"),
            ("2x/case.json", b"{}"),
            ("extra.json", b"{}"),
        ):
            with self.subTest(name):
                file = self.root / name
                made = [p for p in file.parents if not p.exists()]
                file.parent.mkdir(parents=True, exist_ok=True)
                if file.exists():
                    self.skipTest("this disk ignores case")
                file.write_bytes(data)
                self.assertEqual(self.unlisted(), [name])
                file.unlink()
                for folder in made:
                    folder.rmdir()

    def test_an_unlisted_symlink(self):
        (self.root / "assets/link.png").symlink_to("pic.png")
        self.assertEqual(self.unlisted(), ["assets/link.png"])
        self.assertCode("PACKAGE_SYMLINK")

    def test_asset_spelling_on_a_disk_that_ignores_case(self):
        self.case["assets"][0]["path"] = "assets/PIC.png"
        with mock.patch.object(Path, "is_file", return_value=True):
            self.assertCode("ASSET_MISSING")

    def test_locale_spelling_on_a_disk_that_ignores_case(self):
        report = validate.Report()
        path = self.root / "locales/fa.json"
        with mock.patch.object(Path, "read_text", return_value="{}"):
            path.write_text("{}", encoding="utf-8")
            self.assertEqual(validate.load_json(path, "locales/fa.json", report), {})
            # As on such a disk: only FA.json is listed, yet fa.json opens.
            path.rename(self.root / "locales/FA.json")
            with self.assertRaisesRegex(validate.IOProblem, "spelled"):
                validate.load_json(path, "locales/fa.json", report)

    def test_asset_symlink_leaving_the_package(self):
        with tempfile.TemporaryDirectory() as outside:
            target = Path(outside) / "pic.png"
            target.write_bytes(picture("PNG"))
            (self.root / "assets/link.png").symlink_to(target)
            self.case["assets"][0]["path"] = "assets/link.png"
            self.assertCode("ASSET_PATH")

    def outside(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        return Path(tmp.name)

    def link(self, relative, target):
        """Replaces a part of the written package by a symlink to target."""
        path = self.root / relative
        if path.exists():
            path.rename(self.outside() / "moved")
        path.symlink_to(target)

    def assertRefusedToRead(self, link):
        with self.assertRaisesRegex(validate.IOProblem, f"'{link}' is a symlink"):
            validate.validate(self.root, release=True)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(validate.main([str(self.root), "--release"]), 2)
        self.assertIn("symlink", err.getvalue())

    def test_package_file_symlinked_outside(self):
        for relative in ("case.json", "locales/fa.json", "locales"):
            with self.subTest(relative):
                self.setUp()
                self.write()
                # The target has the very content that was valid in place.
                target = self.outside() / "target"
                (self.root / relative).rename(target)
                (self.root / relative).symlink_to(target)
                self.assertRefusedToRead(relative)

    def test_package_file_symlinked_inside(self):
        for relative in ("case.json", "locales/fa.json"):
            with self.subTest(relative):
                self.setUp()
                self.write()
                (self.root / relative).rename(self.root / "real.json")
                (self.root / relative).symlink_to(self.root / "real.json")
                self.assertRefusedToRead(relative)

    def test_package_file_dangling_or_looping_symlink(self):
        for relative in ("case.json", "locales/fa.json"):
            for target in ("nowhere", Path(relative).name):
                with self.subTest(relative, target=target):
                    self.setUp()
                    self.write()
                    self.link(relative, target)
                    self.assertRefusedToRead(relative)

    def test_asset_symlink_inside_the_package(self):
        cases = {"assets/link.png": ("assets/link.png", "pic.png"),
                 "linked/pic.png": ("linked", "assets"),
                 "assets/gone.png": ("assets/gone.png", "nowhere"),
                 "assets/loop.png": ("assets/loop.png", "loop.png")}
        for path, (link, target) in cases.items():
            for status in ("final", "planned"):
                with self.subTest(path, status=status):
                    self.setUp()
                    (self.root / link).symlink_to(target)
                    self.case["assets"][0].update(path=path, status=status)
                    self.assertCode("ASSET_PATH")
                    self.assertCode("PACKAGE_SYMLINK")

    def test_asset_folder_symlinked_outside(self):
        target = self.outside() / "assets"
        (self.root / "assets").rename(target)
        (self.root / "assets").symlink_to(target)
        self.case["assets"][0].update(path="assets/pic.png", status="final")
        self.assertCode("ASSET_PATH", release=True)

    def test_symlink_nothing_refers_to(self):
        # Flutter bundles a listed folder whole.
        (self.root / "assets/extra.png").symlink_to(self.outside() / "nowhere")
        self.assertCode("PACKAGE_SYMLINK")

    def test_package_reached_through_a_symlink(self):
        self.case["assets"][0].update(path="assets/pic.png", status="final")
        self.write()
        parent = self.outside()
        (parent / "case").symlink_to(self.root)
        (parent / "above").symlink_to(self.root.parent)
        for root in (parent / "case", parent / "above" / self.root.name):
            with self.subTest(str(root)):
                report, summary = validate.validate(root, release=True)
                self.assertEqual(report.findings, [])
                self.assertIsNotNone(summary)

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

    def test_a_damaged_file_is_not_accepted_for_its_suffix(self):
        for kind, name in (("audio", "a.ogg"), ("video", "a.mp4"), ("audio", "a.png"),
                           ("image", "a.ogg")):
            with self.subTest(kind=kind, name=name):
                self.use_image(name, b"OggS damaged")
                self.case["assets"][0]["kind"] = kind
                self.assertCode("ASSET_FORMAT")

    def test_upper_case_suffix(self):
        self.use_image("a.PNG", picture("PNG"))
        self.assertCode("ASSET_FORMAT")

    def test_planned_file_that_exists(self):
        for kind in ("image", "audio", "video"):
            with self.subTest(kind):
                self.case["assets"][0].update(kind=kind, status="planned")
                self.assertCode("ASSET_PLANNED")  # an error without --release

    def use_image(self, name, data):
        (self.root / self.case["assets"][0]["path"]).unlink()  # no longer named
        (self.root / "assets" / name).write_bytes(data)
        self.case["assets"][0]["path"] = f"assets/{name}"

    def image_codes(self):
        report, _ = self.run_it()
        return {f["code"] for f in report.findings}

    def test_valid_images(self):
        lossless, alpha = io.BytesIO(), io.BytesIO()
        Image.new("RGB", (64, 64)).save(lossless, "WEBP", lossless=True)
        Image.new("RGBA", (64, 64), (1, 2, 3, 4)).save(alpha, "WEBP")  # VP8X
        for name, data in (("a.png", picture("PNG")), ("a.webp", picture("WEBP")),
                           ("a.jpg", picture("JPEG")), ("a.jpeg", picture("JPEG")),
                           ("l.webp", lossless.getvalue()), ("x.webp", alpha.getvalue()),
                           ("max.png", picture("PNG", (validate.MAX_IMAGE_SIDE, 1))),
                           ("max.webp", picture("WEBP", (1, validate.MAX_IMAGE_SIDE)))):
            with self.subTest(name):
                self.use_image(name, data)
                self.assertEqual(self.image_codes(), set())

    def test_truncated_images(self):
        for kind, name in (("PNG", "a.png"), ("WEBP", "a.webp"), ("JPEG", "a.jpg")):
            data = picture(kind)
            # Only the start, the middle of the pixel data, and almost all of it.
            for length in (16, 40, len(data) // 2, len(data) - 8, len(data) - 1):
                with self.subTest(kind=kind, length=length):
                    self.use_image(name, data[:length])
                    self.assertCode("ASSET_CORRUPT")

    def test_corrupt_png_pixel_data(self):
        data = bytearray(picture("PNG"))
        data[len(data) // 2] ^= 0xFF
        self.use_image("a.png", bytes(data))
        self.assertCode("ASSET_CORRUPT")

    def test_wrong_suffix(self):
        for name, kind in (("a.webp", "PNG"), ("a.png", "WEBP"), ("a.png", "JPEG"),
                           ("a.jpg", "PNG")):
            with self.subTest(name=name, kind=kind):
                self.use_image(name, picture(kind))
                self.assertCode("ASSET_FORMAT")

    def test_oversized_images(self):
        over = validate.MAX_IMAGE_SIDE + 1
        for name, data in (("a.png", png_header(over, 1)),
                           ("a.png", png_header(20_000, 20_000)),
                           ("a.png", png_header(2**31 - 1, 2**31 - 1)),
                           ("a.webp", webp_header(1, over)),
                           ("a.webp", webp_header(16_383, 16_383)),
                           ("a.webp", picture("WEBP", (over, 1))),
                           ("a.jpg", picture("JPEG", (1, over)))):
            with self.subTest(name=name, size=len(data)):
                self.use_image(name, data)
                self.assertCode("ASSET_DIMENSIONS")

    def test_animated_images(self):
        for name, kind in (("a.webp", "WEBP"), ("a.png", "PNG")):
            with self.subTest(name):
                self.use_image(name, picture(kind, frames=3))
                self.assertCode("ASSET_ANIMATED")

    def test_garbage_after_a_signature_is_reported(self):
        for name, start in (("a.png", b"\x89PNG\r\n\x1a\n"), ("a.jpg", b"\xff\xd8\xff"),
                            ("a.webp", b"RIFF\x40\0\0\0WEBPVP8 "),
                            ("a.webp", b"RIFF\x40\0\0\0WEBPVP8L"),
                            ("a.webp", b"RIFF\x40\0\0\0WEBPJUNK")):
            for tail in (b"", b"\xff" * 64, bytes(64)):
                with self.subTest(name=name, start=start, tail=len(tail)):
                    self.use_image(name, start + tail)
                    self.assertCode("ASSET_CORRUPT")

    def test_case_one_passes_release(self):
        case = Path(__file__).resolve().parents[3] / "scenarios/nilan-folio"
        report, _ = validate.validate(case, release=True)
        self.assertEqual(report.findings, [])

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

class ScoringTest(unittest.TestCase):
    """The optional report card. The fixture's two endings follow one report."""

    # The fixture and helpers of ValidatorTest, without running its tests again.
    write, run_it, assertCode, codes, message, node, options, puzzle = (
        ValidatorTest.write, ValidatorTest.run_it, ValidatorTest.assertCode,
        ValidatorTest.codes, ValidatorTest.message, ValidatorTest.node,
        ValidatorTest.options, ValidatorTest.puzzle)

    def setUp(self):
        ValidatorTest.setUp(self)
        self.case["case"]["engine"]["min"] = "0.1.1"
        self.case["scoring"] = {"version": 1, "sections": [
            {"id": "work", "title_key": "t.x", "criteria": [
                self.criterion("safe", 40, {"wrong_answers_at_most":
                                            {"puzzle": "safe", "count": 0}}),
                self.criterion("asked", 30, {"flag": "asked", "op": "gte", "value": 2}),
                self.criterion("report", 30, {"report_correct": ["who", "why"]})]}]}
        self.options()[0]["once"] = False

    def criterion(self, ident, points, when):
        return {"id": ident, "points": points, "when": when, "met_key": "t.x"}

    def criteria(self):
        return self.case["scoring"]["sections"][0]["criteria"]

    def unreachable(self):
        report, _ = self.run_it()
        return [f["message"] for f in report.findings if f["code"] == "SCORE_UNREACHABLE"]

    def test_valid_rubric(self):
        self.assertEqual(self.codes(), [])

    def test_points_and_text(self):
        self.criteria()[0]["points"] = 41
        self.criteria()[0]["missed_key"] = "t.gone"
        self.assertCode("SCORE_TOTAL")
        self.assertCode("TEXT_MISSING")

    def test_criteria_that_exclude_each_other(self):
        # Each can be met, but the option that gives the note closes the other.
        self.criteria()[0]["when"] = {"has_evidence": "note"}
        self.criteria()[1]["when"] = {"not": {"has_evidence": "note"}}
        always = {"flag": "asked", "op": "gte", "value": 0}
        self.options()[1]["when"] = self.node("check")["cases"][0]["when"] = always
        (message,) = self.unreachable()
        self.assertIn("not met together with the rest: ", message)

    def test_criterion_never_met(self):
        # "bad" is visited only after the report, which is too late.
        self.message("after", "lose")
        self.puzzle(1)["outcomes"][1]["next"] = "after"
        self.criteria()[1]["when"] = {"visited": "after"}
        (message,) = self.unreachable()
        self.assertIn("never met: asked", message)

    def test_judged_at_the_ending_without_an_accusation(self):
        self.case["puzzles"].pop()
        self.case["nodes"] = [n for n in self.case["nodes"] if n["id"] not in ("blame", "lose")]
        self.case["endings"].pop()
        self.node("check")["cases"][0]["next"] = "win"
        self.criteria()[2]["when"] = {"visited": "win"}
        self.assertEqual(self.codes(), [])

    def add_route_without_report(self):
        self.options().append({"id": "leave", "text_key": "t.x", "next": "left"})
        self.case["nodes"].append({"id": "left", "type": "ending", "ending": "good"})
        self.criteria()[0]["when"] = {"visited": "left"}

    def test_full_marks_only_without_a_report(self):
        self.add_route_without_report()
        self.criteria()[2]["when"] = {"has_evidence": "note"}
        self.assertEqual(self.codes(), [])

    def test_report_is_never_right_without_one(self):
        self.add_route_without_report()
        (message,) = self.unreachable()
        self.assertIn("not met together with the rest: ", message)

    def test_score_conditions_not_inside_not(self):
        for when in ({"report_correct": ["who"]},
                     {"wrong_answers_at_most": {"puzzle": "safe", "count": 0}},
                     {"all": [{"any": [{"report_correct": ["who"]}]}]}):
            with self.subTest(when=when):
                self.criteria()[0]["when"] = {"not": when}
                self.assertCode("SCHEMA")

    def test_scoring_needs_a_new_enough_engine(self):
        for low, refused in (("0.1.0", True), ("0.0.9", True), ("0.1.1", False),
                             ("0.1.10", False)):
            with self.subTest(low):
                self.case["case"]["engine"]["min"] = low
                report, _ = self.run_it(engine="0.1.10")
                self.assertEqual(["SCORE_ENGINE_MIN"] if refused else [],
                                 [f["code"] for f in report.findings])

    def test_valid_hint_cost(self):
        self.case["case"]["engine"]["min"] = "0.1.2"
        for cost in ({"points": 1, "max": 1}, {"points": 2, "max": 10},
                     {"points": 100, "max": 100}):
            with self.subTest(cost=cost):
                self.case["scoring"]["hint_cost"] = cost
                self.assertEqual(self.codes(), [])

    def test_invalid_hint_cost(self):
        self.case["case"]["engine"]["min"] = "0.1.2"
        for cost, code in (({"points": 0, "max": 10}, "SCHEMA"),
                           ({"points": 2, "max": 101}, "SCHEMA"),
                           ({"points": 2}, "SCHEMA"),
                           ({"points": 2, "max": 10, "free": 1}, "SCHEMA"),
                           ({"points": 3, "max": 2}, "HINT_COST_MAX")):
            with self.subTest(cost=cost):
                self.case["scoring"]["hint_cost"] = cost
                self.assertCode(code)

    def test_hint_cost_needs_a_new_enough_engine(self):
        self.case["scoring"]["hint_cost"] = {"points": 2, "max": 10}
        for low, refused in (("0.1.1", True), ("0.1.2", False), ("0.1.10", False)):
            with self.subTest(low):
                self.case["case"]["engine"]["min"] = low
                report, _ = self.run_it(engine="0.1.10")
                self.assertEqual(["HINT_COST_ENGINE_MIN"] if refused else [],
                                 [f["code"] for f in report.findings])


if __name__ == "__main__":
    unittest.main()
