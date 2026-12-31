#!/usr/bin/env python3
"""Keeps published case versions unchanged.

Usage: published.py check [--base REV] [--saves DIR] [SCENARIOS_DIR]
       published.py record [--saves DIR] CASE_DIR

CASE_DIR/published.json is the register of published versions. A record holds
the SHA-256 of the bytes of every content file, one fingerprint over that list,
and every id a save, a history or a result can refer to. Content is case.json
and everything under locales/ and assets/.

A record also holds the SHA-256 of the version's save set, the file
SAVES_DIR/<case folder>/<version>.saves.gz that packages/engine/bin/save_set.dart
writes and the upgrade check restores. SAVES_DIR is by default `saves` beside
the scenarios folder.

check fails if the save set of a record is missing, changed or not one of that
case and version, or if SAVES_DIR holds a file that is neither the set of a
record nor of a current version. It fails if the current version is the last
record and its content differs from that record, if it is neither the last
record nor higher than it (going back to an earlier record is not allowed), or
if an id of any registered version is gone or has another kind. With --base it
also fails if a record of that git revision is not kept as it was, at the same
place, or if a case has more than one new record, a new record for another
version than the current one, or a new record whose files or save set are not
those that revision holds: content and save set are merged first and recorded
in a later change.

record appends the current, committed version and its committed save set. It
writes only the register.

Exit codes: 0 passed, 1 failed, 2 usage or IO problem.
"""
import argparse
import gzip
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import validate  # noqa: E402

REGISTER = "published.json"
FORMAT = 1
CONTENT_FILE = "case.json"
CONTENT_FOLDERS = ("locales", "assets")
SCENARIOS = Path(__file__).resolve().parents[2] / "scenarios"
SAVE_SUFFIX = ".saves.gz"
# The kinds of a record's ids. A kind with a type in it makes a change of type
# a change of kind. Text keys are kept per locale, as 'text:<locale>'.
KINDS = re.compile(
    r"case|product|character|evidence|timeline|chapter|thread|ending|"
    r"score_section|score_criterion|flag_(bool|int)|asset_(image|audio|video)|"
    r"node_(message|call|choice|puzzle|branch|ending)|option|once_option|"
    r"puzzle_(code|image_compare|order|contradiction|accusation)|"
    r"region|order_item|field|field_option|text:[A-Za-z0-9_-]+")
HASH = re.compile(r"[0-9a-f]{64}")


class Refused(Exception):
    """The content or a register breaks a rule."""


# ---------------------------------------------------------------- content

def sha256(data):
    return hashlib.sha256(data).hexdigest()


def valid_path(path):
    """Whether [path] is a content file, written in the one accepted way."""
    parts = path.split("/")
    return ((path == CONTENT_FILE or len(parts) > 1 and parts[0] in CONTENT_FOLDERS)
            and not any(part in ("", ".", "..") for part in parts)
            and not re.search(r"[\x00-\x1f\x7f\\\ud800-\udfff]", path))


def fingerprint(files):
    """One SHA-256 over every path and the SHA-256 of its bytes, in path order."""
    lines = "".join(f"{path}\0{files[path]}\n" for path in sorted(files))
    return sha256(lines.encode("utf-8"))


def read_content(folder):
    """path -> bytes of every content file of the case in [folder]."""
    found = {}

    def visit(path, name):
        mode = os.lstat(path).st_mode
        if stat.S_ISLNK(mode):
            raise Refused(f"'{name}' is a symlink")
        if stat.S_ISDIR(mode) and name != CONTENT_FILE:
            for child in sorted(os.listdir(path)):
                visit(path / child, f"{name}/{child}")
        elif not stat.S_ISREG(mode):
            raise Refused(f"'{name}' is not a regular file")
        elif name in CONTENT_FOLDERS:
            raise Refused(f"'{name}' is not a folder")
        elif not valid_path(name):
            raise Refused(f"{name!a} is not a usable file name")
        else:
            found[name] = path.read_bytes()

    for name in (CONTENT_FILE, *CONTENT_FOLDERS):
        if os.path.lexists(folder / name):
            visit(folder / name, name)
    if CONTENT_FILE not in found:
        raise Refused(f"no {CONTENT_FILE}")
    return found


