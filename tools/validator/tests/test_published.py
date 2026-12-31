"""Published case versions stay unchanged. Every case here is made up."""
import contextlib
import copy
import gzip
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import published  # noqa: E402
import validate  # noqa: E402
from test_validate import fixture, picture  # noqa: E402

TEXTS = {"t.x": "متن", "h.a": "a", "h.b": "b", "h.c": "c"}
EMPTY = {"format": 1, "versions": []}


def rich_case():
    """The small valid case of test_validate with one of every other kind."""
    case = fixture()
    case["case"]["access"] = {"type": "paid", "product_id": "demo_product"}
    case["timeline"] = [{"id": "tl_one", "order": 1, "time_key": "t.x", "text_key": "t.x"}]
    case["flags"].append({"id": "seen", "initial": False})
    case["scoring"] = {"version": 1, "sections": [{"id": "sec", "title_key": "t.x", "criteria": [
        {"id": "crit", "points": 100, "when": {"has_evidence": "note"}}]}]}
    case["case"]["engine"]["min"] = "0.1.1"
    case["evidence"] += [{"id": i, "kind": "photo", "title_key": "t.x", "body_key": "t.x",
                          "asset": "pic"} for i in ("shot_one", "shot_two")]
    nodes = case["nodes"]
    find(nodes, "intro")["next"] = "ring"
    find(nodes, "intro")["effects"] = [{"add_evidence": i} for i in ("shot_one", "shot_two")]
    nodes.append({"id": "ring", "type": "call", "from": "boss", "transcript_key": "t.x",
                  "next": "sort"})
    nodes += [{"id": i, "type": "puzzle", "puzzle": p, "next": n}
              for i, p, n in (("sort", "order_one", "look"), ("look", "spot", "doubt"),
                              ("doubt", "lie", "hub"))]
    hints = ["h.a", "h.b", "h.c"]
    item = lambda i: {"id": i, "label_key": "t.x"}
    case["puzzles"] += [
        {"id": "order_one", "type": "order", "prompt_key": "t.x", "hints": hints,
         "items": [item("first"), item("second"), item("third")],
         "solution": ["first", "second", "third"]},
        {"id": "spot", "type": "image_compare", "prompt_key": "t.x", "hints": hints,
         "evidence": ["shot_one", "shot_two"], "solution": "left",
         "regions": [item("left"), item("right"), item("top")]},
        {"id": "lie", "type": "contradiction", "prompt_key": "t.x", "hints": hints,
         "statement_key": "t.x", "character": "boss", "solution": "shot_one",
         "candidates": ["shot_one", "shot_two", "note"]}]
    return case


def find(items, ident):
    return next(x for x in items if x["id"] == ident)


def save_line(name, case="demo", version="0.0.1", visited=()):
    """One line of a save set, as far as published.py reads it."""
    body = json.dumps({"save_version": 2, "case_id": case, "case_version": version,
                       "state": {"case_version": version, "visited": list(visited)}},
                      separators=(",", ":")).encode()
    return b'%s\t%s,"crc32":"%08x"}\n' % (name.encode(), body[:-1], zlib.crc32(body))


