#!/usr/bin/env python3
"""Draft scenario package validator (Phase 0). See schema/scenario.schema.json.

Usage: validate.py scenarios/<case> [--engine 0.1.2] [--release] [--json]
Exit codes: 0 clean (warnings allowed), 1 errors, 2 usage or IO problem.

Play semantics assumed by the exploration (the schema does not define them):
entering a node marks it visited and applies its effects (on every entry);
conditions are evaluated after that. Solving a puzzle the first time marks it
solved, applies on_solve (also for every accusation outcome) and moves on; a
later entry goes straight to 'next'. An accusation is submitted only once. The
first matching branch case wins. A message or choice needs its thread unlocked.
An image comparison needs all its evidence, and a contradiction its solution,
collected before it opens. add_to_flag may not leave the safe integer range.
One action passes through fewer than 1000 branches and solved puzzles.
"""
import argparse
import functools
import itertools
import json
import os
import re
import sys
import warnings
from collections import Counter, deque
from pathlib import Path, PurePosixPath

# jsonschema and Pillow are imported where they are used: published.py and
# tool/sign_release.py, which the owner runs, need only the standard library.

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "schema" / "scenario.schema.json"
DEFAULT_CAP = 200_000
ROUTE_BUDGET = 200_000
# Shared with the engine (lib/src/limits.dart); both are pinned by
# packages/engine/test/fixtures/strict_json.json.
MAX_SAFE_INTEGER = 2**53 - 1
MAX_JSON_DEPTH = 64
# What the criteria of a score add up to, scoreTotal in the engine.
SCORE_TOTAL = 100
# The first engine that gives a score, so the least a scored case may ask for.
SCORE_ENGINE_MIN = "0.1.1"
HINT_COST_ENGINE_MIN = "0.1.2"
# Nodes one action may pass through, maxAutomaticSteps in the engine.
MAX_AUTOMATIC_STEPS = 1000
BOUND_CODES = {"NUMBER_NOT_SAFE_INTEGER", "JSON_TOO_DEEP"}
COLLECTIONS = ("characters", "assets", "flags", "evidence", "timeline",
               "chapters", "threads", "nodes", "puzzles", "endings")
EFFECT_REFS = {"set_flag": "flags", "add_to_flag": "flags", "add_evidence": "evidence",
               "reveal_timeline": "timeline", "unlock_thread": "threads",
               "enter_chapter": "chapters"}
CONDITION_REFS = {"flag": "flags", "has_evidence": "evidence",
                  "puzzle_solved": "puzzles", "visited": "nodes"}

# The code answer rule of docs/scenario-authoring.md, the same as the engine's.
# Both are pinned by packages/engine/test/fixtures/code_normalisation.json.
MAX_CODE_LENGTH = 256  # code points, before normalising
DIGITS = {zero + i: str(i) for zero in (0x06F0, 0x0660) for i in range(10)}
LETTERS = {0x064A: "\u06CC", 0x0649: "\u06CC", 0x0643: "\u06A9",
           **{c: chr(c + 0x20) for c in range(0x41, 0x5B)}}
# ZWNJ, tatweel and the Unicode Bidi_Control characters.
IGNORED = dict.fromkeys([0x200C, 0x0640, 0x061C, 0x200E, 0x200F,
                         *range(0x202A, 0x202F), *range(0x2066, 0x206A)])
# Unicode White_Space; str.split() also takes U+001C to U+001F, so not used.
SPACES = re.compile("[\t\n\v\f\r \x85\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]+")
# Shorter solutions turn up in ordinary text, so a match only warns.
CLEAR_LEAK_LENGTH = 3
# Never meant in player text: control characters other than tab and line ends,
# half a surrogate pair (Flutter throws when it draws one) and the bidi
# overrides, which show letters and digits in another order than stored.
BAD_TEXT = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u202d\u202e\ud800-\udfff]")


def normalize_code(text, digits):
    text = SPACES.sub(" ", text.translate(IGNORED)).strip(" ")
    text = text.translate(LETTERS)
    return text.translate(DIGITS) if digits else text


class IOProblem(Exception):
    pass


class Report:
    def __init__(self):
        self.findings = []
        self._seen = set()

    def add(self, code, location, message, severity="error"):
        if (code, location, message) not in self._seen:
            self._seen.add((code, location, message))
            self.findings.append({"code": code, "severity": severity,
                                  "location": location, "message": message})

    def warn(self, code, location, message):
        self.add(code, location, message, "warning")

    @property
    def failed(self):
        return any(f["severity"] == "error" for f in self.findings)


def parse_strict(text, name, report):
    """json.loads, reporting what the engine's loader also refuses."""
    def pairs(items):
        for key, n in Counter(k for k, _ in items).items():
            if n > 1:
                report.add("DUPLICATE_KEY", name, f"object key '{key}' appears {n} times")
        return dict(items)

    def constant(literal):  # NaN and Infinity are not JSON.
        raise ValueError(f"'{literal}' is not a JSON value")

    value = json.loads(text, object_pairs_hook=pairs, parse_constant=constant)
    check_bounds(value, name, report)
    return value


def check_bounds(value, name, report):
    """Numbers are safe integers (so no fractions or exponents); depth is limited."""
    stack = [(value, "", 1)]
    while stack:
        item, path, depth = stack.pop()
        where = f"{name}:{path or '(root)'}"
        if isinstance(item, (dict, list)):
            if depth > MAX_JSON_DEPTH:
                report.add("JSON_TOO_DEEP", name, f"nested over {MAX_JSON_DEPTH} levels")
                continue
            children = item.items() if isinstance(item, dict) else enumerate(item)
            stack += [(child, f"{path}/{key}".lstrip("/"), depth + 1) for key, child in children]
        elif isinstance(item, float) or (
                isinstance(item, int) and abs(item) > MAX_SAFE_INTEGER):
            report.add("NUMBER_NOT_SAFE_INTEGER", where,
                       f"numbers must be integers within +/-{MAX_SAFE_INTEGER}")


def spelled(root, relative):
    """Whether each part of the path is written exactly as on disk.

    Some disks ignore case or Unicode form; the app's asset keys do not.
    """
    for part in relative.split("/"):
        if part not in os.listdir(root):
            return False
        root = root / part
    return True


def symlink_in(root, relative):
    """The first part of root/relative that is a symlink, or None.

    A package may hold none; the way to its root may.
    """
    path = root
    for part in relative.split("/"):
        path = path / part
        if os.path.islink(path):
            return path.relative_to(root).as_posix()
    return None