def parse_json(data, name):
    """Strict JSON: UTF-8, no repeated key, only the numbers a package may hold."""
    report = validate.Report()
    try:
        value = validate.parse_strict(data.decode("utf-8"), name, report)
    except (ValueError, RecursionError) as exc:
        raise Refused(f"{name} is not readable JSON: {exc}") from None
    if report.findings:
        found = report.findings[0]
        raise Refused(f"{found['location']}: {found['message']}")
    return value


def version_of(text):
    try:
        return validate.parse_version(text)
    except (validate.IOProblem, TypeError):
        raise Refused(f"invalid version {text!a}") from None


def read_case(content):
    """(version, kind -> sorted ids) of the case in [content]."""
    case = parse_json(content[CONTENT_FILE], CONTENT_FILE)
    locales = {path[len("locales/"):-len(".json")]: parse_json(data, path)
               for path, data in content.items()
               if re.fullmatch(r"locales/[A-Za-z0-9_-]+\.json", path)}
    ids = {}

    def add(kind, ident):
        if not isinstance(ident, str) or not ident or not KINDS.fullmatch(kind):
            raise TypeError(f"unexpected {kind} {ident!a}")
        ids.setdefault(kind, set()).add(ident)

    try:
        info = case["case"]
        version = info["version"]
        add("case", info["id"])
        if "product_id" in info["access"]:
            add("product", info["access"]["product_id"])
        for kind, name in (("character", "characters"), ("evidence", "evidence"),
                           ("timeline", "timeline"), ("chapter", "chapters"),
                           ("thread", "threads"), ("ending", "endings")):
            for item in case[name]:
                add(kind, item["id"])
        for flag in case["flags"]:
            add("flag_bool" if isinstance(flag["initial"], bool) else "flag_int", flag["id"])
        for asset in case["assets"]:
            add(f"asset_{asset['kind']}", asset["id"])
            # A file outside the content folders would not be fingerprinted.
            if not valid_path(asset["path"]) or not asset["path"].startswith("assets/"):
                raise Refused(f"asset '{asset['id']}' is not under assets/")
        for node in case["nodes"]:
            add(f"node_{node['type']}", node["id"])
            for option in node.get("options", []):
                ident = f"{node['id']}/{option['id']}"
                add("option", ident)
                # A save lists used 'once' options and is refused without 'once'.
                if option.get("once"):
                    add("once_option", ident)
        for puzzle in case["puzzles"]:
            add(f"puzzle_{puzzle['type']}", puzzle["id"])
            for kind, name in (("region", "regions"), ("order_item", "items"),
                               ("field", "fields")):
                for item in puzzle.get(name, []):
                    add(kind, f"{puzzle['id']}/{item['id']}")
            for field in puzzle.get("fields", []):
                for option in field["options"]:
                    add("field_option", f"{puzzle['id']}/{field['id']}/{option['id']}")
        for section in case.get("scoring", {}).get("sections", []):
            add("score_section", section["id"])
            for criterion in section["criteria"]:
                add("score_criterion", criterion["id"])
        for locale, table in locales.items():
            for key in table.keys():
                add(f"text:{locale}", key)
    except (KeyError, TypeError, AttributeError) as exc:
        raise Refused(f"cannot read the ids of the case ({type(exc).__name__}: {exc}); "
                      "run validate.py") from None
    version_of(version)
    return version, {kind: sorted(names) for kind, names in sorted(ids.items())}


# ---------------------------------------------------------------- register

