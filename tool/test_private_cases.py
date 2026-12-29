import pathlib
import subprocess
import tempfile
import unittest

import private_cases

ROOT = pathlib.Path(__file__).resolve().parent.parent


def lock(packages, sdk="3.14.4"):
    text = "# Generated\npackages:\n"
    for name, (source, path) in packages.items():
        text += f'  {name}:\n    dependency: transitive\n    description:\n      path: "{path}"\n'
        text += f"    source: {source}\n"
    return text + f'sdks:\n  dart: "{sdk}"\n'


BASE = {
    "bundled_cases": ("path", "../packages/bundled_cases"),
    "detective_engine": ("path", "../packages/engine"),
    "other": ("hosted", "other"),
}


class LockTest(unittest.TestCase):
    def problems(self, **changes):
        new = {k: v for k, v in {**BASE, **changes}.items() if v is not None}
        return private_cases.lock_problems(lock(BASE), lock(new))

    def test_path_packages_of_cases_may_change(self):
        self.assertEqual(
            self.problems(
                bundled_cases=("path", "../../bundled_cases"),
                case_x=("path", "../../cases/x"),
            ),
            [],
        )

    def test_anything_else_is_refused(self):
        for changes in (
            {"added": ("hosted", "added")},
            {"other": ("path", "../../other")},
            {"other": None},
            {"detective_engine": ("path", "../../engine_copy")},
        ):
            self.assertEqual(len(self.problems(**changes)), 1, changes)
        self.assertTrue(
            private_cases.lock_problems(lock(BASE), lock(BASE, sdk="9.0.0"))
        )


class TreeTest(unittest.TestCase):
    def test_only_allowed_files_may_change(self):
        with tempfile.TemporaryDirectory() as temporary:
            tree = pathlib.Path(temporary)
            subprocess.run(["git", "init", "-q", str(tree)], check=True)
            private_cases.check_tree(tree)
            (tree / "allowed").write_text("x")
            private_cases.check_tree(tree, ("allowed",))
            (tree / "new").write_text("x")
            with self.assertRaises(private_cases.Failed):
                private_cases.check_tree(tree, ("allowed",))


class PublicTreeTest(unittest.TestCase):
    """A lock file from a private build names private cases."""

    def test_the_committed_lock_names_no_other_case(self):
        packages, _ = private_cases.lock_parts(
            (ROOT / private_cases.LOCK).read_text(encoding="utf-8")
        )
        local = {name for name, lines in packages.items() if "source: path" in lines}
        # Add a new package of this repository here.
        self.assertLessEqual(
            local, {"bundled_cases", "case_nilan_folio", "detective_engine"}
        )


if __name__ == "__main__":
    unittest.main()