def check_symlinks(package, report):
    """Also the links nothing refers to: Flutter bundles whole folders."""
    def fail(error):
        raise error

    for folder, folders, files in os.walk(package, onerror=fail):
        for name in sorted(folders + files):
            path = Path(folder, name)
            if path.is_symlink():
                report.add("PACKAGE_SYMLINK", path.relative_to(package).as_posix(),
                           "a package may not hold symlinks")


def load_json(path, name, report):
    """Read `name` of the package; path is the package root joined with it."""
    try:
        root = path.parents[name.count("/")]
        if link := symlink_in(root, name):
            raise IOProblem(f"cannot read {path}: '{link}' is a symlink")
        if not path.resolve().is_relative_to(root.resolve()):
            raise IOProblem(f"cannot read {path}: it leaves the package")
        if not spelled(root, name):
            raise FileNotFoundError(f"no file is spelled '{name}'")
        return parse_strict(path.read_text(encoding="utf-8"), name, report)
    except (OSError, ValueError, RecursionError) as exc:
        raise IOProblem(f"cannot read {path}: {exc}") from exc


# ---------------------------------------------------------------- walking

def walk(value, path=""):
    """Yield (path, key, value) for every object member, at any depth."""
    if isinstance(value, dict):
        for key, child in value.items():
            child_path = f"{path}.{key}" if path else key
            yield child_path, key, child
            yield from walk(child, child_path)
    elif isinstance(value, list):
        for i, child in enumerate(value):
            label = child.get("id", i) if isinstance(child, dict) else i
            yield from walk(child, f"{path}[{label}]")


def conditions(cond, path):
    """Yield (path, leaf) for every leaf of a condition tree."""
    if "all" in cond or "any" in cond:
        op = "all" if "all" in cond else "any"
        for i, child in enumerate(cond[op]):
            yield from conditions(child, f"{path}.{op}[{i}]")
    elif "not" in cond:
        yield from conditions(cond["not"], f"{path}.not")
    else:
        yield path, cond


def all_conditions(case):
    for path, key, value in walk(case):
        if key == "when":
            yield from conditions(value, path)


def criteria(case):
    """The score criteria, in order; none without a rubric."""
    return [c for s in case.get("scoring", {}).get("sections", []) for c in s["criteria"]]


def all_effects(case):
    for path, key, value in walk(case):
        if key in ("effects", "on_solve"):
            for i, effect in enumerate(value):
                yield f"{path}[{i}]", effect


def edges(node, puzzles):
    """Static successors of a node, with where each one is declared."""
    where = f"nodes[{node['id']}]"
    if node["type"] == "choice":
        return [(o["next"], f"{where}.options[{o['id']}].next") for o in node["options"]]
    if node["type"] == "branch":
        out = [(c["next"], f"{where}.cases[{i}].next") for i, c in enumerate(node["cases"])]
        return out + [(node["else"], f"{where}.else")]
    out = [(node["next"], f"{where}.next")] if "next" in node else []
    if node["type"] == "puzzle":
        puzzle = puzzles.get(node["puzzle"], {})
        out += [(o["next"], f"puzzles[{node['puzzle']}].outcomes[{i}].next")
                for i, o in enumerate(puzzle.get("outcomes", []))]
    return out


# ---------------------------------------------------------------- static checks

def ecma_pattern(validator, pattern, instance, schema):
    """'pattern' as JSON Schema and the engine read it: ECMA 262, not Python.

    Python's `$` also matches before a final newline, and `\\d` matches the
    digits of every script.
    """
    from jsonschema.exceptions import ValidationError

    source = pattern[:-1] + r"\Z" if pattern.endswith("$") else pattern
    if validator.is_type(instance, "string") and not re.search(source, instance, re.ASCII):
        yield ValidationError(f"{instance!r} does not match {pattern!r}")


@functools.cache
def load_schema():
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def check_schema(case, report):
    from jsonschema import Draft202012Validator, validators
    from jsonschema.exceptions import best_match

    schema = load_schema()
    validator = validators.extend(Draft202012Validator, {"pattern": ecma_pattern})(schema)
    for error in validator.iter_errors(case):
        errors = [error]
        # For nodes and puzzles, report against the variant named by "type".
        if error.validator == "oneOf" and isinstance(error.instance, dict):
            kind = error.instance.get("type")
            for branch in error.validator_value:
                if branch.get("properties", {}).get("type", {}).get("const") == kind:
                    sub = validator.evolve(schema={**branch, "$defs": schema["$defs"]})
                    errors = list(sub.iter_errors(error.instance)) or errors
        for e in errors:
            path = list(error.absolute_path) if e is not error else []
            e = best_match([e])
            path += e.absolute_path
            location = "/".join(map(str, path)) or "(root)"
            report.add("SCHEMA", f"case.json:{location}", e.message[:300])


def check_duplicate_ids(case, report):
    def unique(items, where):
        for ident, n in Counter(items).items():
            if n > 1:
                report.add("DUPLICATE_ID", where, f"id '{ident}' is used {n} times")

    for name in COLLECTIONS:
        unique([x["id"] for x in case[name]], name)
    unique([s["id"] for s in case.get("scoring", {}).get("sections", [])], "scoring.sections")
    unique([c["id"] for c in criteria(case)], "scoring.criteria")
    for node in case["nodes"]:
        unique([o["id"] for o in node.get("options", [])], f"nodes[{node['id']}].options")
    for puzzle in case["puzzles"]:
        where = f"puzzles[{puzzle['id']}]"
        for name in ("regions", "items", "fields"):
            unique([x["id"] for x in puzzle.get(name, [])], f"{where}.{name}")
        unique(puzzle.get("candidates", []), f"{where}.candidates")
        for field in puzzle.get("fields", []):
            unique([o["id"] for o in field["options"]], f"{where}.fields[{field['id']}].options")