def parse_register(data, name):
    """The records of the register in [data], or Refused."""
    def require(ok, why):
        if not ok:
            raise Refused(f"{name}: {why}")

    register = parse_json(data, name)
    require(isinstance(register, dict) and register.keys() == {"format", "versions"},
            "must hold exactly 'format' and 'versions'")
    require(type(register["format"]) is int and register["format"] == FORMAT,
            f"'format' must be {FORMAT}")
    require(isinstance(register["versions"], list), "'versions' must be a list")
    last, seen = None, set()
    for i, record in enumerate(register["versions"]):
        where = f"record {i + 1}"
        require(isinstance(record, dict)
                and record.keys() == {"version", "fingerprint", "files", "ids", "saves"},
                f"{where} must hold exactly version, fingerprint, files, ids and saves")
        number = version_of(record["version"])
        where = f"version {record['version']}"
        require(number not in seen, f"{where} is recorded twice")
        require(last is None or number > last, f"{where} is not higher than the one before")
        last = number
        seen.add(number)
        files = record["files"]
        require(isinstance(files, dict) and CONTENT_FILE in files,
                f"{where}: 'files' must map paths to hashes, with {CONTENT_FILE}")
        for path, digest in files.items():
            require(valid_path(path), f"{where}: {path!a} is not a content path")
            require(isinstance(digest, str) and HASH.fullmatch(digest),
                    f"{where}: the hash of '{path}' is not a SHA-256")
        require(record["fingerprint"] == fingerprint(files),
                f"{where}: the fingerprint does not match its file list")
        require(isinstance(record["saves"], str) and HASH.fullmatch(record["saves"]),
                f"{where}: the hash of the save set is not a SHA-256")
        ids = record["ids"]
        require(isinstance(ids, dict), f"{where}: 'ids' must be an object")
        for kind, names in ids.items():
            require(KINDS.fullmatch(kind), f"{where}: unknown kind {kind!a}")
            require(isinstance(names, list) and names
                    and all(isinstance(n, str) and n for n in names)
                    and names == sorted(set(names)),
                    f"{where}: ids of '{kind}' must be a sorted list without repeats")
    return register["versions"]


def read_register(folder):
    """The records of [folder]; none if it has no register."""
    path = folder / REGISTER
    if not os.path.lexists(path):
        return []
    if not stat.S_ISREG(os.lstat(path).st_mode):
        raise Refused(f"{REGISTER} is not a regular file")
    return parse_register(path.read_bytes(), REGISTER)


# ---------------------------------------------------------------- save sets

def set_path(saves, name, version):
    return saves / name / f"{version}{SAVE_SUFFIX}"


def read_set(path, case, version, nodes):
    """The SHA-256 of the save set at [path], which must hold saves of version
    [version] of [case] that together pass every node of [nodes]. Whether they
    restore is for the upgrade check."""
    what = f"the save set {path.parent.name}/{path.name}"

    def require(ok, why):
        if not ok:
            raise Refused(f"{what} {why}")

    require(os.path.lexists(path), "is missing")
    require(not path.parent.is_symlink() and stat.S_ISREG(os.lstat(path).st_mode),
            "is not a regular file")
    data = path.read_bytes()
    try:
        lines = gzip.decompress(data).split(b"\n")
    except (OSError, EOFError, zlib.error):
        raise Refused(f"{what} is not a gzip file") from None
    require(len(lines) > 1 and lines.pop() == b"", "holds no whole lines of saves")
    passed = set()
    for number, line in enumerate(lines, 1):
        _, _, save = line.partition(b"\t")
        # The checksum is the last field, over the object without it.
        body, mark, checksum = save.rpartition(b',"crc32":"')
        require(mark and checksum == b'%08x"}' % zlib.crc32(body + b"}"),
                f"has no whole save on line {number}")
        try:
            envelope = json.loads(save)
            found = (envelope["case_id"], envelope["case_version"],
                     envelope["state"]["case_version"])
            passed.update(envelope["state"]["visited"])
        except (ValueError, KeyError, TypeError, RecursionError):
            raise Refused(f"{what} has no save on line {number}") from None
        require(found == (case, version, version),
                f"has a save of another case or version on line {number}")
    if missed := sorted(set(nodes) - passed):
        raise Refused(f"{what} has no save that passes node '{missed[0]}'")
    return sha256(data)


