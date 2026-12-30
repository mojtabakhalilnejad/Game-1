#!/usr/bin/env python3
"""Proves that a private checkout can add a case without changing this one.

Copies this working tree and tools/private-cases-template/ into a temporary
directory, adds an invented case made from an engine test fixture, and runs
tool/private_cases.py on it. Needs what that script needs. Options, such as
--apk, are passed to that script.

Exit codes: as tool/private_cases.py.
"""

import base64
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile

import private_cases

ROOT = pathlib.Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "tools/private-cases-template"
FIXTURE = ROOT / "packages/engine/test/fixtures/scenarios/basic.json"
# A one pixel PNG, so that bundled media is checked too.
PIXEL = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAAAAAA6fptVAAAACklEQVR4nGNgAAAAAgABSK+kcQAAAABJRU5ErkJggg=="
)

sys.path.insert(0, str(ROOT / "tools/validator"))


def copy_tree(to):
    """This working tree as one commit: tracked and new files, none ignored."""
    listed = private_cases.git(ROOT, "ls-files", "-z", "-co", "--exclude-standard")
    for name in filter(None, listed.split("\0")):
        source = ROOT / name
        if source.is_file():
            (to / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, to / name)
    for args in (["init", "-q"], ["add", "-A"],
                 ["-c", "user.name=check", "-c", "user.email=check@invalid",
                  "-c", "commit.gpgsign=false", "commit", "-qm", "copy"]):
        private_cases.git(to, *args)


def make_case(folder):
    import parity  # needs tools/validator/requirements.txt

    case = json.loads(FIXTURE.read_text(encoding="utf-8"))
    for asset in case["assets"]:
        asset["status"] = "final"
        (folder / asset["path"]).parent.mkdir(parents=True, exist_ok=True)
        (folder / asset["path"]).write_bytes(PIXEL)
    (folder / "locales").mkdir()
    (folder / "case.json").write_text(json.dumps(case), encoding="utf-8")
    (folder / "locales/fa.json").write_text(
        json.dumps(parity.texts_for(case)), encoding="utf-8"
    )


def main():
    with tempfile.TemporaryDirectory() as temporary:
        private = pathlib.Path(temporary) / "private"
        shutil.copytree(TEMPLATE, private)
        copy_tree(private / "engine")
        head = private_cases.git(private / "engine", "rev-parse", "HEAD")
        (private / "engine.sha").write_text(head, encoding="utf-8")
        make_case(private / "cases/example")
        # The invented case is locked, as a private build would do it.
        locked = private_cases.case_id(private / "cases/example")
        (private / "bundled_cases/access.json").write_text(
            json.dumps({"access_version": 1, "locked": {locked: "rewarded_ad"}}),
            encoding="utf-8",
        )
        return private_cases.main([str(private), *sys.argv[1:]])


if __name__ == "__main__":
    sys.exit(main())