def check_references(case, report):
    ids = {name: {x["id"] for x in case[name]} for name in COLLECTIONS}

    def ref(target, collection, where):
        if target not in ids[collection]:
            report.add("BROKEN_REF", where, f"'{target}' is not an id in {collection}")

    ref(case["case"]["start_chapter"], "chapters", "case.start_chapter")
    ref(case["case"]["start_node"], "nodes", "case.start_node")
    for c in case["characters"]:
        if "avatar" in c:
            ref(c["avatar"], "assets", f"characters[{c['id']}].avatar")
    for e in case["evidence"]:
        if "asset" in e:
            ref(e["asset"], "assets", f"evidence[{e['id']}].asset")
    for t in case["threads"]:
        for c in t["characters"]:
            ref(c, "characters", f"threads[{t['id']}].characters")
    puzzles = {p["id"]: p for p in case["puzzles"]}
    for node in case["nodes"]:
        where = f"nodes[{node['id']}]"
        for field, collection in (("thread", "threads"), ("from", "characters"),
                                  ("asset", "assets"), ("puzzle", "puzzles"),
                                  ("ending", "endings")):
            if field in node:
                ref(node[field], collection, f"{where}.{field}")
        for target, location in edges(node, puzzles):
            ref(target, "nodes", location)
    for p in case["puzzles"]:
        where = f"puzzles[{p['id']}]"
        # Outcomes of a puzzle no node uses are not covered by the edge loop.
        for i, outcome in enumerate(p.get("outcomes", [])):
            ref(outcome["next"], "nodes", f"{where}.outcomes[{i}].next")
        for e in p.get("evidence", []) + p.get("candidates", []):
            ref(e, "evidence", where)
        if "character" in p:
            ref(p["character"], "characters", f"{where}.character")
    fields = {f["id"] for p in case["puzzles"] if p["type"] == "accusation"
              for f in p["fields"]}
    for where, leaf in all_conditions(case):
        for key, collection in CONDITION_REFS.items():
            if key in leaf:
                ref(leaf[key], collection, where)
        if "wrong_answers_at_most" in leaf:
            ref(leaf["wrong_answers_at_most"]["puzzle"], "puzzles", where)
        for name in leaf.get("report_correct", []):
            if name not in fields:
                report.add("BROKEN_REF", where, f"'{name}' is not a field of the accusation")
    for where, effect in all_effects(case):
        for key, collection in EFFECT_REFS.items():
            if key in effect:
                ref(effect[key], collection, where)


def check_texts(case, locales, report):
    used = {}
    for path, key, value in walk(case):
        if key.endswith("_key"):
            used.setdefault(value, path)
        elif key == "hints":
            for i, hint in enumerate(value):
                used.setdefault(hint, f"{path}[{i}]")
    if case["case"]["default_locale"] not in case["case"]["locales"]:
        report.add("DEFAULT_LOCALE", "case.default_locale", "not listed in case.locales")
    for locale, table in locales.items():
        name = f"locales/{locale}.json"
        if not isinstance(table, dict) or not all(isinstance(v, str) for v in table.values()):
            report.add("LOCALE_FORMAT", name, "must be a flat object of key to string")
            continue
        for key in sorted(used.keys() - table.keys()):
            report.add("TEXT_MISSING", f"{name} ({used[key]})", f"missing text key '{key}'")
        for key in sorted(table.keys() - used.keys()):
            report.warn("TEXT_UNUSED", name, f"key '{key}' is never used")
        for key, text in table.items():
            if any("\ud800" <= ch <= "\udfff" for ch in key):
                report.add("TEXT_CHARACTER", name, f"key {key!a} has half a surrogate pair")
            if found := BAD_TEXT.search(text):
                report.add("TEXT_CHARACTER", name,
                           f"key {key!a} has the character U+{ord(found[0]):04X}")
            if not text.strip():
                report.add("TEXT_EMPTY", name, f"key '{key}' is empty")


def check_hint_leaks(case, locales, report):
    """A hint must not state the answer of its code puzzle."""
    for p in case["puzzles"]:
        if p["type"] != "code":
            continue
        # Digits are always unified here: a reader sees them as the same number.
        solutions = {normalize_code(s, True) for s in p["solutions"]} - {""}
        for locale, table in locales.items():
            if not isinstance(table, dict):
                continue
            for key in p["hints"]:
                if not isinstance(table.get(key), str):
                    continue
                text = normalize_code(table[key], True)
                for solution in sorted(solutions):
                    found = leak(solution, text)
                    if found:
                        add = report.add if found == "clear" else report.warn
                        add("HINT_STATES_ANSWER", f"locales/{locale}.json ({key})",
                            f"the hint contains a solution of puzzle '{p['id']}'"
                            + ("" if found == "clear" else "; check that it does not give it away"))


def leak(solution, text):
    """'clear', 'possible' or None: is the solution written in the text?"""
    long_enough = len(solution) >= CLEAR_LEAK_LENGTH
    if re.search(rf"(?<![^\W_]){re.escape(solution)}(?![^\W_])", text):
        return "clear" if long_enough else "possible"
    # Inside a longer word or number.
    return "possible" if long_enough and solution in text else None


# All the finished media of one case, in bytes: the app has a size limit and
# media barely shrinks inside it (docs/narrative/case-01-media.md).
MEDIA_BUDGET = 600_000

# The leading bytes each media suffix promises, as (offset, bytes) pairs.
SIGNATURES = {
    ".webp": ((0, b"RIFF"), (8, b"WEBP")),
    ".png": ((0, b"\x89PNG\r\n\x1a\n"),),
    ".jpg": ((0, b"\xff\xd8\xff"),),
    ".jpeg": ((0, b"\xff\xd8\xff"),),
}
# A finished asset is an 'image' whose path ends in one of these, in lower case,
# as in the engine's loader and tool/private_cases.py. Nothing here decodes or
# plays audio or video, so those can only be 'planned'.
IMAGE_SUFFIXES = tuple(SIGNATURES)
PIL_FORMATS = {".webp": "WEBP", ".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG"}
PNG_END = b"\0\0\0\0IEND\xaeB`\x82"
# The one place this limit is set. A decoded picture takes width x height x 4
# bytes (RGBA) whatever the file weighs: 16 MiB at 2048 x 2048, 32 MiB for two
# compared pictures, which is modest on a 2 GB Android phone and well inside
# Flutter's 100 MiB image cache. Case 1's largest (960x720, 720x1012) take under
# 3 MiB, so there is room for sharper art. Not measured on a device.
MAX_IMAGE_SIDE = 2048


def check_media_file(asset, file, where, report):
    suffix = asset["path"][asset["path"].rindex("."):]
    try:
        with file.open("rb") as handle:
            head = handle.read(32)
        if not all(head[at:at + len(magic)] == magic
                   for at, magic in SIGNATURES[suffix]):
            report.add("ASSET_FORMAT", where, f"'{asset['path']}' is not a {suffix[1:]} file")
        else:
            check_image(file, head, asset["path"], where, report)
    # A decoder can fail in many ways; bad input is a finding, never a crash.
    except Exception as exc:
        report.add("ASSET_CORRUPT", where,
                   f"'{asset['path']}' cannot be decoded ({type(exc).__name__}: {exc})"[:300])