def check_record_set(saves, name, record):
    """A list of problems of the save set of [record] of case folder [name]."""
    version, ids = record["version"], record["ids"]
    path = set_path(saves, name, version)
    nodes = [n for kind, names in ids.items() if kind.startswith("node_") for n in names]
    try:
        if os.path.lexists(path) and not path.is_symlink() and path.is_file() \
                and sha256(path.read_bytes()) != record["saves"]:
            return [f"the save set of published version {version} was changed; "
                    "a published set is never written again"]
        read_set(path, ids.get("case", [None])[0], version, nodes)
    except Refused as error:
        return [f"published version {version}: {error}"]
    return []


def check_strays(saves, folder, records):
    """A list of the files of SAVES_DIR/<case> that no version needs."""
    kept = saves / folder.name
    if not os.path.lexists(kept):
        return []
    if kept.is_symlink() or not kept.is_dir():
        return [f"saves: '{folder.name}' is not a folder"]
    names = {f"{record['version']}{SAVE_SUFFIX}" for record in records}
    try:
        names.add(f"{read_case(read_content(folder))[0]}{SAVE_SUFFIX}")
    except Refused as error:
        return [str(error)]
    return [f"saves: '{f.name}' is the set of no published and not of the current version; "
            "delete it" for f in sorted(kept.iterdir()) if f.name not in names]


# ---------------------------------------------------------------- checks

def check_case(folder, saves):
    """A list of problems of the case in [folder] against its own register."""
    try:
        records = read_register(folder)
        content = read_content(folder)
        problems = check_strays(saves, folder, records)
        if not records:
            return problems
        version, ids = read_case(content)
    except Refused as error:
        return [str(error)]
    for record in records:
        problems += check_record_set(saves, folder.name, record)
    last = records[-1]
    if version == last["version"]:
        before = last["files"]
        now = {path: sha256(data) for path, data in content.items()}
        for path in sorted(before.keys() | now.keys()):
            if before.get(path) != now.get(path):
                what = ("added" if path not in before else
                        "removed" if path not in now else "changed")
                problems.append(f"version {version} is published, but '{path}' was {what}; "
                                "raise case.version")
        if not any("is published, but" in p for p in problems) and last["ids"] != ids:
            problems.append(f"version {version}: the recorded ids are not those of its content")
    elif any(r["version"] == version for r in records):
        problems.append(f"version {version} was published before {last['version']}; "
                        "the version may not go back")
    elif version_of(version) <= version_of(last["version"]):
        problems.append(f"version {version} is not published and not higher than "
                        f"the published {last['version']}")

    reported = set()
    for record in records:
        for kind, names in record["ids"].items():
            for name in sorted(set(names) - set(ids.get(kind, []))):
                if (kind, name) in reported:
                    continue
                reported.add((kind, name))
                others = sorted(k for k, v in ids.items() if name in v and k != kind)
                now = f"; the case now has it as {', '.join(others)}" if others else ""
                problems.append(f"{kind} '{name}' of published version "
                                f"{record['version']} is missing{now}")
    return problems


def git(where, *args):
    """The output of a git command in [where], or Refused with git's own words."""
    command = ["git", "--no-replace-objects", "--literal-pathspecs", "-C", str(where), *args]
    try:
        result = subprocess.run(command, capture_output=True)
    except OSError as exc:
        raise OSError(f"cannot run git: {exc}") from None
    if result.returncode != 0:
        error = result.stderr.decode("utf-8", "replace").strip()
        raise Refused(f"git {args[0]} failed: {error}")
    return result.stdout


def tree(where, revision):
    """path below [where] -> (mode, object id) of the files of [revision] there."""
    found = {}
    for entry in git(where, "ls-tree", "-r", "-z", revision).split(b"\0"):
        if entry:
            meta, path = entry.split(b"\t", 1)
            mode, _, ident = meta.decode("ascii").split(" ")
            found[os.fsdecode(path)] = (mode, ident)
    return found


