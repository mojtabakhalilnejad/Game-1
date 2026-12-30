import pathlib
import re
import unittest
from unittest import mock

import check_apk_launcher as launcher

SRC = pathlib.Path(__file__).parent.parent / "app/android/app/src"
ADAPTIVE = """\
  E: adaptive-icon (line=2)
      E: background (line=3)
      E: foreground (line=4)
      E: monochrome (line=5)
"""
ROUND = "A: http://schemas.android.com/apk/res/android:roundIcon(0x0101052c)=@0x7f0a0001"


def badging(label="آخرین بازدید", icon="res/BW.xml"):
    return f"application-label:'{label}'\napplication-icon-65534:'{icon}'\n"


class CheckTest(unittest.TestCase):
    def problems(self, badge, tree=ADAPTIVE, manifest=ROUND, flavor="bazaar"):
        def fake(kind, *args):
            if kind == "badging":
                return badge
            return manifest if "AndroidManifest.xml" in args else tree

        with mock.patch.object(launcher, "aapt2", fake):
            return launcher.check(flavor, "x.apk")

    def test_correct(self):
        self.assertEqual(self.problems(badging()), [])

    def test_wrong(self):
        for badge, tree, manifest in (
            (badging(label="Game One"), ADAPTIVE, ROUND),
            (badging() + "application-label-de:'Game One'\n", ADAPTIVE, ROUND),
            (badging(icon="res/a.png"), ADAPTIVE, ROUND),
            (badging(), "  E: vector (line=2)\n", ROUND),
            (badging(), ADAPTIVE.replace("monochrome", "other"), ROUND),
            (badging(), ADAPTIVE, ""),
        ):
            with self.subTest(badge=badge, tree=tree, manifest=manifest):
                self.assertTrue(self.problems(badge, tree, manifest))

    def test_the_test_app_is_told_apart(self):
        self.assertTrue(self.problems(badging(), flavor="mock"))

    def test_labels_are_those_of_the_resources(self):
        for flavor, label in launcher.LABELS.items():
            path = SRC / flavor / "res/values/strings.xml"
            if not path.exists():
                path = SRC / "main/res/values/strings.xml"
            found = re.search(r'name="app_name">(.*)<', path.read_text("utf-8"))
            self.assertEqual(found[1], label)


if __name__ == "__main__":
    unittest.main()