def webp_header(head):
    """(width, height, animated) from the first chunk of a WebP file, or None.

    Read by hand because Pillow's WebP reader allocates the whole canvas as soon
    as it opens a file.
    """
    chunk = head[12:16]
    if len(head) < 30:
        return None
    if chunk == b"VP8X":
        return (int.from_bytes(head[24:27], "little") + 1,
                int.from_bytes(head[27:30], "little") + 1, bool(head[20] & 0x02))
    if chunk == b"VP8 " and head[23:26] == b"\x9d\x01\x2a":
        return (int.from_bytes(head[26:28], "little") & 0x3FFF,
                int.from_bytes(head[28:30], "little") & 0x3FFF, False)
    if chunk == b"VP8L" and head[20] == 0x2F:
        bits = int.from_bytes(head[21:25], "little")
        return (bits & 0x3FFF) + 1, (bits >> 14 & 0x3FFF) + 1, False
    return None


def check_image(file, head, path, where, report):
    """Decode every pixel of a still picture, after checking its size."""
    from PIL import Image

    def too_large(size):
        report.add("ASSET_DIMENSIONS", where,
                   f"'{path}' is {size}; no side may exceed {MAX_IMAGE_SIDE} pixels")

    def animated():
        report.add("ASSET_ANIMATED", where, f"'{path}' is animated or has several frames")

    kind = PIL_FORMATS[path[path.rindex("."):]]
    if kind == "WEBP":
        header = webp_header(head)
        if header is None:
            report.add("ASSET_CORRUPT", where, f"'{path}' has no readable WebP header")
            return
        width, height, moving = header
        if max(width, height) > MAX_IMAGE_SIDE:
            too_large(f"{width}x{height}")
            return
        if moving:
            animated()
            return
    with warnings.catch_warnings():
        # The side limit below is far stricter than Pillow's own warning.
        warnings.simplefilter("ignore", Image.DecompressionBombWarning)
        try:
            with Image.open(file, formats=[kind]) as image:
                if max(image.size) > MAX_IMAGE_SIDE:
                    too_large("{}x{}".format(*image.size))
                    return
                if getattr(image, "is_animated", False):
                    animated()
                    return
                image.verify()  # PNG chunk checksums, which load() skips
        except Image.DecompressionBombError:
            too_large("far too large")
            return
        with Image.open(file, formats=[kind]) as image:
            image.load()
    # Pillow accepts a PNG that stops inside its end chunk.
    if kind == "PNG" and not file.read_bytes().endswith(PNG_END):
        report.add("ASSET_CORRUPT", where, f"'{path}' does not end with a complete IEND chunk")


def check_variants(file, path, where, report):
    """Flutter also bundles 2x/name, 3.0x/name, ... and may show that instead."""
    for folder in file.parent.iterdir():
        if re.search(r"\d+(\.\d*)?x\Z", folder.name, re.ASCII) and (folder / file.name).is_file():
            report.add("ASSET_PATH", where,
                       f"'{path}' has an unchecked resolution variant in '{folder.name}'")


def check_assets(case, root, release, report):
    root = root.resolve()
    sizes = {}
    for asset in case["assets"]:
        where, raw = f"assets[{asset['id']}].path", asset["path"]
        parts = PurePosixPath(raw).parts
        # JSON can escape half a surrogate pair; no file has such a name.
        if any("\ud800" <= ch <= "\udfff" for ch in raw):
            report.add("ASSET_PATH", where, f"{raw!a} is not valid Unicode")
            continue
        if raw.startswith(("/", "\\")) or re.match(r"[A-Za-z]:", raw):
            report.add("ASSET_PATH", where, f"'{raw}' is absolute")
            continue
        if ".." in parts or "\\" in raw or "\0" in raw:
            report.add("ASSET_PATH", where, f"'{raw}' is unsafe or leaves the package")
            continue
        # Before resolve(), which follows links and may not survive a loop.
        if link := symlink_in(root, raw):
            report.add("ASSET_PATH", where, f"'{raw}' goes through the symlink '{link}'")
            continue
        if not (root / raw).resolve().is_relative_to(root):
            report.add("ASSET_PATH", where, f"'{raw}' is unsafe or leaves the package")
            continue
        # The app finds a file only under the path exactly as written.
        if any(part in ("", ".") for part in raw.split("/")):
            report.add("ASSET_PATH", where, f"'{raw}' has an empty or '.' part")
            continue
        if asset["status"] == "planned":
            # The app bundles whatever is there, and a planned file is not checked.
            if (root / raw).is_file():
                report.add("ASSET_PLANNED", where,
                           f"'{raw}' is planned but the file exists; finish it or remove it")
            else:
                add = report.add if release else report.warn
                add("ASSET_PLANNED", where, f"'{raw}' is still planned")
        elif asset["kind"] != "image" or not raw.endswith(IMAGE_SUFFIXES):
            report.add("ASSET_FORMAT", where,
                       f"'{raw}' is finished: only kind 'image' ending in "
                       f"{', '.join(IMAGE_SUFFIXES)} can ship")
        elif not (root / raw).is_file() or not spelled(root, raw):
            report.add("ASSET_MISSING", where, f"'{raw}' is final but the file does not exist")
        else:
            check_media_file(asset, root / raw, where, report)
            check_variants(root / raw, raw, where, report)
            sizes[(root / raw).resolve()] = (root / raw).stat().st_size
    total = sum(sizes.values())
    if total > MEDIA_BUDGET:
        report.add("ASSET_BUDGET", "assets",
                   f"finished media are {total} bytes, over the {MEDIA_BUDGET} of one case")


def check_unlisted(case, package, report):
    """Refuses every file that the case does not name.

    Flutter bundles whole folders, with hidden files and resolution variants,
    and only the named files are checked. So pubspec.yaml is not read: a
    package holds nothing else, wherever it is.
    """
    # published.json is the register of published.py; no pubspec.yaml lists it.
    named = {"pubspec.yaml", "case.json", "published.json",
             *(f"locales/{name}.json" for name in case["case"]["locales"]),
             *(asset["path"] for asset in case["assets"])}

    def fail(error):
        raise error

    for folder, _, files in os.walk(package, onerror=fail):
        for name in sorted(files):
            relative = Path(folder, name).relative_to(package).as_posix()
            if relative not in named:
                report.add("PACKAGE_UNLISTED_FILE", relative,
                           "the case does not name this file; remove it or list it in assets")