def read_base(scenarios, base):
    """(case folder name -> records, files) of revision [base].

    The files are those below [scenarios], as tree() lists them. Anything that
    cannot be read raises, so an unreadable base never counts as an empty one.
    """
    try:
        if not base or re.fullmatch(r"0+", base):
            raise Refused("no base commit (empty or all zeros)")
        commit = git(scenarios, "rev-parse", "--verify", "--end-of-options",
                     f"{base}^{{commit}}").decode("ascii").strip()
        # Also proves that the tree of the base is there.
        git(scenarios, "ls-tree", "-r", "--full-tree", "--name-only", commit)
        # Run in [scenarios], ls-tree lists only what is below it, by relative path.
        files = tree(scenarios, commit)
        registers = {}
        for path, (mode, ident) in files.items():
            parts = path.split("/")
            if len(parts) != 2 or parts[1] != REGISTER:
                continue
            if mode not in ("100644", "100755"):
                raise Refused(f"{path} is not a regular file")
            registers[parts[0]] = parse_register(git(scenarios, "cat-file", "blob", ident),
                                                 path)
        return registers, files, commit
    except Refused as error:
        raise Refused(f"cannot read the base '{base}': {error}") from None


def base_hashes(scenarios, name, files):
    """path -> SHA-256 of every content file of case [name] among the base [files]."""
    found = {}
    for path, (mode, ident) in files.items():
        folder, _, inside = path.partition("/")
        if folder != name or inside.split("/")[0] not in (CONTENT_FILE, *CONTENT_FOLDERS):
            continue
        if mode not in ("100644", "100755"):
            raise Refused(f"{path!a} is not a regular file")
        found[inside] = sha256(git(scenarios, "cat-file", "blob", ident))
    return found


def check_added(scenarios, saves, name, added, files, commit):
    """A list of problems of the records [added] to case [name] since the base."""
    if len(added) > 1:
        return [f"{len(added)} records were added; a change may add only one"]
    try:
        version = read_case(read_content(scenarios / name))[0]
    except Refused:
        return []  # check_case reports it
    recorded = added[0]["version"]
    # check_case compares the current content with a last record of this version.
    if recorded != version:
        return [f"a record of version {recorded} was added, but the case is at {version}; "
                "only the current version can be recorded"]
    try:
        before = base_hashes(scenarios, name, files)
    except Refused as error:
        return [f"cannot use the content of the base: {error}"]
    if before != added[0]["files"]:
        return [f"the record of version {version} does not match the content of the base; "
                "merge the content first and record it in a later change"]
    path = set_path(saves, name, version)
    try:
        below = os.path.relpath(path, scenarios)
        kept = sha256(git(scenarios, "cat-file", "blob", f"{commit}:./{below}"))
    except Refused:
        kept = None
    if kept != added[0]["saves"]:
        return [f"the record of version {version} does not name the save set of the base; "
                "merge the set with the content and record it in a later change"]
    return []


def check_history(scenarios, saves, base):
    """A list of problems: records of [base] not kept, or wrongly added since."""
    registers, files, commit = read_base(scenarios, base)
    present = {f.name for f in scenarios.iterdir() if f.is_dir() and not f.is_symlink()}
    problems = []
    for name in sorted(present | {n for n, old in registers.items() if old}):
        old = registers.get(name, [])
        folder = scenarios / name
        if name not in present:
            problems.append(f"{name}: a published case folder was deleted or renamed")
        elif old and not os.path.lexists(folder / REGISTER):
            problems.append(f"{name}: {REGISTER} was deleted")
        else:
            try:
                new = read_register(folder)
            except Refused:
                continue  # check_case reports it
            for i, record in enumerate(old):
                if i >= len(new) or new[i] != record:
                    problems.append(f"{name}: the record of version {record['version']} was "
                                    "removed, moved or rewritten; records are only appended")
                    break
            else:
                if new[len(old):]:
                    problems += [f"{name}: {p}" for p in
                                 check_added(scenarios, saves, name, new[len(old):],
                                             files, commit)]
    return problems


def saves_of(scenarios, saves):
    return scenarios.parent / "saves" if saves is None else Path(os.path.abspath(saves))


