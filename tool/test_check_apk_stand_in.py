import contextlib
import io
import pathlib
import tempfile
import unittest
import zipfile

import check_apk_stand_in

TEXTS = {"standInAd": "تبلیغ ساختگی", "standInAdClose": "بستن آن"}


class StandInTest(unittest.TestCase):
    """Fake APKs and an invented screen and strings file."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = pathlib.Path(temporary.name)
        self.write(check_apk_stand_in.SCREEN,
                   "Text(Strings.standInAd); Text(Strings.standInAdClose)")
        self.write(check_apk_stand_in.STRINGS,
                   "  static const standInAd = 'تبلیغ ساختگی';\n"
                   "  static const standInAdClose =\n      'بستن '\n      'آن';\n")

    def write(self, name, text):
        (self.root / name).parent.mkdir(parents=True, exist_ok=True)
        (self.root / name).write_text(text, encoding="utf-8")

    def library(self, encoding="utf-16-le", names=tuple(TEXTS)):
        return b"\x00".join([b"x", *(TEXTS[n].encode(encoding) for n in names)])

    def run_check(self, flavor, entries):
        apk = self.root / "app.apk"
        with zipfile.ZipFile(apk, "w") as archive:
            for name, data in entries.items():
                archive.writestr(name, data)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = check_apk_stand_in.main(
                [flavor, str(apk), "--root", str(self.root)])
        return code, out.getvalue()

    def apk(self, *libraries):
        return {f"lib/abi{i}/libapp.so": data for i, data in enumerate(libraries)}

    def test_mock_holds_all_markers_in_either_encoding(self):
        for encoding in check_apk_stand_in.ENCODINGS:
            code, output = self.run_check("mock", self.apk(self.library(encoding)))
            self.assertEqual(code, 0, output)

    def test_store_without_markers_passes(self):
        for flavor in ("bazaar", "myket"):
            code, output = self.run_check(flavor, self.apk(b"x", b"y"))
            self.assertEqual(code, 0, output)

    def test_store_with_any_marker_in_any_abi_fails(self):
        for encoding in check_apk_stand_in.ENCODINGS:
            for name in TEXTS:
                code, output = self.run_check("bazaar", self.apk(
                    b"x", self.library(encoding, [name])))
                self.assertEqual(code, 1, output)
                self.assertIn(f"lib/abi1/libapp.so: holds the stand-in's {name}",
                              output)

    def test_positive_control_needs_every_marker_in_every_abi(self):
        for second in (b"x", self.library(names=["standInAd"]),
                       self.library("utf-16-be")):
            code, output = self.run_check("mock", self.apk(self.library(), second))
            self.assertEqual(code, 1, output)
            self.assertIn("positive control", output)

    def test_missing_libapp_or_abi_fails(self):
        for flavor in check_apk_stand_in.FLAVORS:
            for entries, message in (
                    ({"classes.dex": b"x"}, "no ABI"),
                    ({**self.apk(self.library()), "lib/other/libflutter.so": b"x"},
                     "missing: lib/other/libapp.so")):
                code, output = self.run_check(flavor, entries)
                self.assertEqual(code, 1, output)
                self.assertIn(message, output)

    def test_unreadable_markers_fail(self):
        for strings in ("", "static const standInAd = 'a';",
                        "static const standInAd = 'a';\n"
                        "static const standInAdClose = '$a';"):
            self.write(check_apk_stand_in.STRINGS, strings)
            code, output = self.run_check("bazaar", self.apk(b"x"))
            self.assertEqual(code, 2, output)
        self.write(check_apk_stand_in.SCREEN, "")
        code, output = self.run_check("bazaar", self.apk(b"x"))
        self.assertEqual(code, 2, output)

    def test_the_repository_has_markers(self):
        self.assertTrue(check_apk_stand_in.markers(check_apk_stand_in.ROOT))


if __name__ == "__main__":
    unittest.main()