def check_puzzles(case, report):
    puzzles = {p["id"]: p for p in case["puzzles"]}
    for p in case["puzzles"]:
        where, kind = f"puzzles[{p['id']}]", p["type"]
        if kind in ("image_compare", "contradiction"):
            pool = ([r["id"] for r in p["regions"]] if kind == "image_compare"
                    else p["candidates"])
            if p["solution"] not in pool:
                report.add("SOLUTION_UNKNOWN", where, f"solution '{p['solution']}' is not offered")
        elif kind == "order":
            if Counter(p["solution"]) != Counter(i["id"] for i in p["items"]):
                report.add("ORDER_NOT_PERMUTATION", where, "solution must list every item once")
        elif kind == "code":
            seen = set()
            for raw in p["solutions"]:
                value = normalize_code(raw, p.get("normalize_digits", True))
                if len(raw) > MAX_CODE_LENGTH:
                    report.add("CODE_TOO_LONG", where,
                               f"a code solution is over {MAX_CODE_LENGTH} characters")
                elif not value:
                    report.add("CODE_EMPTY", where, "a code solution is empty")
                elif value in seen:
                    report.add("CODE_DUPLICATE", where, f"solution '{raw}' is a duplicate")
                seen.add(value)
        else:
            names = {f["id"] for f in p["fields"]}
            for f in p["fields"]:
                if f["solution"] not in {o["id"] for o in f["options"]}:
                    report.add("SOLUTION_UNKNOWN", f"{where}.fields[{f['id']}]",
                               f"solution '{f['solution']}' is not an option")
            earlier = []
            for i, outcome in enumerate(p["outcomes"]):
                need = set(outcome["requires_correct"])
                for name in sorted(need - names):
                    report.add("OUTCOME_UNKNOWN_FIELD", f"{where}.outcomes[{i}]",
                               f"'{name}' is not a field")
                shadow = next((j for j, s in enumerate(earlier) if s <= need), None)
                if shadow is not None:
                    report.add("OUTCOME_SHADOWED", f"{where}.outcomes[{i}]",
                               f"never chosen: outcome {shadow} matches first")
                earlier.append(need)
            if p["outcomes"][-1]["requires_correct"]:
                report.add("OUTCOME_NO_FALLBACK", f"{where}.outcomes",
                           "last outcome must have an empty requires_correct")
    for node in case["nodes"]:
        if node["type"] != "puzzle" or node["puzzle"] not in puzzles:
            continue
        accusation = puzzles[node["puzzle"]]["type"] == "accusation"
        if accusation and "next" in node:
            report.add("ACCUSATION_HAS_NEXT", f"nodes[{node['id']}]",
                       "accusation nodes route through outcomes and take no 'next'")
        elif not accusation and "next" not in node:
            report.add("PUZZLE_NO_NEXT", f"nodes[{node['id']}]", "puzzle node needs 'next'")


def check_compared_pictures(case, report):
    """An image comparison shows pictures, so everything it compares has one."""
    kinds = {a["id"]: a["kind"] for a in case["assets"]}
    assets = {e["id"]: e.get("asset") for e in case["evidence"]}
    for p in case["puzzles"]:
        if p["type"] != "image_compare":
            continue
        for ident in p["evidence"]:
            if ident in assets and kinds.get(assets[ident]) != "image":
                report.add("COMPARE_NO_IMAGE", f"puzzles[{p['id']}].evidence",
                           f"evidence '{ident}' has no image asset")


def check_flag_types(case, report):
    types = {f["id"]: type(f["initial"]) for f in case["flags"]}

    def mismatch(where, flag, what):
        report.add("FLAG_TYPE", where,
                   f"flag '{flag}' is {types[flag].__name__}; {what}")

    for where, e in all_effects(case):
        flag = e.get("set_flag")
        if flag in types and type(e["value"]) is not types[flag]:
            mismatch(where, flag, f"set_flag uses {e['value']!r}")
        flag = e.get("add_to_flag")
        if flag in types and (types[flag] is not int or type(e["by"]) is not int):
            mismatch(where, flag, "add_to_flag needs an integer flag and step")
    for where, c in all_conditions(case):
        flag = c.get("flag")
        if flag in types and (type(c["value"]) is not types[flag]
                              or (c["op"] != "eq" and types[flag] is not int)):
            mismatch(where, flag, f"compared with {c['op']} {c['value']!r}")


def check_scoring(case, report):
    """What the loader requires of a rubric beyond the schema and references."""
    if "scoring" not in case:
        return
    if parse_version(case["case"]["engine"]["min"]) < parse_version(SCORE_ENGINE_MIN):
        report.add("SCORE_ENGINE_MIN", "case.engine.min",
                   f"a scored case needs engine.min {SCORE_ENGINE_MIN} or higher")
    cost = case["scoring"].get("hint_cost")
    if cost:
        if parse_version(case["case"]["engine"]["min"]) < parse_version(HINT_COST_ENGINE_MIN):
            report.add("HINT_COST_ENGINE_MIN", "case.engine.min",
                       f"a case with hint_cost needs engine.min {HINT_COST_ENGINE_MIN} or higher")
        if cost["max"] < cost["points"]:
            report.add("HINT_COST_MAX", "scoring.hint_cost.max",
                       f"max {cost['max']} is below points {cost['points']}")
    total = sum(c["points"] for c in criteria(case))
    if total != SCORE_TOTAL:
        report.add("SCORE_TOTAL", "scoring",
                   f"the points of all criteria add up to {total}, not {SCORE_TOTAL}")
    accusations = {p["id"] for p in case["puzzles"] if p["type"] == "accusation"}
    if sum(p["type"] == "accusation" for p in case["puzzles"]) > 1:
        report.add("SCORE_ACCUSATIONS", "scoring",
                   "a scored case has at most one accusation puzzle")
    for criterion in criteria(case):
        for where, leaf in conditions(criterion["when"], f"scoring[{criterion['id']}].when"):
            puzzle = leaf.get("wrong_answers_at_most", {}).get("puzzle")
            if puzzle in accusations:
                report.add("SCORE_ON_ACCUSATION", where,
                           f"'{puzzle}' is an accusation; its answers are never 'wrong'")


def parse_version(text):
    if not re.fullmatch(r"\d+\.\d+\.\d+", text, re.ASCII):
        raise IOProblem(f"invalid version '{text}'")
    return tuple(map(int, text.split(".")))


def check_engine(case, engine, report):
    low = parse_version(case["case"]["engine"]["min"])
    high = parse_version(case["case"]["engine"]["max_exclusive"])
    if low >= high:
        report.add("ENGINE_RANGE", "case.engine", "min must be lower than max_exclusive")
    elif not low <= parse_version(engine) < high:
        report.add("ENGINE_UNSUPPORTED", "case.engine", f"engine {engine} is outside the range")