class Repo(unittest.TestCase):
    """A temporary git repository with a scenarios folder."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name).resolve()
        self.root = self.temp / "repo"
        self.scenarios = self.root / "scenarios"
        self.folder = self.scenarios / "demo"
        self.scenarios.mkdir(parents=True)
        # No global or system git settings reach these repositories.
        self.env = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        before = {key: os.environ.get(key) for key in self.env}
        os.environ.update(self.env)
        self.addCleanup(self.restore_env, before)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        self.write()

    @staticmethod
    def restore_env(before):
        for key, value in before.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def git(self, *args, where=None):
        return subprocess.run(["git", "-C", str(where or self.root), *args], check=True,
                              capture_output=True, text=True).stdout.strip()

    def commit(self, message="change"):
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message)
        return self.git("rev-parse", "HEAD")

    def put(self, name, data, folder=None):
        path = (folder or self.folder) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, (dict, list)):
            data = json.dumps(data, ensure_ascii=False)
        path.write_bytes(data.encode("utf-8") if isinstance(data, str) else data)

    def write(self, case=None, texts=TEXTS):
        self.case = case or rich_case()
        self.put("case.json", self.case)
        self.put("locales/fa.json", texts)
        if not (self.folder / "assets/pic.png").exists():
            self.put("assets/pic.png", picture("PNG"))

    def bump(self, version="0.0.2", change=None, texts=TEXTS):
        case = copy.deepcopy(self.case)
        case["case"]["version"] = version
        if change:
            change(case)
        self.write(case, texts)

    def set_file(self, version, folder="demo"):
        return self.root / "saves" / folder / f"{version}.saves.gz"

    def write_set(self, version=None, folder=None):
        """A set for the case now in [folder] that passes every node; its hash."""
        folder = folder or self.folder
        case = json.loads((folder / "case.json").read_text(encoding="utf-8"))
        version = version or case["case"]["version"]
        data = gzip.compress(save_line("start", case["case"]["id"], version,
                                       [n["id"] for n in case["nodes"]]), mtime=0)
        path = self.set_file(version, folder.name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return published.sha256(data)

    def release(self):
        """Commits with a save set, records the version and commits the register."""
        self.write_set()
        self.commit()
        published.record(self.folder)
        return self.commit("release")

    def register(self):
        return json.loads((self.folder / "published.json").read_text(encoding="utf-8"))

    def problems(self, base=None):
        return published.check(self.scenarios, base)

    def assertProblem(self, *parts, base=None):
        found = self.problems(base)
        self.assertTrue(any(all(p in line for p in parts) for line in found),
                        f"no problem with {parts} in {found}")

    def assertClean(self, base=None):
        self.assertEqual(self.problems(base), [])


class FixtureTest(Repo):
    def test_the_made_up_case_is_valid_and_may_hold_a_register(self):
        self.put("published.json", EMPTY)
        report, _ = validate.validate(self.folder)
        self.assertEqual([f for f in report.findings if f["severity"] == "error"], [])

    def test_a_register_elsewhere_in_the_package_is_still_unlisted(self):
        self.put("assets/published.json", EMPTY)
        report, _ = validate.validate(self.folder)
        self.assertIn(("PACKAGE_UNLISTED_FILE", "assets/published.json"),
                      [(f["code"], f["location"]) for f in report.findings])


class SameVersionTest(Repo):
    def setUp(self):
        super().setUp()
        self.base = self.release()

    def test_unchanged_passes(self):
        self.assertClean(self.base)

    def test_one_media_byte_changed(self):
        data = bytearray((self.folder / "assets/pic.png").read_bytes())
        data[len(data) // 2] ^= 1
        self.put("assets/pic.png", bytes(data))
        self.assertProblem("'assets/pic.png' was changed")

    def test_a_text_changed(self):
        self.put("locales/fa.json", {**TEXTS, "t.x": "دیگر"})
        self.assertProblem("'locales/fa.json' was changed")

    def test_case_json_reformatted(self):
        self.put("case.json", json.dumps(self.case, indent=4))
        self.assertProblem("'case.json' was changed")

    def test_a_file_added(self):
        for name in ("assets/images/new.png", "assets/.hidden", "locales/en.json"):
            with self.subTest(name):
                self.put(name, "{}")
                self.assertProblem(f"'{name}' was added")
                (self.folder / name).unlink()

    def test_a_file_removed(self):
        (self.folder / "assets/pic.png").unlink()
        self.assertProblem("'assets/pic.png' was removed")

    def test_a_file_renamed_is_both(self):
        (self.folder / "assets/pic.png").rename(self.folder / "assets/other.png")
        self.assertProblem("'assets/pic.png' was removed")
        self.assertProblem("'assets/other.png' was added")

    def test_files_outside_the_content_do_not_count(self):
        self.put("pubspec.yaml", "name: case_demo\n")
        self.assertClean(self.base)


class VersionTest(Repo):
    def setUp(self):
        super().setUp()
        self.bump("0.2.0")
        self.base = self.release()

    def test_a_higher_version_may_change_content_and_add_ids(self):
        def add(case):
            case["evidence"].append({"id": "ev_new", "kind": "object",
                                     "title_key": "t.x", "body_key": "t.x"})
        for version in ("0.2.1", "0.10.0", "1.0.0"):
            with self.subTest(version):
                self.bump(version, add, {**TEXTS, "t.x": "نو", "t.new": "تازه"})
                self.assertClean(self.base)

    def test_a_lower_or_equal_unregistered_version(self):
        # "00.2.0" is the same number as the published one, written differently.
        for version in ("0.1.9", "0.0.1", "00.2.0"):
            with self.subTest(version):
                self.bump(version)
                self.assertProblem("is not published and not higher than the published 0.2.0")

    def test_versions_compare_as_numbers(self):
        self.bump("0.10.0")
        self.release()
        self.bump("0.9.0")
        self.assertProblem("0.9.0 is not published and not higher")

    def test_a_malformed_version(self):
        for version in ("1.0", "1.0.0\n", "۱.۰.۰", 2):
            with self.subTest(version):
                self.bump(version)
                self.assertProblem("invalid version")


class IdTest(Repo):
    def setUp(self):
        super().setUp()
        self.base = self.release()

    def test_every_kind_is_recorded(self):
        ids = self.register()["versions"][0]["ids"]
        self.assertEqual(set(ids), {
            "case", "product", "character", "evidence", "timeline", "chapter", "thread",
            "ending", "score_section", "score_criterion", "flag_bool", "flag_int",
            "asset_image", "node_message", "node_call", "node_choice", "node_puzzle",
            "node_branch", "node_ending", "option", "once_option", "puzzle_code",
            "puzzle_order", "puzzle_image_compare", "puzzle_contradiction",
            "puzzle_accusation", "region", "order_item", "field", "field_option", "text:fa"})
        self.assertIn("order_one/second", ids["order_item"])
        self.assertIn("spot/top", ids["region"])
        self.assertIn("hub/ask", ids["once_option"])

    def test_every_recorded_id_must_stay(self):
        """Takes each recorded id out of the current case in turn."""
        original = copy.deepcopy(self.case)
        for kind, names in self.register()["versions"][0]["ids"].items():
            for name in names:
                with self.subTest(kind=kind, name=name):
                    case = copy.deepcopy(original)
                    case["case"]["version"] = "0.0.2"
                    texts = dict(TEXTS)
                    remove(case, texts, kind, name)
                    self.write(case, texts)
                    self.assertProblem(f"{kind} '{name}' of published version 0.0.1 is missing")

    def test_an_id_that_changed_kind(self):
        def change(case):
            case["flags"] = [f for f in case["flags"] if f["id"] != "asked"]
            case["flags"].append({"id": "asked", "initial": False})
            find(case["puzzles"], "order_one")["type"] = "code"
        self.bump(change=change)
        self.assertProblem("flag_int 'asked'", "now has it as flag_bool")
        self.assertProblem("puzzle_order 'order_one'", "now has it as puzzle_code")

    def test_an_option_moved_to_another_node(self):
        def change(case):
            hub = find(case["nodes"], "hub")
            option = next(o for o in hub["options"] if o["id"] == "go")
            hub["options"].remove(option)
            case["nodes"].append({"id": "hub_two", "type": "choice", "thread": "main",
                                  "options": [option]})
        self.bump(change=change)
        self.assertProblem("option 'hub/go'")

    def test_an_option_that_is_no_longer_once(self):
        def change(case):
            del find(case["nodes"], "hub")["options"][0]["once"]
        self.bump(change=change)
        self.assertProblem("once_option 'hub/ask'")

    def test_an_id_of_the_first_of_two_published_versions_only(self):
        # The second record is written without 'old_item'; only the first has it.
        def drop(case):
            case["timeline"] = []
        self.bump("0.0.2", drop)
        self.commit()
        record = copy.deepcopy(self.register()["versions"][0])
        content = published.read_content(self.folder)
        files = {p: published.sha256(d) for p, d in content.items()}
        record.update(version="0.0.2", saves=self.write_set(), files=files, fingerprint=published.fingerprint(files),
                      ids=published.read_case(content)[1])
        self.assertNotIn("timeline", record["ids"])
        register = self.register()
        register["versions"].append(record)
        self.put("published.json", register)
        self.assertProblem("timeline 'tl_one' of published version 0.0.1 is missing")
        self.bump("0.0.3")
        self.assertProblem("timeline 'tl_one' of published version 0.0.1 is missing")

    def test_a_removed_locale_loses_its_keys(self):
        self.bump("0.0.2")
        (self.folder / "locales/fa.json").rename(self.folder / "locales/en.json")
        self.assertProblem("text:fa 't.x'", "now has it as text:en")

    def test_an_asset_outside_assets_is_refused(self):
        def change(case):
            case["assets"][0]["path"] = "media/pic.png"
        self.bump(change=change)
        self.assertProblem("is not under assets/")


def remove(case, texts, kind, name):
    """Renames or drops one recorded id in [case] or [texts]."""
    def rename(items, ident):
        find(items, ident)["id"] = "renamed"

    lists = {"character": "characters", "evidence": "evidence", "timeline": "timeline",
             "chapter": "chapters", "thread": "threads", "ending": "endings"}
    if kind == "case":
        case["case"]["id"] = "renamed"
    elif kind == "product":
        case["case"]["access"]["product_id"] = "renamed"
    elif kind.startswith("text:"):
        del texts[name]
    elif kind in lists:
        rename(case[lists[kind]], name)
    elif kind.startswith("flag_"):
        rename(case["flags"], name)
    elif kind.startswith("asset_"):
        rename(case["assets"], name)
    elif kind.startswith("node_"):
        rename(case["nodes"], name)
    elif kind.startswith("puzzle_"):
        rename(case["puzzles"], name)
    elif kind in ("option", "once_option"):
        node, option = name.split("/")
        rename(find(case["nodes"], node)["options"], option)
    elif kind in ("region", "order_item", "field"):
        puzzle, item = name.split("/")
        key = {"region": "regions", "order_item": "items", "field": "fields"}[kind]
        rename(find(case["puzzles"], puzzle)[key], item)
    elif kind == "field_option":
        puzzle, field, option = name.split("/")
        rename(find(find(case["puzzles"], puzzle)["fields"], field)["options"], option)
    elif kind == "score_section":
        rename(case["scoring"]["sections"], name)
    elif kind == "score_criterion":
        rename(case["scoring"]["sections"][0]["criteria"], name)
    else:
        raise AssertionError(f"the test does not know the kind {kind}")


class BaseTest(Repo):
    def setUp(self):
        super().setUp()
        self.release()
        self.bump("0.0.2")
        self.base = self.release()

    def edit_register(self, change):
        register = self.register()
        change(register["versions"])
        self.put("published.json", register)

    def test_appending_is_allowed(self):
        self.assertClean(self.base)
        self.bump("0.0.3")
        self.write_set()
        content = self.commit()
        self.assertClean(self.base)
        self.release()
        self.assertClean(content)

    def test_an_earlier_record_removed(self):
        self.edit_register(lambda versions: versions.pop(0))
        self.set_file("0.0.1").unlink()
        self.assertClean()  # only the base shows it
        self.assertProblem("version 0.0.1", "removed, moved or rewritten", base=self.base)

    def test_the_last_record_removed(self):
        self.edit_register(lambda versions: versions.pop())
        self.bump("0.0.2")
        self.assertProblem("version 0.0.2", "removed, moved or rewritten", base=self.base)

    def test_an_earlier_record_rewritten(self):
        def change(versions):
            record = versions[0]
            record["files"]["assets/pic.png"] = "0" * 64
            record["fingerprint"] = published.fingerprint(record["files"])
        self.edit_register(change)
        self.assertProblem("version 0.0.1", "rewritten", base=self.base)

    def test_an_id_taken_out_of_an_earlier_record(self):
        self.edit_register(lambda versions: versions[0]["ids"]["evidence"].pop())
        self.assertProblem("version 0.0.1", "rewritten", base=self.base)

    def test_records_reordered(self):
        self.edit_register(lambda versions: versions.reverse())
        self.assertProblem("is not higher than the one before", base=self.base)

    def test_a_record_inserted_before(self):
        def change(versions):
            versions.insert(0, {**versions[0], "version": "0.0.0"})
        self.edit_register(change)
        self.assertProblem("removed, moved or rewritten", base=self.base)

    def test_the_register_deleted(self):
        (self.folder / "published.json").unlink()
        self.set_file("0.0.1").unlink()
        self.assertClean()
        self.assertProblem("published.json was deleted", base=self.base)

    def test_the_register_emptied(self):
        self.put("published.json", EMPTY)
        self.assertProblem("removed, moved or rewritten", base=self.base)

    def test_the_case_folder_deleted(self):
        shutil.rmtree(self.folder)
        self.assertProblem("deleted or renamed", base=self.base)

    def test_the_case_folder_renamed(self):
        self.folder.rename(self.scenarios / "other")
        self.commit()
        self.assertProblem("demo:", "deleted or renamed", base=self.base)

    def test_rewritten_in_a_commit_is_still_compared_with_the_base(self):
        self.edit_register(lambda versions: versions.pop(0))
        self.set_file("0.0.1").unlink()
        head = self.commit()
        self.assertClean(head)
        self.assertProblem("removed, moved or rewritten", base=self.base)

    def test_scenarios_replaced_by_a_link_is_refused(self):
        self.scenarios.rename(self.root / "moved")
        self.scenarios.symlink_to("moved")
        with self.assertRaises(OSError):
            self.problems(self.base)


class FirstRunTest(Repo):
    def test_a_base_without_register_is_empty(self):
        self.write_set()
        base = self.commit()
        self.put("published.json", EMPTY)
        self.assertClean(base)
        self.release()
        self.assertClean(base)

    def test_a_base_without_the_scenarios_folder_is_empty(self):
        shutil.move(self.scenarios, self.temp / "aside")
        self.put("note", "x", folder=self.root)
        base = self.commit()
        shutil.move(self.temp / "aside", self.scenarios)
        self.assertClean(base)

    def test_an_empty_register_does_not_restrict(self):
        self.put("published.json", EMPTY)
        base = self.commit()
        self.put("assets/pic.png", b"other")
        self.bump("0.0.0", lambda case: case.update(timeline=[]))
        self.assertClean(base)

    def test_a_deleted_case_that_was_never_published(self):
        self.put("published.json", EMPTY)
        base = self.commit()
        shutil.rmtree(self.folder)
        self.assertClean(base)


class RollbackTest(Repo):
    def test_the_whole_content_of_an_earlier_record(self):
        first = self.release()
        original = self.case
        self.bump("0.0.2", texts={**TEXTS, "t.x": "نو"})
        second = self.release()
        self.write(original)
        self.commit()
        for base in (None, second):
            with self.subTest(base=base):
                self.assertEqual(self.problems(base), [
                    "demo: version 0.0.1 was published before 0.0.2; "
                    "the version may not go back"])
        self.git("checkout", "-q", first, "--", "scenarios/demo")
        self.assertProblem("removed, moved or rewritten", base=second)


class AddedRecordTest(Repo):
    """What a change may add to a register, against its base."""

    def made_record(self, version=None, folder=None):
        """A record of the content now in [folder], written without any check."""
        content = published.read_content(folder or self.folder)
        current, ids = published.read_case(content)
        files = {p: published.sha256(d) for p, d in content.items()}
        return {"version": version or current, "files": files,
                "fingerprint": published.fingerprint(files), "ids": ids,
                "saves": self.write_set(version, folder)}

    def add(self, *records, folder=None):
        path = (folder or self.folder) / "published.json"
        register = (json.loads(path.read_text(encoding="utf-8")) if path.exists()
                    else copy.deepcopy(EMPTY))
        register["versions"] += records
        self.put("published.json", register, folder=folder)

    def test_an_invented_middle_record(self):
        self.release()
        self.bump("0.0.3", texts={**TEXTS, "t.x": "نو"})
        base = self.commit()
        first = self.register()["versions"][0]
        self.add({**first, "version": "0.0.2", "saves": self.write_set("0.0.2")})
        self.assertClean()  # only the base shows it
        self.assertProblem("record of version 0.0.2 was added", "case is at 0.0.3", base=base)
        self.add(self.made_record())
        self.assertProblem("2 records were added", base=base)

    def test_two_new_records_at_once(self):
        for state in ("absent", "empty", "filled"):
            with self.subTest(state):
                (self.folder / "published.json").unlink(missing_ok=True)
                self.bump("0.0.1")
                if state == "empty":
                    self.put("published.json", EMPTY)
                elif state == "filled":
                    self.add(self.made_record())
                self.bump("0.0.4")
                base = self.commit()
                self.add(self.made_record("0.0.3"), self.made_record())
                self.assertClean()
                self.assertProblem("2 records were added", base=base)

    def test_a_record_for_another_version_than_the_current(self):
        base = self.commit()
        for version in ("0.0.0", "00.0.1"):
            with self.subTest(version):
                self.put("published.json", {"format": 1,
                                            "versions": [self.made_record(version)]})
                self.assertProblem(f"record of version {version} was added", base=base)

    def test_record_and_content_in_the_same_change(self):
        self.release()
        base = self.git("rev-parse", "HEAD")
        self.bump("0.0.2")
        self.release()
        self.assertClean()
        self.assertProblem("version 0.0.2 does not match the content of the base", base=base)

    def test_a_new_record_must_fit_the_content_of_the_base(self):
        """One file differs, is only in the base, or is only in the record."""
        def changed():
            self.put("assets/pic.png", b"new")

        def removed():
            (self.folder / "assets/extra").unlink()

        def added():
            self.put("assets/more", "x")

        for change in (changed, removed, added):
            with self.subTest(change.__name__):
                self.put("assets/pic.png", b"old")
                self.put("assets/extra", "x")
                (self.folder / "assets/more").unlink(missing_ok=True)
                base = self.commit()
                change()
                self.add(self.made_record())
                self.assertProblem("does not match the content of the base", base=base)
                (self.folder / "published.json").unlink()

    def test_a_case_the_base_does_not_have(self):
        base = self.commit()
        other = self.scenarios / "other"
        shutil.copytree(self.folder, other)
        self.add(self.made_record(folder=other), folder=other)
        self.assertClean()
        self.assertProblem("other:", "does not match the content of the base", base=base)

    def test_content_that_was_a_symlink_in_the_base(self):
        picture_path = self.folder / "assets/pic.png"
        # The blob of a link is its target, so these bytes have the same hash.
        data = b"elsewhere"
        for target in ("pic", "content folder"):
            with self.subTest(target):
                if target == "pic":
                    picture_path.unlink()
                    picture_path.symlink_to("elsewhere")
                else:
                    shutil.rmtree(self.folder / "assets")
                    (self.folder / "assets").symlink_to("locales")
                base = self.commit()
                if target == "pic":
                    picture_path.unlink()
                else:
                    (self.folder / "assets").unlink()
                self.put("assets/pic.png", data)
                self.add(self.made_record())
                self.assertProblem("cannot use the content of the base",
                                   "is not a regular file", base=base)
                (self.folder / "published.json").unlink()

    def test_a_base_content_file_that_cannot_be_read(self):
        self.write_set()
        base = self.commit()
        published.record(self.folder)
        blob = self.git("rev-parse", f"{base}:scenarios/demo/assets/pic.png")
        (self.root / ".git/objects" / blob[:2] / blob[2:]).unlink()
        self.assertProblem("cannot use the content of the base", "cat-file", base=base)


class ReleaseFlowTest(Repo):
    """The documented steps, in shallow clones as CI has them."""

    def assertCleanInCi(self, base):
        """Checks HEAD in a depth-1 clone that fetched only [base] besides."""
        clone = Path(tempfile.mkdtemp(dir=self.temp)) / "clone"
        subprocess.run(["git", "clone", "-q", "--depth=1", "--no-tags", self.root.as_uri(),
                        str(clone)], check=True)
        self.git("fetch", "-q", "--no-tags", "--depth=1", "origin", base, where=clone)
        self.assertEqual(published.check(clone / "scenarios", base), [])

    def merge(self, branch):
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-ff", "-m", "merge", branch)

    def test_two_releases(self):
        self.put("published.json", EMPTY)
        before = self.commit()
        for version in ("0.0.2", "0.0.3"):
            with self.subTest(version):
                # A content change with a higher version and no record.
                self.git("checkout", "-q", "-b", f"content-{version}")
                self.bump(version, texts={**TEXTS, "t.x": version})
                self.write_set()
                self.commit()
                self.assertCleanInCi(before)
                self.merge(f"content-{version}")
                self.assertCleanInCi(before)
                merged = self.git("rev-parse", "HEAD")
                # The record, on its own branch.
                self.git("checkout", "-q", "-b", f"record-{version}")
                self.assertEqual(published.record(self.folder), version)
                self.commit()
                self.assertCleanInCi(merged)  # the pull request
                self.merge(f"record-{version}")
                self.assertCleanInCi(merged)  # the push to main
                before = self.git("rev-parse", "HEAD")
        self.assertEqual([r["version"] for r in self.register()["versions"]],
                         ["0.0.2", "0.0.3"])


class UnreadableBaseTest(Repo):
    def setUp(self):
        super().setUp()
        self.base = self.release()

    def test_a_base_that_is_not_there(self):
        tree = self.git("rev-parse", "HEAD^{tree}")
        for base in ("f" * 40, "no-such-branch", "", "0" * 40, "--help", tree):
            with self.subTest(base):
                self.assertProblem("cannot read the base", base=base)

    def test_no_base_at_all_is_said_so(self):
        # What CI gets as 'before' for a branch that did not exist.
        for base in ("", "0" * 40):
            with self.subTest(base):
                self.assertProblem("no base commit (empty or all zeros)", base=base)

    def test_a_shallow_clone_without_the_base(self):
        self.commit("later")
        clone = self.temp / "clone"
        subprocess.run(["git", "clone", "-q", "--depth=1", self.root.as_uri(), str(clone)],
                       check=True)
        found = published.check(clone / "scenarios", self.base)
        self.assertEqual(len(found), 1, found)
        self.assertIn("cannot read the base", found[0])
        self.git("fetch", "-q", "--depth=1", "origin", self.base, where=clone)
        self.assertEqual(published.check(clone / "scenarios", self.base), [])

    def test_a_base_whose_register_is_broken(self):
        good = self.register()
        for broken in ("{", '{"format": 1, "versions": [], "versions": []}', "[]"):
            with self.subTest(broken):
                self.put("published.json", broken)
                base = self.commit()
                self.put("published.json", good)
                self.assertProblem("cannot read the base", base=base)

    def test_a_base_with_a_missing_object(self):
        blob = self.git("rev-parse", f"{self.base}:scenarios/demo/published.json")
        (self.root / ".git/objects" / blob[:2] / blob[2:]).unlink()
        self.assertProblem("cannot read the base", base=self.base)

    def test_not_a_git_repository(self):
        shutil.rmtree(self.root / ".git")
        self.assertProblem("cannot read the base", base=self.base)


class RegisterFormatTest(Repo):
    def setUp(self):
        super().setUp()
        self.release()
        self.good = self.register()

    def assertRefused(self, part, change):
        register = copy.deepcopy(self.good)
        change(register)
        self.put("published.json", register)
        self.assertProblem(part)

    def files(self, register, path, digest):
        """Adds a file to the record, with a fingerprint that fits."""
        record = register["versions"][0]
        record["files"][path] = digest
        record["fingerprint"] = published.fingerprint(record["files"])

    def test_the_fingerprint_must_fit_the_file_list(self):
        self.assertRefused("fingerprint does not match",
                           lambda r: r["versions"][0].update(fingerprint="0" * 64))
        self.assertRefused("fingerprint does not match",
                           lambda r: r["versions"][0]["files"].update({"case.json": "0" * 64}))

    def test_the_recorded_ids_must_be_those_of_the_content(self):
        self.assertRefused("recorded ids are not those",
                           lambda r: r["versions"][0]["ids"].pop("evidence"))

    def test_a_duplicate_version(self):
        self.assertRefused("is recorded twice",
                           lambda r: r["versions"].append(r["versions"][0]))
        self.assertRefused("is recorded twice", lambda r: r["versions"].append(
            {**r["versions"][0], "version": "00.0.1"}))

    def test_versions_must_rise(self):
        self.assertRefused("is not higher than the one before", lambda r: r["versions"].append(
            {**r["versions"][0], "version": "0.0.0"}))

    def test_bad_paths(self):
        for path in ("/etc/passwd", "assets/../case.json", "../x", "assets//a", "assets/./a",
                     "pubspec.yaml", "published.json", "assets", "assets\\a", "assets/a\n"):
            with self.subTest(path):
                self.assertRefused("is not a content path",
                                   lambda r: self.files(r, path, "0" * 64))

    def test_bad_hashes(self):
        for digest in ("0" * 63, "A" * 64, "g" * 64, "0" * 64 + "\n", 5):
            with self.subTest(digest=digest):
                self.assertRefused("is not a SHA-256",
                                   lambda r: self.files(r, "assets/x", digest))

    def test_unknown_or_missing_keys(self):
        self.assertRefused("exactly 'format' and 'versions'", lambda r: r.update(note="x"))
        self.assertRefused("'format' must be 1", lambda r: r.update(format=True))
        self.assertRefused("exactly version, fingerprint", lambda r: r["versions"][0].update(x=1))
        self.assertRefused("exactly version, fingerprint", lambda r: r["versions"][0].pop("ids"))
        self.assertRefused("unknown kind", lambda r: r["versions"][0]["ids"].update(x=["y"]))
        self.assertRefused("sorted list",
                           lambda r: r["versions"][0]["ids"].update(evidence=["b", "a"]))

    def test_duplicate_json_keys(self):
        text = json.dumps(self.good)
        for twice in (text.replace('"format": 1', '"format": 1, "format": 1'),
                      text.replace('"files": {', '"files": {"case.json": "x", ')):
            self.put("published.json", twice)
            self.assertProblem("appears 2 times")


class SpecialFileTest(Repo):
    def setUp(self):
        super().setUp()
        self.base = self.release()

    def test_a_symlink_among_the_content(self):
        outside = self.temp / "outside.png"
        outside.write_bytes((self.folder / "assets/pic.png").read_bytes())
        (self.folder / "assets/pic.png").unlink()
        (self.folder / "assets/pic.png").symlink_to(outside)
        self.assertProblem("'assets/pic.png' is a symlink")

    def test_a_linked_content_folder(self):
        (self.folder / "assets").rename(self.temp / "assets")
        (self.folder / "assets").symlink_to(self.temp / "assets")
        self.assertProblem("'assets' is a symlink")

    def test_a_linked_register(self):
        (self.folder / "published.json").rename(self.temp / "register.json")
        (self.folder / "published.json").symlink_to(self.temp / "register.json")
        self.assertProblem("published.json is not a regular file")

    def test_a_linked_case_folder(self):
        self.folder.rename(self.temp / "demo")
        self.folder.symlink_to(self.temp / "demo")
        self.assertProblem("demo: is a symlink")

    def test_a_pipe(self):
        os.mkfifo(self.folder / "assets/pipe")
        self.assertProblem("'assets/pipe' is not a regular file")


class FingerprintTest(Repo):
    def test_creation_order_does_not_matter(self):
        files = {"case.json": b"{}", "assets/b": b"2", "assets/a": b"1", "locales/fa.json": b"{}"}
        found = []
        for i, names in enumerate((list(files), list(reversed(files)))):
            folder = self.temp / str(i)
            for name in names:
                self.put(name, files[name], folder=folder)
            content = published.read_content(folder)
            found.append(published.fingerprint(
                {p: published.sha256(d) for p, d in content.items()}))
        self.assertEqual(found[0], found[1])

    def test_it_covers_paths_and_bytes(self):
        one = published.fingerprint({"assets/a": "0" * 64, "case.json": "1" * 64})
        self.assertNotEqual(one, published.fingerprint({"assets/b": "0" * 64,
                                                        "case.json": "1" * 64}))
        self.assertNotEqual(one, published.fingerprint({"assets/a": "1" * 64,
                                                        "case.json": "0" * 64}))


class RecordTest(Repo):
    def refused(self, part):
        path = self.folder / "published.json"
        before = path.read_bytes() if path.exists() else None
        with self.assertRaises(published.Refused) as caught:
            published.record(self.folder)
        self.assertIn(part, str(caught.exception))
        self.assertEqual(path.read_bytes() if path.exists() else None, before)

    def test_the_first_record_writes_only_the_register(self):
        self.put("published.json", EMPTY)
        self.write_set()
        self.commit()
        self.assertEqual(published.record(self.folder), "0.0.1")
        self.assertEqual(self.git("status", "--porcelain", "--untracked-files=all"),
                         "M scenarios/demo/published.json")
        record = self.register()["versions"][0]
        self.assertEqual(set(record["files"]), {"case.json", "locales/fa.json",
                                                "assets/pic.png"})
        self.assertClean()

    def test_a_case_without_a_register_file(self):
        self.write_set()
        self.commit()
        published.record(self.folder)
        self.assertEqual(len(self.register()["versions"]), 1)

    def test_a_version_already_recorded(self):
        self.release()
        self.refused("already recorded")

    def test_a_check_that_fails(self):
        self.release()
        self.bump("0.0.0")
        self.commit()
        self.refused("not higher than")
        self.bump("0.0.2", lambda case: case.update(timeline=[]))
        self.commit()
        self.refused("'tl_one'")

    def test_an_uncommitted_change(self):
        self.commit()
        self.put("locales/fa.json", {**TEXTS, "t.x": "دیگر"})
        self.refused("uncommitted")
        self.git("add", "-A")
        self.refused("uncommitted")

    def test_an_untracked_file(self):
        self.commit()
        self.put("assets/new.png", "x")
        self.refused("untracked")

    def test_an_ignored_file(self):
        self.put(".gitignore", "*.tmp\n", folder=self.root)
        self.commit()
        self.put("assets/a.tmp", "x")
        self.refused("ignored")

    def test_a_change_that_status_hides(self):
        self.commit()
        self.git("update-index", "--assume-unchanged", "scenarios/demo/locales/fa.json")
        self.put("locales/fa.json", {**TEXTS, "t.x": "دیگر"})
        self.refused("not the committed bytes")

    def test_the_command_line(self):
        self.write_set()
        self.commit()
        def run(*args):
            with contextlib.redirect_stdout(io.StringIO()) as out, \
                    contextlib.redirect_stderr(io.StringIO()):
                return published.main(list(args)), out.getvalue()
        self.assertEqual(run("record", str(self.folder))[0], 0)
        base = self.commit()
        self.assertEqual(run("check", "--base", base, str(self.scenarios))[0], 0)
        self.assertEqual(run("record", str(self.folder))[0], 1)
        self.assertEqual(run("check", "--base", "", str(self.scenarios))[0], 1)
        self.assertEqual(run("check", str(self.temp / "none"))[0], 2)
        self.put("locales/fa.json", "{}")
        code, out = run("check", str(self.scenarios))
        self.assertEqual(code, 1)
        self.assertIn("'locales/fa.json' was changed", out)


class SaveSetTest(Repo):
    """A record needs its version's save set, and freezes it."""

    NODES = [n["id"] for n in rich_case()["nodes"]]

    def refused(self, part):
        with self.assertRaises(published.Refused) as caught:
            published.record(self.folder)
        self.assertIn(part, str(caught.exception))
        self.assertFalse((self.folder / "published.json").exists())

    def put_set(self, data, version="0.0.1"):
        self.put(f"saves/demo/{version}.saves.gz", data, folder=self.root)

    def lines(self, *lines):
        self.put_set(gzip.compress(b"".join(lines)))
        self.commit()

    def test_no_set(self):
        self.commit()
        self.refused("the save set demo/0.0.1.saves.gz is missing")

    def test_only_the_set_of_another_version(self):
        self.write_set("0.0.0")
        self.commit()
        self.refused("set of no published and not of the current version")

    def test_an_uncommitted_set(self):
        self.commit()
        self.write_set()
        self.refused("is not committed")
        self.commit()
        self.put_set(gzip.compress(save_line("other", visited=self.NODES)))
        self.refused("is not committed")

    def test_a_set_that_is_not_of_this_case_and_version(self):
        good = save_line("a", visited=self.NODES)
        broken = good.replace(b'"demo"', b'"dem0"')
        for part, lines in (
                ("another case or version on line 2", (good, save_line("b", case="other"))),
                ("another case or version on line 2", (good, save_line("b", version="0.0.2"))),
                ("no whole save on line 1", (broken,)),
                ("no whole save on line 1", (b"a\n",)),
                ("no whole lines", (good[:-1],)),
                ("no whole lines", ()),
                (f"passes node '{min(self.NODES)}'", (save_line("a"),))):
            with self.subTest(part=part, lines=lines):
                self.lines(*lines)
                self.refused(part)

    def test_a_set_that_cannot_be_read(self):
        for data in (b"plain text", gzip.compress(b"x" * 100)[:-4]):
            with self.subTest(data[:8]):
                self.put_set(data)
                self.commit()
                self.refused("is not a gzip file")

    def test_a_linked_set(self):
        self.write_set()
        self.set_file("0.0.1").rename(self.temp / "set")
        self.set_file("0.0.1").symlink_to(self.temp / "set")
        self.commit()
        self.refused("is not a regular file")

    def test_a_record_names_the_hash_of_its_set(self):
        self.release()
        self.assertEqual(self.register()["versions"][0]["saves"],
                         published.sha256(self.set_file("0.0.1").read_bytes()))

    def test_a_published_set_is_frozen(self):
        self.release()
        self.bump("0.0.2")
        self.release()
        path = self.set_file("0.0.1")
        good = path.read_bytes()
        # Still a good set, but not the recorded one.
        path.write_bytes(gzip.compress(save_line("new", visited=self.NODES)))
        self.assertProblem("save set of published version 0.0.1 was changed")
        path.unlink()
        self.assertProblem("published version 0.0.1", "is missing")
        path.write_bytes(good)
        self.assertClean()
        shutil.rmtree(self.root / "saves")
        self.assertEqual(len(self.problems()), 2)

    def test_a_record_written_by_hand_for_a_wrong_set(self):
        self.release()
        data = gzip.compress(save_line("a", version="0.0.2", visited=self.NODES))
        self.put_set(data)
        register = self.register()
        register["versions"][0]["saves"] = published.sha256(data)
        self.put("published.json", register)
        self.assertProblem("published version 0.0.1", "another case or version")

    def test_a_register_without_the_hash(self):
        self.release()
        for value in (None, "0" * 63, 5):
            with self.subTest(value=value):
                register = self.register()
                if value is None:
                    del register["versions"][0]["saves"]
                else:
                    register["versions"][0]["saves"] = value
                self.put("published.json", register)
                self.assertProblem("saves" if value is None else "is not a SHA-256")
                self.git("checkout", "-q", "--", "scenarios")

    def test_a_new_record_takes_the_set_of_the_base(self):
        content = self.commit()
        self.write_set()
        self.commit()
        published.record(self.folder)
        self.assertProblem("does not name the save set of the base", base=content)

    def test_a_set_changed_in_the_change_that_records_it(self):
        self.write_set()
        base = self.commit()
        self.put_set(gzip.compress(save_line("other", visited=self.NODES)))
        self.commit()
        published.record(self.folder)
        self.assertProblem("does not name the save set of the base", base=base)

    def test_the_sets_of_other_versions_and_cases_are_refused(self):
        self.write_set()
        self.assertClean()
        self.write_set("0.0.0")
        self.assertProblem("saves: '0.0.0.saves.gz' is the set of no published")
        self.set_file("0.0.0").unlink()
        self.write_set("0.0.1", folder=self.folder)
        self.put("saves/demo/notes.txt", "x", folder=self.root)
        self.assertProblem("saves: 'notes.txt'")
        (self.root / "saves/demo/notes.txt").unlink()
        self.put("saves/gone/0.0.1.saves.gz", "x", folder=self.root)
        self.assertEqual(self.problems(), ["saves: 'gone' is not the folder of a case"])

    def test_another_folder_for_the_sets(self):
        self.write_set()
        (self.root / "saves").rename(self.root / "kept")
        self.commit()
        self.refused("is missing")
        kept = self.root / "kept"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(published.main(
                ["record", "--saves", str(kept), str(self.folder)]), 0)
            self.commit()
            self.assertEqual(published.main(
                ["check", "--saves", str(kept), "--base", "HEAD", str(self.scenarios)]), 0)
            self.assertEqual(published.main(["check", str(self.scenarios)]), 1)


class CaseOneSetTest(unittest.TestCase):
    """What the engine's command writes is what this script reads."""

    def test_the_kept_set_of_the_current_version(self):
        folder = published.SCENARIOS / "nilan-folio"
        version, ids = published.read_case(published.read_content(folder))
        nodes = [n for k, names in ids.items() if k.startswith("node_") for n in names]
        published.read_set(
            published.set_path(published.SCENARIOS.parent / "saves", folder.name, version),
            ids["case"][0], version, nodes)


if __name__ == "__main__":
    unittest.main()
