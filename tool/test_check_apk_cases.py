import contextlib
import io
import json
import pathlib
import tempfile
import unittest
import zipfile

import check_apk_cases

PACKAGES = check_apk_cases.PACKAGES


class CaseAssetsTest(unittest.TestCase):
    """Fake APKs of two invented cases."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = pathlib.Path(temporary.name)
        self.entries, self.cases = {}, []
        for name in ("case_one", "case_two"):
            folder = self.root / name
            case = {"case": {"locales": ["fa"]}, "assets": [
                {"path": "assets/a b.png", "status": "final"},
                {"path": "assets/later.png", "status": "planned"}]}
            for file, data in (("pubspec.yaml", f"# x\nname: {name}\n"),
                               ("case.json", json.dumps(case)),
                               ("locales/fa.json", "{}"),
                               ("assets/a b.png", name)):
                (folder / file).parent.mkdir(parents=True, exist_ok=True)
                (folder / file).write_text(data, encoding="utf-8")
                if file != "pubspec.yaml":
                    entry = f"{PACKAGES}{name}/{file}".replace(" ", "%20")
                    self.entries[entry] = data
            self.cases += ["--case", str(folder)]

    def run_check(self, entries):
        apk = self.root / "app.apk"
        with zipfile.ZipFile(apk, "w") as archive:
            for name, data in entries.items():
                archive.writestr(name, data)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = check_apk_cases.main([*self.cases, str(apk)])
        return code, out.getvalue()

    def test_exactly_the_named_files_pass(self):
        # The assets of the app and of its libraries are not judged.
        own = {"assets/flutter_assets/assets/fonts/x.ttf": "x", "classes.dex": "x",
               PACKAGES + "material_ui/shaders/ink_sparkle.frag": "x"}
        code, output = self.run_check({**self.entries, **own})
        self.assertEqual(code, 0, output)

    def test_the_access_file_of_the_build(self):
        access = self.root / "access.json"
        access.write_text("{}", encoding="utf-8")
        self.cases += ["--access", str(access)]
        name = PACKAGES + "bundled_cases/access.json"
        code, output = self.run_check({**self.entries, name: "{}"})
        self.assertEqual(code, 0, output)
        for entries, why in ((self.entries, "missing"),
                             ({**self.entries, name: "x"}, "differs")):
            code, output = self.run_check(entries)
            self.assertEqual(code, 1, output)
            self.assertIn(why, output)

    def test_an_extra_entry_is_refused(self):
        for name in ("case_two/assets/extra.png", "case_two/assets/notes.txt",
                     "case_two/assets/2x/a%20b.png", "case_two/assets/.hidden",
                     "case_two/assets/A%20B.png", "case_two/assets/later.png",
                     "case_two/pubspec.yaml", "case_three/case.json",
                     "bundled_cases/a.png", "other/case.json"):
            with self.subTest(name):
                code, output = self.run_check({**self.entries, PACKAGES + name: "x"})
                self.assertEqual(code, 1, output)
                self.assertIn("not named by a case", output)

    def test_a_missing_or_changed_file_is_refused(self):
        for entry in self.entries:
            with self.subTest(entry):
                rest = {k: v for k, v in self.entries.items() if k != entry}
                code, output = self.run_check(rest)
                self.assertEqual(code, 1, output)
                self.assertIn("missing", output)
                code, output = self.run_check({**self.entries, entry: "changed"})
                self.assertEqual(code, 1, output)
                self.assertIn("differs", output)

    def test_an_unreadable_apk(self):
        (self.root / "bad.apk").write_bytes(b"not a zip")
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            code = check_apk_cases.main([*self.cases, str(self.root / "bad.apk")])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