def check_graph(case, report):
    puzzles = {p["id"]: p for p in case["puzzles"]}
    graph = {n["id"]: [t for t, _ in edges(n, puzzles)] for n in case["nodes"]}
    reverse = {n: [] for n in graph}
    for source, targets in graph.items():
        for target in targets:
            reverse[target].append(source)
    reachable = closure([case["case"]["start_node"]], graph)
    finishing = closure([n["id"] for n in case["nodes"] if n["type"] == "ending"], reverse)
    for node in graph:
        if node not in reachable:
            report.add("NODE_UNREACHABLE", f"nodes[{node}]", "no path from start_node")
        if node not in finishing:
            report.add("NODE_NO_ENDING", f"nodes[{node}]", "no path to any ending")
    return graph


def closure(starts, graph):
    seen, stack = set(starts), list(starts)
    while stack:
        for target in graph[stack.pop()]:
            if target not in seen:
                seen.add(target)
                stack.append(target)
    return seen


# ---------------------------------------------------------------- exploration

def explore(case, cap, report, trace=None, full=False):
    """Breadth-first search over play states. Returns summary facts.

    A dict given as `trace` receives the states and transitions (see
    parity.py). `full` tracks every piece of evidence and every visited node,
    not only what a condition reads.
    """
    nodes = {n["id"]: n for n in case["nodes"]}
    puzzles = {p["id"]: p for p in case["puzzles"]}
    leaves = [c for _, c in all_conditions(case)]
    # Only state that can change what happens or what is reported is tracked.
    seen_flags = {c["flag"] for c in leaves if "flag" in c}
    # Flags that add_to_flag could push out of the safe range within the state
    # cap are followed exactly, so that the overflow is seen.
    steps, largest = Counter(), Counter()
    for _, e in all_effects(case):
        if "add_to_flag" in e:
            steps[e["add_to_flag"]] += abs(e["by"])
        elif "set_flag" in e:
            largest[e["set_flag"]] = max(largest[e["set_flag"]], abs(e["value"]))
    risky = {f["id"] for f in case["flags"] if f["id"] in steps
             and max(largest[f["id"]], abs(f["initial"])) + steps[f["id"]] * cap
             > MAX_SAFE_INTEGER}
    seen_flags = sorted(seen_flags | risky)
    needs = {p["id"]: p.get("evidence", []) if p["type"] == "image_compare"
             else [p["solution"]] if p["type"] == "contradiction" else []
             for p in case["puzzles"]}
    observed = {
        "evidence": {c["has_evidence"] for c in leaves if "has_evidence" in c}
        | {e for items in needs.values() for e in items},
        "visited": {c["visited"] for c in leaves if "visited" in c},
    }
    if full:
        observed = {"evidence": {e["id"] for e in case["evidence"]}, "visited": set(nodes)}
    # A counter that only grows behaves the same everywhere above the largest
    # value it is compared with, so clamp it there to keep loops finite.
    shrinking = {e["add_to_flag"] for _, e in all_effects(case)
                 if "add_to_flag" in e and e["by"] < 0}
    ceiling = {}
    for c in leaves:
        if "flag" in c and type(c["value"]) is int and c["flag"] not in shrinking | risky:
            ceiling[c["flag"]] = max(c["value"] + 1, ceiling.get(c["flag"], c["value"] + 1))
    initial = {f["id"]: f["initial"] for f in case["flags"]}

    def clamp(flag, value):
        return min(value, ceiling[flag]) if flag in ceiling else value

    # What the engine would refuse in the transition being built, in order.
    problems = []

    def apply(effects, flags, evidence, unlocked):
        for e in effects:
            if "unlock_thread" in e:
                unlocked = unlocked | {e["unlock_thread"]}
                continue
            if "add_evidence" in e:
                if e["add_evidence"] in observed["evidence"]:
                    evidence = evidence | {e["add_evidence"]}
                continue
            flag = e.get("set_flag", e.get("add_to_flag"))
            if flag in seen_flags:
                i = seen_flags.index(flag)
                value = e["value"] if "set_flag" in e else flags[i] + e["by"]
                if abs(value) > MAX_SAFE_INTEGER:
                    problems.append("flagOutOfRange")
                    report.add("FLAG_OUT_OF_RANGE", f"flags[{flag}]",
                               "add_to_flag can leave the safe integer range")
                    value = max(-MAX_SAFE_INTEGER, min(value, MAX_SAFE_INTEGER))
                flags = flags[:i] + (clamp(flag, value),) + flags[i + 1:]
        return flags, evidence, unlocked

    def holds(c, state):
        _, flags, evidence, visited, solved, _, _ = state
        if "all" in c:
            return all(holds(x, state) for x in c["all"])
        if "any" in c:
            return any(holds(x, state) for x in c["any"])
        if "not" in c:
            return not holds(c["not"], state)
        if "has_evidence" in c:
            return c["has_evidence"] in evidence
        if "visited" in c:
            return c["visited"] in visited
        if "puzzle_solved" in c:
            return c["puzzle_solved"] in solved
        value = flags[seen_flags.index(c["flag"])]
        target = c["value"]
        return {"eq": value == target, "gte": value >= target,
                "lte": value <= target}[c["op"]]

    def enter(node_id, flags, evidence, visited, solved, used, unlocked):
        node = nodes[node_id]
        flags, evidence, unlocked = apply(node.get("effects", []), flags, evidence, unlocked)
        if node["type"] in ("message", "choice") and node["thread"] not in unlocked:
            problems.append("threadLocked")
            report.add("THREAD_LOCKED", f"nodes[{node_id}]",
                       f"can be entered while thread '{node['thread']}' is locked")
        if node_id in observed["visited"]:
            visited = visited | {node_id}
        return (node_id, flags, evidence, visited, solved, used, unlocked)

    def outcomes_of(puzzle):
        """Indexes of outcomes that some combination of answers can produce."""
        results = [[ok for ok, possible in (
            (True, any(o["id"] == f["solution"] for o in f["options"])),
            (False, any(o["id"] != f["solution"] for o in f["options"]))) if possible]
            for f in puzzle["fields"]]
        found = set()
        for combo in itertools.product(*results):
            right = {f["id"] for f, ok in zip(puzzle["fields"], combo) if ok}
            found.add(next((i for i, o in enumerate(puzzle["outcomes"])
                            if set(o["requires_correct"]) <= right), None))
        return sorted(found - {None})

    accusation_routes = {p["id"]: outcomes_of(p) for p in case["puzzles"]
                         if p["type"] == "accusation"}
    truth = {}  # condition path -> was it ever true
    selected = set()  # (branch node id, case index) that ever won

    def best(state):
        """holds(), for a score with no wrong answers and, if the report is
        still to be submitted, an all-correct one; a state judged at an ending
        submitted none."""
        def met(c):
            if "all" in c:
                return all(met(x) for x in c["all"])
            if "any" in c:
                return any(met(x) for x in c["any"])
            if "wrong_answers_at_most" in c:
                return c["wrong_answers_at_most"]["puzzle"] in state[4]
            if "report_correct" in c:
                return nodes[state[0]]["type"] == "puzzle"
            # 'not' too: it holds no score conditions.
            return holds(c, state)
        return {c["id"] for c in criteria(case) if met(c["when"])}

    def judged(state):
        """Whether a score can be decided on this state: a report about to be
        submitted, or an ending of a run that submitted none. A submitted one,
        right or wrong, is in the solved puzzles."""
        node = nodes[state[0]]
        if node["type"] == "ending":
            return not state[4] & accusation_routes.keys()
        return (node["type"] == "puzzle" and node["puzzle"] in accusation_routes
                and node["puzzle"] not in state[4])

    def test(cond, path, state):
        result = holds(cond, state)
        truth[path] = truth.get(path, False) or result
        return result

    def taken():
        found = tuple(problems)
        problems.clear()
        return found

    def successors(state):
        """Yields (action, next state). An accusation's action is its outcome."""
        problems.clear()
        node_id, flags, evidence, visited, solved, used, unlocked = state
        node, where = nodes[node_id], f"nodes[{node_id}]"
        kind = node["type"]
        if kind in ("message", "call"):
            yield ({"type": "continue"},
                   enter(node["next"], flags, evidence, visited, solved, used, unlocked))
        elif kind == "choice":
            available = False
            for option in node["options"]:
                key = (node_id, option["id"])
                open_ = "when" not in option or test(
                    option["when"], f"{where}.options[{option['id']}].when", state)
                if not open_ or key in used:
                    continue
                available = True
                f, e, u = apply(option.get("effects", []), flags, evidence, unlocked)
                now_used = used | {key} if option.get("once") else used
                yield ({"type": "choose", "option": option["id"]},
                       enter(option["next"], f, e, visited, solved, now_used, u))
            if not available:
                report.add("DEAD_END", where, "a reachable state has no available option")
        elif kind == "branch":
            results = [test(c["when"], f"{where}.cases[{i}].when", state)
                       for i, c in enumerate(node["cases"])]
            winner = next((i for i, ok in enumerate(results) if ok), None)
            if winner is not None:
                selected.add((node_id, winner))
            target = node["else"] if winner is None else node["cases"][winner]["next"]
            yield None, enter(target, flags, evidence, visited, solved, used, unlocked)
        elif kind == "puzzle":
            puzzle = puzzles[node["puzzle"]]
            if puzzle["id"] in solved:
                if puzzle["type"] == "accusation":
                    report.add("ACCUSATION_REENTRY", where,
                               f"accusation '{puzzle['id']}' can be entered again "
                               "after it was submitted")
                else:
                    yield None, enter(node["next"], flags, evidence, visited, solved,
                                      used, unlocked)
                return
            for item in needs[puzzle["id"]]:
                if item not in evidence:
                    report.add("PUZZLE_EVIDENCE_MISSING", where,
                               f"puzzle '{puzzle['id']}' can open before "
                               f"evidence '{item}' is collected")
            f, e, u = apply(puzzle.get("on_solve", []), flags, evidence, unlocked)
            # Always tracked: a solved puzzle is passed through without an action.
            done = solved | {puzzle["id"]}
            if puzzle["type"] == "accusation":
                targets = [(i, puzzle["outcomes"][i]["next"])
                           for i in accusation_routes[puzzle["id"]]]
            else:
                answer = {"code": lambda: {"type": "code", "text": puzzle["solutions"][0]},
                          "order": lambda: {"type": "order", "items": puzzle["solution"]},
                          "contradiction": lambda: {"type": "evidence",
                                                    "evidence": puzzle["solution"]},
                          "image_compare": lambda: {"type": "region",
                                                    "region": puzzle["solution"]}}
                targets = [(answer[puzzle["type"]](), node["next"])]
            before = taken()
            for action, target in targets:
                problems.extend(before)
                yield action, enter(target, f, e, visited, done, used, u)

    empty = frozenset()
    start = enter(case["case"]["start_node"],
                  tuple(clamp(f, initial[f]) for f in seen_flags), empty, empty, empty, empty,
                  frozenset(t["id"] for t in case["threads"] if t["initially_unlocked"]))
    start_problems = taken()
    index, states, depth, parents = {start: 0}, [start], [1], [[]]
    edges_out = {}
    queue, endings, shortest, complete = deque([0]), set(), None, True
    finals = []  # states where play stops: endings and dead ends
    while queue and complete:
        current = queue.popleft()
        node = nodes[states[current][0]]
        if node["type"] == "ending":
            endings.add(node["ending"])
            finals.append(current)
            shortest = shortest or depth[current]
            continue
        following = []
        for action, state in successors(states[current]):
            following.append((action, state, taken()))
        if not following:
            finals.append(current)
        for action, state, refused in following:
            number = index.get(state)
            if number is None:
                if len(states) >= cap:
                    complete = False
                    break
                number = index[state] = len(states)
                states.append(state)
                depth.append(depth[current] + 1)
                parents.append([])
                queue.append(number)
            parents[number].append(current)
            edges_out.setdefault(current, []).append((action, number, refused))

    def automatic(state):
        """Whether the engine passes on from here without an action."""
        node = nodes[state[0]]
        return node["type"] == "branch" or (
            node["type"] == "puzzle" and node["puzzle"] in state[4]
            and puzzles[node["puzzle"]]["type"] != "accusation")

    if trace is not None:
        trace.update(states=states, edges=edges_out, start_problems=start_problems,
                     flags=seen_flags, ceilings=ceiling, needs=needs,
                     automatic=automatic, complete=complete)

    if not complete:
        report.add("EXPLORATION_INCOMPLETE", "exploration",
                   f"stopped at the cap of {cap} states; results are not conclusive")
    else:
        check_chains(states, edges_out, automatic, report)
        if "scoring" in case:
            check_score_reachable(case, [best(s) for s in states if judged(s)], report)
        for path, ever in truth.items():
            if not ever:
                report.add("CONDITION_NEVER_TRUE", path, "false in every reachable state")
        for node in case["nodes"]:
            if node["type"] != "branch":
                continue
            for i in range(len(node["cases"])):
                path = f"nodes[{node['id']}].cases[{i}]"
                # A case that is never true is already reported above.
                if truth.get(f"{path}.when") and (node["id"], i) not in selected:
                    report.add("CASE_NEVER_SELECTED", path,
                               "never selected: an earlier case always matches first")
        entered = {s[0] for s in states}
        unreachable = {f["location"] for f in report.findings
                       if f["code"] == "NODE_UNREACHABLE"}
        for node_id in nodes:
            where = f"nodes[{node_id}]"
            if node_id not in entered and where not in unreachable:
                report.add("NODE_NEVER_REACHED", where, "no play route enters it")
        for ending in case["endings"]:
            if ending["id"] not in endings:
                report.add("ENDING_NEVER_REACHED", f"endings[{ending['id']}]",
                           "no play route reaches it")
        alive, stack = set(finals), list(finals)
        while stack:
            for p in parents[stack.pop()]:
                if p not in alive:
                    alive.add(p)
                    stack.append(p)
        # Dead ends are reported above; this finds loops that trap the player.
        for node_id in sorted({s[0] for i, s in enumerate(states) if i not in alive}):
            report.add("SOFTLOCK", f"nodes[{node_id}]",
                       "a reachable state here can no longer reach any ending")
    return {"states_explored": len(states), "shortest_playthrough_nodes": shortest,
            "endings_reached": sorted(endings)}