def check(scenarios, base=None, saves=None):
    """A list of problems of every case in [scenarios]."""
    scenarios = Path(os.path.abspath(scenarios))
    saves = saves_of(scenarios, saves)
    if scenarios.is_symlink() or not scenarios.is_dir():
        raise OSError(f"{scenarios} is not a folder")
    problems = []
    for folder in sorted(scenarios.iterdir()):
        if folder.is_symlink():
            problems.append(f"{folder.name}: is a symlink")
        elif folder.is_dir():
            problems += [f"{folder.name}: {p}" for p in check_case(folder, saves)]
    if os.path.lexists(saves):
        if saves.is_symlink() or not saves.is_dir():
            problems.append(f"{saves.name}: is not a folder")
        else:
            problems += [f"saves: '{kept.name}' is not the folder of a case"
                         for kept in sorted(saves.iterdir())
                         if not (scenarios / kept.name).is_dir()]
    if base is not None:
        try:
            problems += check_history(scenarios, saves, base)
        except Refused as error:
            problems.append(str(error))
    return problems


# ---------------------------------------------------------------- record

def require_committed(folder, content):
    """Refused unless [folder] is exactly what HEAD holds."""
    status = git(folder, "status", "--porcelain", "--untracked-files=all", "--ignored", "--", ".")
    if status:
        raise Refused("the case folder has uncommitted, untracked or ignored files:\n"
                      + status.decode("utf-8", "replace").rstrip())
    committed = {path: ident for path, (_, ident) in tree(folder, "HEAD").items()
                 if path.split("/")[0] in (CONTENT_FILE, *CONTENT_FOLDERS)}
    # Also catches what status hides, such as line end conversion.
    if committed.keys() != content.keys() or any(
            git(folder, "cat-file", "blob", ident) != content[path]
            for path, ident in committed.items()):
        raise Refused("the files of the case are not the committed bytes")


def record(folder, saves=None):
    """Appends the current version of [folder] to its register; returns it."""
    folder = Path(os.path.abspath(folder))
    saves = saves_of(folder.parent, saves)
    if folder.is_symlink() or not folder.is_dir():
        raise OSError(f"{folder} is not a folder")
    records = read_register(folder)
    content = read_content(folder)
    version, ids = read_case(content)
    if any(r["version"] == version for r in records):
        raise Refused(f"version {version} is already recorded")
    if problems := check_case(folder, saves):
        raise Refused("\n".join(problems))
    require_committed(folder, content)
    path = set_path(saves, folder.name, version)
    nodes = [n for kind, names in ids.items() if kind.startswith("node_") for n in names]
    digest = read_set(path, ids["case"][0], version, nodes)
    try:
        committed = git(folder, "cat-file", "blob", f"HEAD:./{os.path.relpath(path, folder)}")
    except Refused:
        committed = None
    if committed != path.read_bytes():
        raise Refused(f"the save set {folder.name}/{path.name} is not committed")
    files = {path: sha256(content[path]) for path in sorted(content)}
    records.append({"version": version, "fingerprint": fingerprint(files),
                    "files": files, "ids": ids, "saves": digest})
    text = json.dumps({"format": FORMAT, "versions": records}, ensure_ascii=False, indent=1)
    (folder / REGISTER).write_bytes(f"{text}\n".encode("utf-8"))
    return version


def main(argv=None):
    parser = argparse.ArgumentParser(description="Keep published case versions unchanged.")
    commands = parser.add_subparsers(dest="command", required=True)
    checking = commands.add_parser("check")
    checking.add_argument("--base", help="git revision to compare the records with")
    checking.add_argument("scenarios", nargs="?", default=SCENARIOS)
    recording = commands.add_parser("record")
    recording.add_argument("case")
    for command in (checking, recording):
        command.add_argument("--saves", help="folder of the save sets")
    args = parser.parse_args(argv)
    try:
        if args.command == "record":
            print(f"recorded version {record(args.case, args.saves)} in {REGISTER}; commit it")
            return 0
        problems = check(args.scenarios, args.base, args.saves)
    except Refused as error:
        print(f"FAIL: {error}")
        return 1
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    for problem in problems:
        print(f"FAIL: {problem}")
    if not problems:
        print("published cases: OK")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="backslashreplace")
    sys.exit(main())
