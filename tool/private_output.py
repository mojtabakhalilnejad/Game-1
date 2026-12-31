"""Where the output of a build with private cases may go: the signed or unsigned
APKs, checksums and symbols of private_cases.py --store and sign_release.py
--private.

On macOS and Linux the folder gets mode 0700 and everything in it 0700 or 0600,
whatever the umask. On Windows nothing is protected and the access list is not
read: the owner has to say that they checked it (--private-folder-checked).

Refused: an existing path; a parent that does not exist, as somebody else could
make it first in a folder like /tmp; a symlink on the way (but one of root directly in /,
as macOS has /tmp and /var); a parent that others may write to, even the user's
own, unless it is sticky like /tmp; a parent of another user but root: both could
swap the folder; a git folder; a folder named as a synced or
shared one. A folder synced under another name (iCloud's Desktop and Documents,
a renamed Dropbox) is not recognised.
"""

import contextlib
import os
import pathlib
import stat

OPTION = "--private-folder-checked"
# Lower case. A folder name that starts so (OneDrive - Company), or is this.
SYNCED_STARTS = ("dropbox", "onedrive", "google drive", "googledrive")
SYNCED_NAMES = (
    "mobile documents", "icloud drive", "iclouddrive", "cloudstorage",
    "my drive", "public",
)
ROOT_UID = 0


class Refused(Exception):
    """Names the folder, never anything of the cases."""


def windows():
    return os.name == "nt"


def system_link(path):
    """A link of the system itself, which only root could have made."""
    return str(path.parent) == path.anchor and path.lstat().st_uid == 0


def synced(path):
    """The part of [path] that marks a synced or shared folder, or None."""
    names = [part.lower() for part in path.parts]
    for before, name in zip(["", *names], names):
        if (name.startswith(SYNCED_STARTS) or name in SYNCED_NAMES
                or (before, name) == ("users", "shared")):
            return name
    return None


def real_path(given):
    """[given], absolute, one part at a time: no link on the way to its last
    part but the system's, so that a later '..' means what it looks like."""
    path = pathlib.Path(given.anchor)
    for part in given.parts[1:-1]:
        path = path / part
        if path.is_symlink():
            if not system_link(path):
                raise Refused(f"--out goes through a symlink ({path}): name the "
                              "real folder")
            path = path.resolve()
    return (path / given.name).resolve()


def check(out, checked=False):
    """The resolved [out], or Refused; also to be asked again right before
    anything is made in its parent. [checked] is the owner's word on who can
    read it, which only Windows needs."""
    if windows() and not checked:
        raise Refused(
            "on Windows this script cannot make a folder private, or check who "
            "can read it. See that only your account can read the folder that "
            "--out goes into (icacls; docs/private-cases.md, \"Who can read the "
            f"output\"), then add {OPTION}"
        )
    given = pathlib.Path.cwd() / out
    exists = "already exists: nothing is overwritten, name a new one"
    if os.path.lexists(given):
        raise Refused(f"{given} {exists}")
    resolved = real_path(given)
    if os.path.lexists(resolved):
        raise Refused(f"{resolved} {exists}")
    for folder in resolved.parents:
        if os.path.lexists(folder / ".git"):
            raise Refused(f"--out may not be in a git folder ({folder})")
    if name := synced(given) or synced(resolved):
        raise Refused(f"--out may not be in a synced or shared folder ('{name}')")
    if not windows():
        for folder in resolved.parents:
            if not folder.exists():
                continue
            found = folder.stat()
            if found.st_uid not in (ROOT_UID, os.geteuid()):
                raise Refused(f"{folder} belongs to another user, who could "
                              "replace what is in it: name a folder of your own")
            # Sticky: nobody can rename or remove what is another's in it.
            if found.st_mode & 0o022 and not found.st_mode & stat.S_ISVTX:
                raise Refused(f"others can write to {folder} and replace what is "
                              f"in it: chmod go-w {folder}, or name another folder")
    # Last, so that a parent that would be refused anyway is not made for this.
    if not resolved.parent.is_dir():
        raise Refused(f"{resolved.parent} is not a folder: make it first, for you "
                      "alone (mkdir -p -m 700)")
    return resolved


@contextlib.contextmanager
def owner_only():
    """Whatever is made meanwhile, also by a child process, is the owner's."""
    before = os.umask(0o077)
    try:
        yield
    finally:
        os.umask(before)


def seal(folder):
    """Sets 0700 on [folder] and its folders and 0600 on its files. Refuses a
    link, anything but a file or folder, and another user's."""
    for path in [folder, *sorted(folder.rglob("*"))]:
        found = path.lstat()
        is_folder = stat.S_ISDIR(found.st_mode)
        if not is_folder and not stat.S_ISREG(found.st_mode):
            raise Refused(f"not a plain file or folder in the output: {path.name}")
        if windows():
            continue
        if found.st_uid != os.geteuid():
            raise Refused(f"not owned by you in the output: {path.name}")
        mode = 0o700 if is_folder else 0o600
        path.chmod(mode)
        if stat.S_IMODE(path.lstat().st_mode) != mode:
            raise Refused(f"its mode cannot be set on this disk: {path.name}")


def publish(made, out):
    """Seals [made], which is on the same disk, and renames it to [out], which
    is never overwritten."""
    seal(made)
    taken = Refused(f"{out} appeared meanwhile: nothing is overwritten")
    if windows():
        if os.path.lexists(out):
            raise taken
        made.rename(out)
        return
    try:
        # Claims the name at once; the rename replaces only this empty folder.
        out.mkdir(mode=0o700)
    except FileExistsError:
        raise taken from None
    try:
        made.rename(out)
    except OSError:
        out.rmdir()
        raise