def check_score_reachable(case, met, report):
    """Full marks must be possible in one playthrough, not only one by one.

    `met` holds, for each state a score can be decided on, the criteria a
    faultless player would meet there.
    """
    points = {c["id"]: c["points"] for c in criteria(case)}
    most = max(met, key=lambda ids: sum(points[i] for i in ids), default=set())
    if set(points) <= most:
        return
    never = sorted(set(points).difference(*met))
    detail = (f"never met: {', '.join(never)}" if never else
              f"not met together with the rest: {', '.join(sorted(set(points) - most))}")
    report.add("SCORE_UNREACHABLE", "scoring",
               f"full marks are not possible in one playthrough; {detail}")


def check_chains(states, edges_out, automatic, report):
    """The engine refuses an action that passes through too many nodes."""
    auto = {i for i, s in enumerate(states) if automatic(s)}
    following = {i: [t for _, t, _ in edges_out.get(i, []) if t in auto] for i in auto}
    waiting = Counter(t for targets in following.values() for t in targets)
    length = {i: 1 for i in auto}
    ready = [i for i in auto if not waiting[i]]
    while ready:
        i = ready.pop()
        for t in following[i]:
            length[t] = max(length[t], length[i] + 1)
            waiting[t] -= 1
            if not waiting[t]:
                ready.append(t)
    # A state still waited for is on, or behind, a loop that never ends.
    # The node the player then rests on is one more step.
    for i in sorted(auto):
        if waiting[i] or length[i] >= MAX_AUTOMATIC_STEPS:
            report.add("AUTOMATIC_CHAIN_TOO_LONG", f"nodes[{states[i][0]}]",
                       f"one action can pass through more than {MAX_AUTOMATIC_STEPS} "
                       "branches and solved puzzles")


