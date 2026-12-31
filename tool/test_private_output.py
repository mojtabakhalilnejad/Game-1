import os
import pathlib
import stat
import tempfile
import types
import unittest
from unittest import mock

import private_output
from private_output import Refused

POSIX = os.name != "nt"


def modes(folder):
    return {
        str(p.relative_to(folder)): stat.S_IMODE(p.lstat().st_mode)
        for p in [folder, *folder.rglob("*")]
    }


class Folder(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = pathlib.Path(folder.name).resolve()

    def refused(self, out, why, **options):
        with self.assertRaisesRegex(Refused, why):
            private_output.check(out, **options)

    def made(self):
        """As the scripts make it, under a generous umask."""
        made = self.dir / "made"
        (made / "symbols").mkdir(parents=True)
        for name in ("a.apk", "sums.txt", "symbols/a.symbols"):
            (made / name).write_text("x", encoding="utf-8")
        for path in [made, *made.rglob("*")]:
            path.chmod(0o777 if path.is_dir() else 0o666)
        return made


@unittest.skipUnless(POSIX, "Unix permissions")
class PublishTest(Folder):
    def test_folders_0700_and_files_0600(self):
        out = self.dir / "out"
        private_output.publish(self.made(), out)
        self.assertEqual(
            modes(out),
            {".": 0o700, "symbols": 0o700, "a.apk": 0o600, "sums.txt": 0o600,
             "symbols/a.symbols": 0o600},
        )

    def test_private_before_it_has_the_name(self):
        rename = pathlib.Path.rename
        seen = []

        def watched(made, out):
            seen.append((modes(made), modes(out)))
            return rename(made, out)

        with mock.patch.object(pathlib.Path, "rename", watched):
            private_output.publish(self.made(), self.dir / "out")
        ((before, claimed),) = seen
        self.assertEqual(set(before.values()), {0o700, 0o600})
        self.assertEqual(claimed, {".": 0o700})

    def test_nothing_is_overwritten(self):
        for make in (lambda p: p.mkdir(), lambda p: p.write_text("old"),
                     lambda p: p.symlink_to(self.dir / "gone")):
            out = self.dir / "out"
            make(out)
            made = self.dir / "made"
            made.mkdir(exist_ok=True)
            (made / "a.apk").write_text("x")
            with self.assertRaisesRegex(Refused, "appeared meanwhile"):
                private_output.publish(made, out)
            self.assertTrue((made / "a.apk").is_file())
            self.refused(out, "already exists")
            out.rmdir() if out.is_dir() else out.unlink()

    def test_no_link_inside(self):
        made = self.made()
        (made / "symbols/link").symlink_to(self.dir)
        with self.assertRaisesRegex(Refused, "plain file"):
            private_output.publish(made, self.dir / "out")
        self.assertFalse((self.dir / "out").exists())

    def test_another_users_file(self):
        made = self.made()
        with mock.patch.object(os, "geteuid", return_value=os.geteuid() + 1):
            with self.assertRaisesRegex(Refused, "not owned by you"):
                private_output.seal(made)

    def test_owner_only_is_for_the_time_alone(self):
        before = os.umask(0o022)
        self.addCleanup(os.umask, before)
        with private_output.owner_only():
            (self.dir / "f").write_text("x")
        self.assertEqual(stat.S_IMODE((self.dir / "f").stat().st_mode), 0o600)
        self.assertEqual(os.umask(0o022), 0o022)


class CheckTest(Folder):
    def test_a_new_folder_passes(self):
        self.assertEqual(private_output.check(self.dir / "out"), self.dir / "out")

    def test_the_parent_exists_already(self):
        # In a sticky folder anybody could make it first.
        sticky = self.dir / "sticky"
        sticky.mkdir()
        sticky.chmod(0o1777)
        for out in ("missing/out", "missing/deep/out"):
            self.refused(sticky / out, "make it first")
        self.assertEqual(list(sticky.iterdir()), [])
        (sticky / "file").write_text("x")
        self.refused(sticky / "file/out", "make it first")
        (sticky / "mine").mkdir(mode=0o700)
        private_output.check(sticky / "mine/out")

    @unittest.skipUnless(POSIX, "symlinks")
    def test_symlinks_and_dot_dot(self):
        (self.dir / "real").mkdir()
        (self.dir / "link").symlink_to(self.dir / "real")
        self.refused(self.dir / "link/out", "symlink")
        self.refused(self.dir / "link/deeper/out", "symlink")
        self.refused(self.dir / "link", "already exists")
        self.refused(self.dir / "link/../out", "symlink")
        self.refused(self.dir / "real/..", "already exists")
        self.refused(self.dir / "new/../real", "already exists")
        self.refused(self.dir / "real/../Dropbox/out", "synced")

    def test_up_from_the_current_folder_as_in_the_docs(self):
        (self.dir / "private").mkdir()
        before = os.getcwd()
        self.addCleanup(os.chdir, before)
        os.chdir(self.dir / "private")
        self.assertEqual(private_output.check("../bazaar"), self.dir / "bazaar")
        (self.dir / ".git").mkdir()
        self.refused("../bazaar", "git folder")

    def test_a_system_link_is_the_one_in_the_root_folder(self):
        def link(path, uid):
            pure = pathlib.PurePosixPath(path)
            found = types.SimpleNamespace(
                parent=pure.parent, anchor=pure.anchor,
                lstat=lambda: types.SimpleNamespace(st_uid=uid),
            )
            return private_output.system_link(found)

        self.assertTrue(link("/tmp", 0))
        self.assertFalse(link("/tmp", 501))
        self.assertFalse(link("/home/me/tmp", 0))

    def test_git_folders(self):
        (self.dir / "a/.git").mkdir(parents=True)
        (self.dir / "b").mkdir()
        (self.dir / "b/.git").write_text("gitdir: x")
        for out in ("a/out", "a/deep/out", "b/out"):
            self.refused(self.dir / out, "git folder")

    def test_synced_and_shared_names(self):
        for part in ("Dropbox", "Dropbox (Studio)", "OneDrive - Studio",
                     "Google Drive", "GoogleDrive-a@b", "Mobile Documents",
                     "iCloud Drive", "iCloudDrive", "CloudStorage", "My Drive",
                     "Public", "Users/Shared"):
            with self.subTest(part):
                self.refused(self.dir / part / "out", "synced or shared")
                self.refused(self.dir / part, "synced or shared")
        for part in ("shared", "dropped", "publications"):
            (self.dir / part).mkdir()
            private_output.check(self.dir / part / "out")

    @unittest.skipUnless(POSIX, "Unix permissions")
    def test_a_parent_others_write_to(self):
        parent = self.dir / "open"
        parent.mkdir()
        # One's own too: writing to it is enough to rename what it holds.
        for mode in (0o777, 0o770, 0o702, 0o720):
            parent.chmod(mode)
            self.refused(parent / "out", "others can write")
            self.refused(parent / "a/out", "others can write")
        # Sticky, as /tmp; and closed.
        for mode in (0o1777, 0o755, 0o700):
            parent.chmod(mode)
            private_output.check(parent / "out")

    @unittest.skipUnless(POSIX, "Unix permissions")
    def test_a_parent_of_another_user(self):
        parent = self.dir / "other"
        parent.mkdir(mode=0o755)
        owner = parent.stat().st_uid
        private_output.check(parent / "out")
        # Sticky does not bind the owner of the folder.
        for mode in (0o755, 0o1777):
            parent.chmod(mode)
            with mock.patch.object(private_output, "ROOT_UID", -1), \
                    mock.patch.object(os, "geteuid", return_value=owner + 1):
                self.refused(parent / "out", "belongs to another user")

    def test_windows_needs_the_owners_word(self):
        with mock.patch.object(private_output, "windows", return_value=True):
            self.refused(self.dir / "out", "--private-folder-checked")
            private_output.check(self.dir / "out", checked=True)
            # The word does not open the rest.
            self.refused(self.dir / "OneDrive/out", "synced", checked=True)
            (self.dir / "made").mkdir()
            (self.dir / "taken").mkdir()
            with self.assertRaisesRegex(Refused, "appeared meanwhile"):
                private_output.publish(self.dir / "made", self.dir / "taken")
            private_output.publish(self.dir / "made", self.dir / "out")
        self.assertTrue((self.dir / "out").is_dir())


if __name__ == "__main__":
    unittest.main()