def longest_route(case, graph):
    """Longest simple path to an ending, ignoring conditions; None if too costly."""
    finals = {n["id"] for n in case["nodes"] if n["type"] == "ending"}
    start = case["case"]["start_node"]
    path, best, steps = {start}, 0, 0
    stack = [(start, iter(graph[start]))]
    while stack:
        node, pending = stack[-1]
        if node in finals:
            best = max(best, len(stack))
        target = next(pending, None)
        if target is None:
            stack.pop()
            path.discard(node)
        elif target not in path:
            steps += 1
            if steps > ROUTE_BUDGET:
                return None
            path.add(target)
            stack.append((target, iter(graph[target])))
    return best or None


# ---------------------------------------------------------------- entry points

def validate(package, engine="0.1.2", release=False, cap=DEFAULT_CAP):
    """Return (Report, summary or None). Raises IOProblem."""
    package, report = Path(package), Report()
    parse_version(engine)
    case = load_json(package / "case.json", "case.json", report)
    check_symlinks(package, report)
    if any(f["code"] in BOUND_CODES for f in report.findings):
        return report, None
    check_schema(case, report)
    if any(f["code"] == "SCHEMA" for f in report.findings):
        return report, None
    locales = {}
    for name in case["case"]["locales"]:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
            raise IOProblem(f"invalid locale name '{name}'")
        locales[name] = load_json(package / "locales" / f"{name}.json",
                                  f"locales/{name}.json", report)

    check_duplicate_ids(case, report)
    check_references(case, report)
    check_texts(case, locales, report)
    check_hint_leaks(case, locales, report)
    check_assets(case, package, release, report)
    check_unlisted(case, package, report)
    check_puzzles(case, report)
    check_compared_pictures(case, report)
    check_flag_types(case, report)
    check_scoring(case, report)
    check_engine(case, engine, report)

    broken = {"DUPLICATE_ID", "BROKEN_REF", "FLAG_TYPE", "DUPLICATE_KEY",
              "PUZZLE_NO_NEXT"}
    if any(f["code"] in broken for f in report.findings):
        report.warn("ANALYSIS_SKIPPED", "exploration",
                    "graph and state checks skipped until structural errors are fixed")
        return report, None
    graph = check_graph(case, report)
    facts = explore(case, cap, report)
    if report.failed:
        return report, None
    summary = {"counts": {name: len(case[name]) for name in COLLECTIONS},
               **facts, "longest_simple_path_nodes": longest_route(case, graph)}
    return report, summary


def main(argv=None):
    parser = argparse.ArgumentParser(description="Validate a scenario package.")
    parser.add_argument("package")
    parser.add_argument("--engine", default="0.1.2")
    parser.add_argument("--release", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--max-states", type=int, default=DEFAULT_CAP)
    args = parser.parse_args(argv)
    try:
        report, summary = validate(args.package, args.engine, args.release, args.max_states)
    except (IOProblem, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"ok": not report.failed, "findings": report.findings,
                          "summary": summary}, ensure_ascii=False, indent=2))
    else:
        for f in report.findings:
            print(f"{f['severity'].upper()} {f['code']} {f['location']}: {f['message']}")
        errors = sum(f["severity"] == "error" for f in report.findings)
        print(f"{errors} error(s), {len(report.findings) - errors} warning(s)")
        for key, value in (summary or {}).items():
            print(f"{key}: {'not computed' if value is None else value}")
    return 1 if report.failed else 0


if __name__ == "__main__":
    # A message may quote package text that the console cannot encode.
    sys.stdout.reconfigure(errors="backslashreplace")
    sys.exit(main())
