#!/usr/bin/env python3
"""Does a new signed mock APK update the earlier one without losing the game?
(docs/mock-signing.md)

Usage: upgrade_check.py find
       upgrade_check.py run --old APK --new APK --old-source DIR --out DIR
                            [--serial emulator-PORT] [--rehearsal]
                            [--story middle|finished]
                            [--flavor mock|bazaar|myket]

find asks GitHub (gh api, with GH_TOKEN) for the newest signed artifact of an
earlier successful run of the android workflow on main of this repository,
started by a push or by hand (workflow_dispatch), and writes found, run_id,
name and sha to GITHUB_OUTPUT.

run changes the device (root, uninstall, install, input), so it only runs on an
emulator named by --serial or ANDROID_SERIAL and verified. With the default
--story middle it installs the old
APK, plays case 1 to the middle, installs the new one over it with
`adb install -r`, checks that the game is still there and plays it to the end.
--old-source is a checkout of the old build's commit (scenarios and
app/lib/ui/strings.dart). MOCK_CERT_SHA256 is the expected certificate, with
--rehearsal REHEARSAL_CERT_SHA256 (the variables of sign_mock.py, refused the
same way).

After the ending it checks the personal record (ADR 0003) through the app and,
as root, on the disk: the save has the new build's format, the report and the
profile screen agree with what --old-source says about the old build (its save
format, engine and case versions), and deleting the record empties it, leaves
the case saves byte for byte as they were and does not bring it back after a
restart. A nickname is stored first, so that there is a record to delete even
where the old game cannot count. A load writes nothing, so the save still has
the old format after the first start and the new one at the ending.

The new build's ending must show a report card with a total if the case and the
engine version are the same in both. Otherwise, or if --old-source does not hold
the engine's version, the card may say that the game began on an older one.

--story finished is for an update that changes the rubric. The old build plays
case 1 to the ending, so a counted result exists. After the update the finished
game must open at its ending, with the result unchanged on the disk and on the
profile screen, marked as of the older rubric. The case is then started over and
played again with one hint: the report, the results file and the profile screen
must show the new total beside the old one, and reopening adds nothing. All
expected values come from --old-source and this checkout; a pair of builds they
do not fit (no run ids, same rubric, no hint cost, an unknown results format)
fails before the device is touched. It can take 35 minutes at its own limits, so
give its step at least 40.

If an install gives no answer in time, lines marked INSTALL-HANG on stderr say
what the device reports at that moment; the run then fails as before.

"NOT CHECKED" is not a pass: it means there was nothing to upgrade from.

--rehearsal is for the CI job where both APKs are of one commit, signed with a
key that job made. Every message says REHEARSAL, and a different signer is a
failure, not "NOT CHECKED".

--flavor picks the package id and with it the allow-list of device reads; the
default is mock. A store flavor is for --rehearsal alone: only mock APKs are
ever signed outside it.
"""

import argparse
import contextlib
import dataclasses
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys
import time

import emulator_play as play
import emulator_smoke as smoke
import sign_mock

WORKFLOW = ".github/workflows/android.yml"
ARTIFACT = "owner-apk-mock-"
APK = sign_mock.apk_name("x86_64")
# The events whose runs on main can sign.
EVENTS = ("push", "workflow_dispatch")
# How far back to look: RUN_PAGES * PER_PAGE successful runs of branches named
# main, of any event. GitHub lists at most 1,000 runs of a filtered query.
RUN_PAGES = 10
PER_PAGE = 100
DATA = f"/data/data/{smoke.PACKAGE}"
SAVES = f"{DATA}/no_backup/saves"
PHASE_TIMEOUT = 600
# The check of the personal record, after the ending on the new build.
RECORD_TIMEOUT = 420
# Swipes to bring the nickname field into view, and the wait for its focus.
FIELD_MOVES = 20
FOCUS_SECONDS = 10
# --story finished: each full play, and each of the two sets of checks.
STORY_TIMEOUT = 600
STORIES = ("middle", "finished")
# The results formats that --story finished can read in the old build, and the
# one it expects the new build to write.
OLD_RESULT_FORMATS, NEW_RESULT_FORMAT = (1, 2), 2
NICKNAME = "upgradecheck"
# The report on an install that hangs: seconds for each of its commands, and the
# most lines and characters a line it prints for each.
HANG_SECONDS = 10
HANG_LINES = 60
HANG_WIDTH = 400
# The tag of a `logcat -v threadtime` line, and the tags that tell of installs.
THREADTIME_TAG = re.compile(
    r"\d\d-\d\d \d\d:\d\d:\d\d\.\d{3} +\d+ +\d+ [VDIWEFAS] ([^:]*?) *:(?: |$)"
)
INSTALL_TAGS = frozenset(
    (
        "PackageManager",
        "PackageManager.DexOptimizer",
        "PackageManagerShellCommand",
        "PackageManagerService",
        "PackageInstaller",
        "PackageInstallerSession",
        "installd",
        "dex2oat",
        "adbd",
        "DefContainer",
        # Printed the stack of an install's EIO on the emulator.
        "FastPrintWriter",
    )
)
# What the record must say of the game begun on the old build.
NO_RUN_ID, COUNTED, CHANGED = "no run id", "counted", "versions changed"
PROFILES = ("profile.json", "profile.backup.json")
RESULTS = ("results.json", "results.backup.json")


class Failed(smoke.SmokeFailure):
    pass


def use_flavor(flavor):
    """The package of this flavor, here and in emulator_smoke."""
    global DATA, SAVES
    smoke.use_flavor(flavor)
    DATA = f"/data/data/{smoke.PACKAGE}"
    SAVES = f"{DATA}/no_backup/saves"


def note(text, warning=False, rehearsal=False):
    """In the log, as an annotation of the run and in its summary."""
    title = "Upgrade check"
    if rehearsal:
        title = "Upgrade rehearsal"
        text = f"REHEARSAL with a throwaway key, not an owner build: {text}"
    print(f"UPGRADE| {text}", flush=True)
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print(f"::{'warning' if warning else 'notice'}::{text}", flush=True)
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as file:
            file.write(f"{title}: {text}\n")


# ------------------------------------------------------------------------- find


def gh_api(path):
    done = subprocess.run(
        ["gh", "api", path], capture_output=True, text=True, timeout=60
    )
    if done.returncode != 0:
        raise Failed(f"gh api {path} failed: {done.stderr[:500]}")
    return json.loads(done.stdout)


def earlier_runs(repository, number, api):
    """Successful push and workflow_dispatch runs on main of this repository's
    android workflow with a lower run number, newest first, one page at a time.
    The query takes one event at most, so events are checked here, and so is
    everything it did filter."""
    for page in range(1, RUN_PAGES + 1):
        runs = api(
            f"repos/{repository}/actions/workflows/{WORKFLOW.rsplit('/', 1)[1]}/runs"
            f"?branch=main&status=success&per_page={PER_PAGE}&page={page}"
        )["workflow_runs"]
        found = [
            run
            for run in runs
            if run["event"] in EVENTS
            and run["head_branch"] == "main"
            and run["conclusion"] == "success"
            and run["path"].split("@")[0] == WORKFLOW
            and (run.get("head_repository") or {}).get("full_name") == repository
            and run["run_number"] < number
            and re.fullmatch(r"[0-9a-f]{40}", run["head_sha"])
        ]
        yield from sorted(found, key=lambda run: run["run_number"], reverse=True)
        if len(runs) < PER_PAGE:
            break


def find_previous(repository, number, api=gh_api):
    """{run_id, name, sha} of the artifact to upgrade from, or None.

    The name must be the one that run itself gives it, from its own commit.
    """
    for run in earlier_runs(repository, number, api):
        name = ARTIFACT + run["head_sha"]
        listed = api(
            f"repos/{repository}/actions/runs/{int(run['id'])}/artifacts"
            f"?name={name}&per_page=10"
        )["artifacts"]
        if any(a["name"] == name and not a["expired"] for a in listed):
            return {"run_id": int(run["id"]), "name": name, "sha": run["head_sha"]}
    return None


def find():
    repository = os.environ["GITHUB_REPOSITORY"]
    previous = find_previous(repository, int(os.environ["GITHUB_RUN_NUMBER"]))
    lines = ["found=false"]
    if previous:
        lines = ["found=true", *(f"{k}={v}" for k, v in previous.items())]
        print(f"UPGRADE| from {previous['name']} of run {previous['run_id']}")
    else:
        note("no earlier build, upgrade NOT checked", warning=True)
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as file:
        file.write("\n".join(lines) + "\n")


# ----------------------------------------------------------------------- checks


def compare_builds(old, new, expected):
    """False if there is nothing to check: the old build has another key, as
    after a rotation. Raises if the new one cannot update it for any other reason.
    """
    new_digest, old_digest = sign_mock.signer(new)[0], sign_mock.signer(old)[0]
    if new_digest != expected:
        raise Failed(f"the new APK's certificate is {new_digest}, not {expected}")
    if old_digest != new_digest:
        return False
    old_package, old_code, _ = sign_mock.badging(old)
    new_package, new_code, _ = sign_mock.badging(new)
    if not old_package == new_package == smoke.PACKAGE:
        raise Failed(f"packages {old_package} and {new_package}")
    if new_code <= old_code:
        raise Failed(f"versionCode {new_code} is not above {old_code}")
    return True


def package_state():
    """versionCode, firstInstallTime and user id of the installed app."""
    said = smoke.shell_read("dumpsys", "package", smoke.PACKAGE)
    state = {}
    for key, pattern in (
        ("code", r"\bversionCode=(\d+)"),
        ("installed", r"\bfirstInstallTime=(.+)"),
        ("user", r"\b(?:userId|appId)=(\d+)"),
    ):
        match = re.search(pattern, said)
        if not match:
            raise Failed(f"dumpsys package names no {key}")
        state[key] = match[1].strip()
    state["code"] = int(state["code"])
    return state


def installed_certificate(out):
    """The certificate of the APK that is on the device now."""
    lines = smoke.shell_read("pm", "path", smoke.PACKAGE).splitlines()
    match = len(lines) == 1 and re.fullmatch(r"package:(/\S+/base\.apk)", lines[0])
    if not match:
        raise Failed(f"pm path answered {lines}")
    pulled = out / "installed.apk"
    pulled.unlink(missing_ok=True)
    try:
        smoke.adb_read("pull", match[1], str(pulled), timeout=300)
        return sign_mock.signer(pulled)[0]
    finally:
        pulled.unlink(missing_ok=True)


def saved_files():
    """{path: SHA-256} of the saves, and the inode of the data folder (root)."""
    paths = smoke.shell_read("find", SAVES, "-type", "f").splitlines()
    if not paths or not all(re.fullmatch(rf"{SAVES}/[\w./-]+", p) for p in paths):
        raise Failed(f"no saved game under {SAVES}: {paths[:5]}")
    files = {
        path: hashlib.sha256(smoke.adb_read("exec-out", "cat", path)).hexdigest()
        for path in sorted(paths)
    }
    inode = smoke.shell_read("ls", "-d", "-i", DATA).split()
    if not inode or not inode[0].isdecimal():
        raise Failed(f"no inode of {DATA}: {inode}")
    return {"files": files, "inode": inode[0]}


def hung_install_report():
    """What the device says while an install hangs, to stderr. Reads only, each
    bounded by HANG_SECONDS. Never raises: the install's error must stand."""
    # Of each section's lines, two are for its title and why it is unreadable.
    room = HANG_LINES - 2

    def clean(text):
        return "".join(c if c.isprintable() else " " for c in text)[:HANG_WIDTH]

    def recent(lines):
        tagged = ((THREADTIME_TAG.match(line), line) for line in lines)
        return [s for tag, s in tagged if tag and tag[1] in INSTALL_TAGS][-room:]

    def sessions(lines):
        # The active ones only: the historical are of earlier installs.
        block, depth = [], None
        for line in lines:
            indent = len(line) - len(line.lstrip())
            if depth is None:
                if line.strip() == "Active install sessions:":
                    block, depth = [line], indent
            elif line.strip():
                if indent <= depth:
                    break
                block.append(line)
        return block[:room]

    def version(lines):
        wanted = ("versionCode=", "firstInstallTime=", "lastUpdateTime=")
        return [s for s in lines if any(w in s for w in wanted)][:room]

    def first(lines):
        return lines[:room]

    for title, pick, command in (
        ("adb state", first, ("get-state",)),
        # The log first: it needs no answer from the package manager.
        ("logcat lines about installing", recent,
         ("logcat", "-d", "-v", "threadtime")),
        ("install sessions", sessions, ("shell", "dumpsys", "package", "installs")),
        ("installed package", version,
         ("shell", "dumpsys", "package", smoke.PACKAGE)),
        ("free space", first, ("shell", "df", "-k", "/data")),
    ):  # fmt: skip
        try:
            output, trouble = smoke._read(*command, timeout=HANG_SECONDS)
            lines = pick(output.decode(errors="replace").splitlines())
            lines = lines or ["(none)"]
            if trouble:
                lines.append(f"unreadable: {trouble}")
            body = [clean(line) for line in lines]
            text = "\n".join([f"--- INSTALL-HANG {title} ---", *body])
            print(text, file=sys.stderr, flush=True)
        except Exception as error:  # A report must not replace the failure.
            with contextlib.suppress(Exception):
                print(clean(f"INSTALL-HANG {title}: {error!r}"), file=sys.stderr)


def install(apk, *options):
    try:
        said = smoke.adb("install", *options, str(apk), timeout=300)
    except smoke.TimedOut:
        hung_install_report()
        raise  # Never installed again here: the failure stands.
    if "Success" not in said.decode(errors="replace"):
        raise Failed(f"install failed: {said.decode(errors='replace')}")


# ---------------------------------------------------------------------- playing


def old_labels(source):
    """The interface labels of the old build, for the names the player uses."""
    strings = (source / "app/lib/ui/strings.dart").read_text(encoding="utf-8")
    found = dict(re.findall(r"static const (\w+) =\s*'([^'\\]*)';", strings))
    return {name: found.get(name, label) for name, label in play.LABELS.items()}


def engine_version(source):
    """The engine version of a checkout, or None if it does not hold it."""
    path = source / "packages/engine/lib/src/version.dart"
    if not path.is_file():
        return None
    match = re.search(r"const engineVersion = '([^']+)';", path.read_text("utf-8"))
    return match[1] if match else None


def scored_alike(old_source, old_case, new_case):
    """Whether a game begun on the old build still gets a total on the new one."""
    old_engine = engine_version(old_source)
    return (
        old_engine is not None
        and old_engine == engine_version(play.ROOT)
        and old_case["case"]["version"] == new_case["case"]["version"]
    )


def save_format(source):
    """The save format a checkout's engine writes."""
    path = source / "packages/engine/lib/src/save.dart"
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    match = re.search(r"const List<SaveMigration> saveMigrations =\s*\[([^\]]*)\];", text)
    if not match:
        raise Failed(f"cannot tell the save format: no saveMigrations in {path}")
    steps = re.sub(r"//.*", "", match[1]).split(",")
    return 1 + sum(1 for step in steps if step.strip())


@dataclasses.dataclass
class Expectation:
    """What the old build's game is to the new one, decided before playing."""

    kind: str
    old_format: int
    new_format: int
    case_id: str
    texts: dict

    def not_counted(self, reason):
        return self.texts["doesNotCount"] + self.texts["reasons"][reason]


def expectation(old_source, old_case, new_case):
    old_format, new_format = save_format(old_source), save_format(play.ROOT)
    if not old_format <= new_format or new_format < 2:
        raise Failed(f"save format {old_format} to {new_format} cannot be checked")
    if old_format == 1:  # Format 2 brought the run id.
        kind = NO_RUN_ID
    elif old_case["case"]["version"] != new_case["case"]["version"]:
        kind = CHANGED
    elif engine_version(old_source) is None:
        raise Failed(
            "cannot tell whether the old game counts: --old-source has run ids "
            "but no engine version"
        )
    else:
        kind = COUNTED if scored_alike(old_source, old_case, new_case) else CHANGED
    return Expectation(
        kind, old_format, new_format, new_case["case"]["id"], record_texts(play.ROOT)
    )


def record_texts(source):
    """The labels of the record, from the strings.dart of the new build."""
    strings = (source / "app/lib/ui/strings.dart").read_text(encoding="utf-8")
    consts = dict(re.findall(r"static const (\w+) =\s*'([^'\\]*)';", strings))

    def part(pattern):
        match = re.search(pattern, strings)
        if not match:
            raise Failed(f"strings.dart has no {pattern}")
        return match.groups()

    names = (
        "onThisPhone saveNickname nicknameSaved noResultsTitle bestHeading "
        "historyHeading noBest deleteProfile deleteQuestion delete profileTitle "
        "standingNewBest returnHome openCase"
    ).split()
    missing = [name for name in names if name not in consts]
    if missing:
        raise Failed(f"strings.dart has no {missing}")
    texts = {name: consts[name] for name in names}
    (texts["doesNotCount"],) = part(
        r"doesNotCount\(NotCounted reason\) =>\s*'([^'$]*)\$\{switch"
    )
    texts["reasons"] = dict(re.findall(r"NotCounted\.(\w+) => '([^']*)'", strings))
    for reason in ("noRunId", "profileDeleted", "versionsChanged"):
        if reason not in texts["reasons"]:
            raise Failed(f"strings.dart has no reason {reason}")
    (texts["score"],) = part(r"score\(int total, int max\) => '([^'$]*)\$\{outOf")
    of, unit = part(
        r"characterCount\(int count, int max\) =>\s*"
        r"toPersianDigits\('\$count ([^'$]*) \$max ([^'$]*)'\)"
    )
    texts["counter"] = f"[۰-۹]+ {re.escape(of)} [۰-۹]+ {re.escape(unit)}"
    return texts


@contextlib.contextmanager
def labels(replacement):
    saved = dict(play.LABELS)
    play.LABELS.update(replacement)
    try:
        yield
    finally:
        play.LABELS.update(saved)


def middle_step(route):
    """The first reply in the second half with messages and a picture behind it."""
    for index in range(len(route.steps) // 2, len(route.steps)):
        step = route.steps[index]
        if step.kind == "choice" and step.history and step.pictured:
            return index
    raise Failed("the route has no reply in its second half to stop at")


def same_step(old_route, index, new_route):
    """The index in new_route of the same visit of the same node."""
    node = old_route.steps[index].node
    visit = sum(step.node == node for step in old_route.steps[:index])
    places = [i for i, step in enumerate(new_route.steps) if step.node == node]
    if visit >= len(places) or new_route.steps[places[visit]].kind != "choice":
        raise Failed(f"the new case no longer reaches '{node}' the same way")
    return places[visit]


def added_items(new_step, kept_step):
    """(messages, evidence titles) the new case has by this reply and the save
    must not: they were added before the point it had reached."""
    return tuple(
        [item for item in dict.fromkeys(new) if item not in kept]
        for new, kept in (
            (new_step.history, kept_step.history),
            (new_step.collected, kept_step.collected),
        )
    )


def shows(text, message, kept):
    """Whether this text of the screen has the message, other than as a part of
    a kept message."""
    for longer in kept:
        if message in longer:
            text = text.replace(longer, "\n")
    return message in text


def look_at_state(player, step, when, added=((), ())):
    """At a reply: the chat's messages, the reply on offer and the evidence.
    added is what must be in neither: (messages, evidence titles). Absence is
    judged on the same reading that found the kept ones."""
    messages, titles = added
    player.step = when
    player.offered(step)
    seen = player.check_history(step, when)
    for message in messages:
        if any(shows(text, message, step.history) for text in seen):
            player.fail(
                f"a message added before the save is in the chat {when}: {message}"
            )
    player.shot(f"state-{when.replace(' ', '-')}")
    # A chat is a screen of its own; the tabs are under it.
    player.back()
    player.press("the evidence tab", play.LABELS["navEvidence"])
    player.wait(
        f"the evidence list {when}",
        lambda s: any(s.button(title) for title in step.pictured),
    )

    def evidence_list():
        areas = player.screen.scrollables()
        return max(areas, key=lambda n: n.bounds[3] - n.bounds[1]) if areas else None

    screens = player.read_through("the evidence list", evidence_list)
    for title in step.pictured:
        if not any(s.button(title) for s in screens):
            player.fail(f"the evidence '{title}' is not in the list {when}")
    for title in titles:
        if any(s.line(title) for s in screens):
            player.fail(
                f"evidence added before the save is in the list {when}: {title}"
            )
    player.shot(f"evidence-{when.replace(' ', '-')}")
    player.press("the messages tab", play.LABELS["navMessages"])


def reopen(player, step):
    """The new build: the home screen must offer to go on, not to start."""
    player.step = "opening the updated app"
    player.launch()
    player.wait(
        "the button to continue the case",
        lambda s: s.button(play.LABELS["continueCase"]),
        timeout=120,
    )
    if player.screen.button(play.LABELS["startCase"]):
        player.fail("the updated app offers to start the case: the save is lost")
    player.shot("home-after-update")
    player.press("the button to continue the case", play.LABELS["continueCase"])
    player.wait("the case screen", lambda s: s.line(play.LABELS["navEvidence"]))


# ----------------------------------------------------------------------- record


def read_json(path):
    return json.loads(smoke.adb_read("exec-out", "cat", path))


def record_files():
    """({name: JSON} of the profile and results, {path: bytes} of case saves)."""
    paths = smoke.shell_read("find", SAVES, "-type", "f").splitlines()
    if not all(re.fullmatch(rf"{SAVES}/[\w./-]+", p) for p in paths):
        raise Failed(f"odd files under {SAVES}: {paths[:5]}")
    record, saves = {}, {}
    for path in sorted(paths):
        name = path[len(SAVES) + 1 :]
        if "/" in name:
            saves[path] = smoke.adb_read("exec-out", "cat", path)
        elif name.startswith(("profile.", "results.")):
            record[name] = read_json(path) if name in PROFILES + RESULTS else None
    if not saves:
        raise Failed(f"no case save under {SAVES}")
    return record, saves


def wait_record(player, what, holds):
    """The record on the disk, once holds(record) says so."""
    end = time.monotonic() + play.STALL_SECONDS
    while True:
        try:
            record, saves = record_files()
            if holds(record):
                return record, saves
            said = json.dumps(record, ensure_ascii=False)[:600]
        except smoke.NotVerified:
            raise
        except (smoke.SmokeFailure, ValueError) as error:
            said = str(error)  # A file may be renamed while it is read.
        if time.monotonic() > end:
            player.fail(f"{what}; on the disk: {said}")
        time.sleep(1)


def check_saves(expect, run_id):
    """The newest save and its backup, at the ending on the new build."""
    for name in ("save.json", "save.backup.json"):
        save = read_json(f"{SAVES}/{expect.case_id}/{name}")
        if save.get("save_version") != expect.new_format:
            raise Failed(
                f"{name} has format {save.get('save_version')}, not {expect.new_format}"
            )
        if "run_id" not in save or save["run_id"] != run_id:
            raise Failed(f"{name} has run id {save.get('run_id')!r}, not {run_id!r}")


def report_line(player, expect, total, text, when):
    """At the ending: the card's line about the record says text."""
    player.step = f"the report {when}"
    player.scroll_to(f"the report's line '{text}'", lambda s: s.line(text))
    player.scroll_to(
        "the report card",
        lambda s: (
            s.line(play.persian(f"{total} از 100"))
            if total is not None
            else s.line(play.LABELS["reportOldVersion"])
        ),
    )
    player.shot(f"report-{when.replace(' ', '-')}")


def open_record(player, expect):
    """From the ending: home, then the profile screen."""
    texts = expect.texts
    player.press("the way home", texts["returnHome"])
    player.press("the button to the personal record", texts["profileTitle"])
    player.wait("the personal record", lambda s: s.line(texts["onThisPhone"]))


def read_record(player):
    """(lines, field values) of the whole profile screen."""

    def rows():
        areas = player.screen.scrollables()
        return max(areas, key=lambda n: n.bounds[3] - n.bounds[1]) if areas else None

    screens = player.read_through("the personal record", rows)
    lines = {line for s in screens for n in s.nodes for line in n.lines}
    return lines, {s.field().text for s in screens if s.field()}


def check_shown(player, expect, total, when):
    """The profile screen shows what the old build's game is expected to have
    left there, and nothing when "after ..." the deletion."""
    player.step = f"the personal record {when}"
    texts = expect.texts
    lines, fields = read_record(player)
    player.shot(f"record-{when.replace(' ', '-')}")
    scores = {x for x in lines if x.startswith(texts["score"])}
    totals = {x for x in lines if play.TOTAL.fullmatch(x)}
    empty = when.startswith("after") or expect.kind == NO_RUN_ID
    if empty:
        headings = {texts["bestHeading"], texts["historyHeading"]} & lines
        if scores or totals or headings or texts["noResultsTitle"] not in lines:
            player.fail(
                f"the record {when} should be empty and shows "
                f"{sorted(scores | totals | headings) or 'no note that it is'}"
            )
        if when.startswith("after") and fields != {""}:
            player.fail(f"the nickname field {when} holds {sorted(fields)}")
        return
    if texts["historyHeading"] not in lines:
        player.fail(f"the record {when} has no past run")
    if expect.kind == COUNTED:
        best = play.persian(f"{total} از 100")
        score = texts["score"] + best
        if scores != {score} or totals != {best}:
            player.fail(
                f"the record {when} should show {total} of 100, as the report "
                f"card, and shows {sorted(scores | totals)}"
            )
    else:
        reason = expect.not_counted("versionsChanged")
        if scores or totals or not {reason, texts["noBest"]} <= lines:
            player.fail(
                f"the record {when} should have one run that does not count, "
                f"and shows {sorted(scores | totals)}"
            )


def check_stored(record, expect, total, run_id):
    """The results on the disk, before the record is deleted."""
    if expect.kind == NO_RUN_ID:
        if set(record) & set(RESULTS):
            raise Failed(f"a game without a run id was recorded: {record}")
        return
    rows = record.get("results.json", {}).get("results", [])
    got = [(r.get("run_id"), r.get("status"), r.get("reason"), r.get("total"))
           for r in rows]  # fmt: skip
    want = (
        (run_id, "counted", None, total)
        if expect.kind == COUNTED
        else (run_id, "not_counted", "versionsChanged", None)
    )
    if got != [want]:
        raise Failed(f"results.json holds {got}, expected {[want]}")


def show_nickname_field(player, texts):
    """Scrolls until the whole field is inside its list, and returns it and the
    count of its characters.

    A node's bounds are cut at the list's edge, so a field that is only partly
    in view still has its middle inside the list and passes for reachable,
    with the input itself under the app bar. So neither the field nor the count
    may touch an edge. A list that the keyboard or an inset made shorter has
    its edge there."""
    last, part = None, 2
    for _ in range(FIELD_MOVES):
        screen = player.look(again=True)
        field = screen.field()
        count = next(
            (n for n in screen.nodes
             if any(re.fullmatch(texts["counter"], x) for x in n.lines)),
            None,
        )  # fmt: skip
        areas = screen.scrollables()
        area = field.scroller if field else None
        if area is None and areas:
            area = max(areas, key=lambda n: n.bounds[3] - n.bounds[1])
        if area is None:
            if field and count:
                return field, count
            time.sleep(1)
            continue
        top, bottom = area.bounds[1], area.bounds[3]
        # The field is near the top of the list: if it is not there, go up.
        down = field is not None and field.bounds[1] > top
        if down and count and count.bounds[3] < bottom:
            return field, count
        # Short moves, shorter after each turn back, so that the field is not
        # carried from past one edge to past the other again and again.
        if last is not None and down != last:
            part = min(part * 2, 8)
        last = down
        height = (bottom - top) // part
        low = top + (bottom - top - height) // 2
        middle = (area.bounds[0], low, area.bounds[2], low + height)
        player.swipe(dataclasses.replace(area, bounds=middle), down)
    player.shot("nickname-field-out-of-view")
    player.fail("the nickname field cannot be brought wholly into view")


def keyboard_open():
    return "mInputShown=true" in smoke.shell_read("dumpsys", "input_method")


def wait_focus(player, was_open):
    """After one tap on the input. Never taps again. The keyboard tells of the
    focus only if it was closed before the tap."""
    end = time.monotonic() + FOCUS_SECONDS
    while True:
        field = player.look(again=True).field()
        if (field and field.focused) or (not was_open and keyboard_open()):
            return
        if time.monotonic() > end:
            player.shot("nickname-field-not-focused")
            player.fail("the tap on the nickname field did not give it focus")
        time.sleep(1)


def set_nickname(player, expect):
    """So that there is a record to delete, whatever the game left."""
    player.step = "storing a nickname"
    texts = expect.texts
    field, count = show_nickname_field(player, texts)
    # The field's node also covers its heading; the input is just above the
    # count, so tap one count's height above it.
    top, bottom = count.bounds[1], count.bounds[3]
    was_open = keyboard_open()
    player.tap(
        dataclasses.replace(
            field, bounds=(field.bounds[0], 2 * top - bottom, field.bounds[2], top)
        )
    )
    wait_focus(player, was_open)
    player.act("input", "text", NICKNAME)
    player.wait(
        "the typed nickname", lambda s: s.field() and s.field().text == NICKNAME
    )
    if keyboard_open():
        player.back()
        time.sleep(1)
    player.press("the button to save the nickname", texts["saveNickname"])
    wait_record(
        player,
        "the nickname was not stored",
        lambda r: r.get("profile.json", {}).get("nickname") == NICKNAME,
    )
    # The note at the bottom would cover the button to delete.
    time.sleep(1)
    player.wait(
        "the note about the nickname to go",
        lambda s: not s.holds(texts["nicknameSaved"]),
    )


def delete_record(player, expect, run_id):
    """Through the screen and its question. Returns the case saves."""
    texts = expect.texts
    set_nickname(player, expect)
    player.step = "deleting the record"
    before, saves = record_files()
    old_id = before["profile.json"]["player_id"]
    player.press("the button to delete the record", texts["deleteProfile"])
    yes = player.wait(
        "the question before deleting",
        lambda s: s.holds(texts["deleteQuestion"]) and s.button(texts["delete"]),
    )
    player.shot("delete-question")
    player.tap(yes)

    def gone(record):
        profiles = [record.get(name) for name in PROFILES]
        return set(record) == set(PROFILES) and all(
            p["nickname"] is None
            and p["player_id"] != old_id
            and (run_id is None or run_id in p["closed_runs"])
            for p in profiles
        )

    _, after = wait_record(player, "the record was not deleted", gone)
    if after != saves:
        player.fail("deleting the record changed the case saves")
    return saves


def check_record(player, phone, expect, run_id):
    """From the ending on the new build."""
    player.deadline = time.monotonic() + RECORD_TIMEOUT
    total = player.total
    if expect.kind == COUNTED and total is None:
        player.fail("the report card has no total for a game that counts")
    said = (
        expect.texts["standingNewBest"]
        if expect.kind == COUNTED
        else expect.not_counted(
            "noRunId" if expect.kind == NO_RUN_ID else "versionsChanged"
        )
    )
    report_line(player, expect, total, said, "at the ending")
    check_saves(expect, run_id)
    check_stored(record_files()[0], expect, total, run_id)
    open_record(player, expect)
    check_shown(player, expect, total, "before deleting")
    saves = delete_record(player, expect, run_id)
    check_shown(player, expect, total, "after deleting")

    player.step = "reopening after the deletion"
    player.fresh = False
    phone.force_stop()
    player.launch()
    player.wait(
        "the button to open the finished case",
        lambda s: s.button(expect.texts["openCase"]),
        timeout=120,
    )
    player.press("the button to open the finished case", expect.texts["openCase"])
    player.wait("the ending", lambda s: s.line(play.LABELS["caseEnded"]))
    said = expect.not_counted("noRunId" if run_id is None else "profileDeleted")
    report_line(player, expect, total, said, "after the restart")
    open_record(player, expect)
    check_shown(player, expect, total, "after the restart")
    record, after = record_files()
    if set(record) != set(PROFILES):
        player.fail(f"the record is back after the restart: {sorted(record)}")
    if after != saves:
        player.fail("the case saves changed after the deletion")


def update_in_place(new, out, before, saves, certificate):
    """Installs new over the old build and checks that nothing else changed."""
    # Never uninstall and never -d here: that is what the owner's phone does.
    install(new, "-r")
    after = package_state()
    if after["code"] <= before["code"]:
        raise Failed(f"versionCode went from {before['code']} to {after['code']}")
    if installed_certificate(out) != certificate:
        raise Failed("the installed signer changed")
    for key in ("installed", "user"):
        if after[key] != before[key]:
            raise Failed(f"{key} changed, so this was not an update in place")
    if saved_files() != saves:
        raise Failed("the data folder or the saved game changed in the update")
    return after


def check_upgrade(
    phone, old, new, old_route, old_names, new_route, out, rehearsal=False,
    kept_route=None, may_lack_score=False, *, expect,
):
    """kept_route is the old case in the new build's texts (default: the old
    route). A save keeps what was played, not what the new case would have said
    on the way: messages and evidence added before the save do not appear."""
    stop = middle_step(old_route)
    resume = same_step(old_route, stop, new_route)
    old_step = old_route.steps[stop]
    kept = (kept_route or old_route).steps[stop]
    new_step = new_route.steps[resume]
    added = added_items(new_step, kept)
    new_step = dataclasses.replace(
        new_step, history=kept.history, pictured=kept.pictured
    )

    smoke.adb("uninstall", smoke.PACKAGE, timeout=120, check=False)
    install(old)
    player = play.Player(phone, old_route, time.monotonic() + PHASE_TIMEOUT)
    with labels(old_names):
        player.launch()
        player.wait(
            "the home screen",
            lambda s: s.button(play.LABELS["startCase"]),
            timeout=120,
        )
        player.play_steps(0, stop, restarts=False)
        look_at_state(player, old_step, "before the update")
    # The last action's save is written in the background.
    time.sleep(2)
    phone.force_stop()
    before, saves = package_state(), saved_files()
    certificate = installed_certificate(out)
    old_save = read_json(f"{SAVES}/{expect.case_id}/save.json")
    run_id = old_save.get("run_id")
    if old_save.get("save_version") != expect.old_format or (
        (run_id is None) != (expect.old_format == 1)
    ):
        raise Failed(
            f"the old build saved format {old_save.get('save_version')} with run id "
            f"{run_id!r}, but --old-source writes format {expect.old_format}"
        )

    after = update_in_place(new, out, before, saves, certificate)

    player = play.Player(phone, new_route, time.monotonic() + PHASE_TIMEOUT)
    reopen(player, new_step)
    look_at_state(player, new_step, "after the update", added=added)
    # Loading writes nothing: the format changes with the first action.
    if saved_files() != saves:
        raise Failed("the saved game changed at the first start, before any action")
    player.play_steps(resume, len(new_route.steps), restarts=False)
    player.step = "the ending"
    player.ending(may_lack_score)
    needed = {s.puzzle["id"] for s in new_route.steps[resume:] if s.kind == "puzzle"}
    if not needed | {"ending"} <= player.done:
        player.fail(f"not done: {sorted((needed | {'ending'}) - player.done)}")
    check_record(player, phone, expect, run_id)
    changed = old_step.history != kept.history
    note(
        f"{'the steps passed' if rehearsal else 'PASS'}, versionCode "
        f"{before['code']} to {after['code']}, same signer, saves unchanged, "
        f"continued at {old_step.node} and reached the ending, "
        f"save format {expect.old_format} to {expect.new_format}, record "
        f"({expect.kind}) shown, deleted and still empty after a restart, "
        f"{sum(map(len, added))} added items checked for absence"
        + (" (the case text before that point changed)" if changed else ""),
        rehearsal=rehearsal,
    )


# ---------------------------------------------------------------- story finished


def results_format(source):
    """The format of the results file a checkout's engine writes."""
    path = source / "packages/engine/lib/src/profile_files.dart"
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    # Format 1 had one number for the profile and the results.
    for name in ("_resultFormat", "_recordFormat"):
        match = re.search(rf"^const {name} = (\d+);", text, re.MULTILINE)
        if match:
            return int(match[1])
    raise Failed(f"cannot tell the results format from {path}")


def rubric_hash(scoring):
    """As the engine's canonicalJson and sha256 make it."""
    canonical = json.dumps(
        scoring, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def finished_texts(source):
    """The labels --story finished reads in the new build, beside record_texts."""
    strings = (source / "app/lib/ui/strings.dart").read_text(encoding="utf-8")
    consts = dict(re.findall(r"static const (\w+) =\s*'([^'\\]*)';", strings))
    names = "startOver startOverQuestion olderRubric".split()
    missing = [name for name in names if name not in consts]
    if missing:
        raise Failed(f"strings.dart has no {missing}")
    texts = {name: consts[name] for name in names}
    for name, pattern in (
        ("hintsTaken", r"hintsTaken\(int count\) =>\s*toPersianDigits\('([^']*)'\)"),
        ("hintDeduction",
         r"hintDeduction\(int points\) =>[^;]*?toPersianDigits\('([^']*)'\)"),
        ("recordedHint",
         r"recordedHintDeduction\(int points\) =>\s*toPersianDigits\('([^']*)'\)"),
        ("caseVersion",
         r"caseVersion\(String version\) =>\s*'([^'$]*)\\u2066\$\{"),
    ):  # fmt: skip
        match = re.search(pattern, strings)
        if not match:
            raise Failed(f"strings.dart has no {name} as expected")
        texts[name] = match[1]
    return texts


@dataclasses.dataclass
class Finished:
    """What --story finished expects, all from the two sources."""

    case_id: str
    old_format: int
    new_format: int
    old_results: int
    new_results: int
    # The rows' fields that the sources decide, as each build writes them.
    old_row: dict
    new_row: dict
    hints: int
    texts: dict


def full_row(source, case, ending):
    """A counted run of the full ending that met every criterion."""
    scoring = case["scoring"]
    sections = [
        {"id": section["id"], "points": points, "max": points}
        for section in scoring["sections"]
        for points in [sum(c["points"] for c in section["criteria"])]
    ]
    return {
        "case_id": case["case"]["id"],
        "case_version": case["case"]["version"],
        "rubric_version": scoring["version"],
        "rubric_sha256": rubric_hash(scoring),
        "engine_version": engine_version(source),
        "ending_id": ending,
        "sections": sections,
        "total": sum(section["max"] for section in sections),
        "status": "counted",
        "reason": None,
    }


def finished_expectation(old_source, old_case, new_case, old_ending, new_ending):
    """Raises for a pair of builds this story does not fit."""

    def unsupported(why):
        raise Failed(f"--story finished does not support this update: {why}")

    old_format, new_format = save_format(old_source), save_format(play.ROOT)
    if old_format < 2 or new_format < old_format:
        unsupported(f"save format {old_format} to {new_format}")
    old_results, new_results = results_format(old_source), results_format(play.ROOT)
    if old_results not in OLD_RESULT_FORMATS or new_results != NEW_RESULT_FORMAT:
        unsupported(f"results format {old_results} to {new_results}")
    if engine_version(old_source) is None or engine_version(play.ROOT) is None:
        unsupported("no engine version in a source")
    if old_case["case"]["id"] != new_case["case"]["id"]:
        unsupported("another case")
    if old_case["case"]["version"] == new_case["case"]["version"]:
        unsupported("the case version is the same")
    old_scoring, new_scoring = old_case.get("scoring"), new_case.get("scoring")
    if not old_scoring or not new_scoring:
        unsupported("a case without a rubric")
    if rubric_hash(old_scoring) == rubric_hash(new_scoring):
        unsupported("the rubric is the same, so no result becomes older")
    cost = new_scoring.get("hint_cost")
    if not cost:
        unsupported("the new rubric has no hint_cost")
    old_row = full_row(old_source, old_case, old_ending)
    if old_results >= 2:
        old_row["hint_points"] = 0
    hints = 1
    points = min(hints * cost["points"], cost["max"])
    new_row = full_row(play.ROOT, new_case, new_ending)
    new_row["total"] -= points
    new_row["hint_points"] = points
    if new_row["total"] == old_row["total"]:
        unsupported("both totals would be the same")
    return Finished(
        new_case["case"]["id"], old_format, new_format, old_results, new_results,
        old_row, new_row, hints,
        {**record_texts(play.ROOT), **finished_texts(play.ROOT)},
    )  # fmt: skip


def check_row(row, wanted, what):
    wrong = {k: row.get(k) for k, v in wanted.items() if k not in row or row[k] != v}
    if wrong:
        raise Failed(
            f"the {what} result has {wrong}, expected "
            f"{ {k: wanted[k] for k in wrong} }"
        )


def stored_results(player, count, number):
    """results.json once it has count rows, which must have this format."""
    record, _ = wait_record(
        player,
        f"results.json did not get {count} row(s)",
        lambda r: len(r.get("results.json", {}).get("results", [])) >= count,
    )
    results = record["results.json"]
    if results.get("format") != number or len(results["results"]) != count:
        raise Failed(
            f"results.json has format {results.get('format')} and "
            f"{len(results['results'])} rows, expected format {number} and {count}"
        )
    return results["results"]


def open_finished(player, expect):
    """From a new launch: the finished case, at its ending."""
    texts = expect.texts
    player.wait(
        "the button to open the finished case",
        lambda s: s.button(texts["openCase"]),
        timeout=120,
    )
    for label in ("startCase", "continueCase"):
        if player.screen.button(play.LABELS[label]):
            player.fail("the updated app does not have the case as finished")
    player.press("the button to open the finished case", texts["openCase"])
    player.wait("the ending", lambda s: s.line(play.LABELS["caseEnded"]))
    title = player.route.text(player.route.ending["title_key"])
    player.scroll_to("the ending's title", lambda s: s.line(title))


def check_profile(player, expect, rows, best, when):
    """rows: per past run (total, case version, lines it has, lines it lacks).
    best: the total shown as the best of the current rubric, or None."""
    player.step = f"the personal record {when}"
    texts = expect.texts

    def area():
        areas = player.screen.scrollables()
        return max(areas, key=lambda n: n.bounds[3] - n.bounds[1]) if areas else None

    screens = player.read_through("the personal record", area)
    nodes = {tuple(n.lines) for s in screens for n in s.nodes}
    lines = {line for node in nodes for line in node}
    player.shot(f"record-{when.replace(' ', '-')}")

    def score(total):
        return texts["score"] + play.persian(f"{total} از 100")

    if texts["historyHeading"] not in lines:
        player.fail(f"the record {when} has no past run")
    shown = {x for x in lines if x.startswith(texts["score"])}
    if shown != {score(total) for total, *_ in rows}:
        player.fail(f"the record {when} shows the runs' scores {sorted(shown)}")
    for total, version, has, lacks in rows:
        of_run = [node for node in nodes if score(total) in node]
        has = [texts["caseVersion"] + play.persian(version), *has]
        if (
            len(of_run) != 1
            or not set(has) <= set(of_run[0])
            or set(lacks) & set(of_run[0])
        ):
            player.fail(
                f"the run of {total} {when} should have {has} and lack {lacks}, "
                f"and shows {of_run}"
            )
    totals = {x for x in lines if play.TOTAL.fullmatch(x)}
    wanted = set() if best is None else {play.persian(f"{best} از 100")}
    if totals != wanted or (best is None) != (texts["noBest"] in lines):
        player.fail(
            f"the best of the current rubric {when} should be {best}, and shows "
            f"{sorted(totals)}"
        )


def keep(out, name, data):
    """Evidence beside the screenshots. An emulator's data only."""
    (out / name).write_bytes(data)


def check_finished_upgrade(
    phone, old, new, old_route, old_names, new_route, out, *, expect,
):
    """--story finished: see the top of this file."""
    texts = expect.texts
    folder = f"{SAVES}/{expect.case_id}"

    smoke.adb("uninstall", smoke.PACKAGE, timeout=120, check=False)
    install(old)
    player = play.Player(phone, old_route, time.monotonic() + STORY_TIMEOUT)
    with labels(old_names):
        player.launch()
        player.wait(
            "the home screen",
            lambda s: s.button(play.LABELS["startCase"]),
            timeout=120,
        )
        player.play_steps(0, len(old_route.steps), restarts=False)
        player.step = "the ending on the old build"
        player.ending()
        if player.total != expect.old_row["total"]:
            player.fail(
                f"the old report shows {player.total}, not {expect.old_row['total']}"
            )
        rows = stored_results(player, 1, expect.old_results)
    check_row(rows[0], expect.old_row, "old build's")
    if expect.old_results == 1 and "hint_points" in rows[0]:
        raise Failed("a result of format 1 has hint_points")
    old_result = rows[0]
    # The last writes are in the background.
    time.sleep(2)
    phone.force_stop()
    before, saves = package_state(), saved_files()
    certificate = installed_certificate(out)
    old_save = smoke.adb_read("exec-out", "cat", f"{folder}/save.json")
    run_id = json.loads(old_save).get("run_id")
    if (
        json.loads(old_save).get("save_version") != expect.old_format
        or not run_id
        or old_result.get("run_id") != run_id
    ):
        raise Failed(
            f"the old save is not format {expect.old_format} with the run id of "
            f"the result: {old_result.get('run_id')!r} and {run_id!r}"
        )
    keep(out, "old-save.json", old_save)
    keep(out, "old-results.json",
         smoke.adb_read("exec-out", "cat", f"{SAVES}/results.json"))  # fmt: skip
    keep(out, "old-report.txt", f"{player.total}\n".encode())

    after = update_in_place(new, out, before, saves, certificate)

    player = play.Player(phone, new_route, time.monotonic() + RECORD_TIMEOUT)
    player.step = "opening the updated app"
    player.launch()
    open_finished(player, expect)
    player.scroll_to(
        "the note that the game is of an older version",
        lambda s: s.line(play.LABELS["reportOldVersion"]),
    )
    player.scroll_to(
        "the line that the score is of an older rubric",
        lambda s: s.line(texts["olderRubric"]),
    )
    player.shot("report-after-update")
    open_record(player, expect)
    older = (
        expect.old_row["total"], expect.old_row["case_version"],
        [texts["olderRubric"]], [],
    )  # fmt: skip
    check_profile(player, expect, [older], None, "after the update")
    if saved_files() != saves:
        raise Failed("the first start changed the saves or the record")

    player.step = "starting the case over"
    player.deadline = time.monotonic() + STORY_TIMEOUT
    player.back()
    open_finished(player, expect)
    player.press("the button to start over", texts["startOver"])
    yes = player.wait(
        "the question before starting over",
        lambda s: s.holds(texts["startOverQuestion"]) and s.button(texts["startOver"]),
    )
    player.tap(yes)
    player.wait(
        "the case as new",
        lambda s: s.line(play.LABELS["navEvidence"])
        and not s.line(play.LABELS["caseEnded"]),
    )
    # One hint, at the puzzle where the route has its wrong answer and restart.
    hinted = new_route.puzzle_restart
    player.play_steps(0, hinted, restarts=False)
    player.step = f"step {hinted + 1} with a hint"
    player.puzzle(new_route.steps[hinted], True)
    player.play_steps(hinted + 1, len(new_route.steps), restarts=False)
    player.step = "the ending on the new build"
    player.ending()
    if "hint" not in player.done:
        player.fail("no hint was taken")
    total, points = expect.new_row["total"], expect.new_row["hint_points"]
    if player.total != total:
        player.fail(f"the report shows {player.total}, not {total}")

    def report(when):
        player.step = f"the report {when}"
        for line in (
            texts["hintsTaken"].replace("$count", str(expect.hints)),
            texts["hintDeduction"].replace("$points", str(points)),
        ):
            player.scroll_to(
                f"the hint row's '{play.persian(line)}'",
                lambda s: s.line(play.persian(line)),
            )
        report_line(player, expect, total, texts["standingNewBest"], when)

    report("at the ending")
    player.deadline = time.monotonic() + RECORD_TIMEOUT
    rows = stored_results(player, 2, expect.new_results)
    # The old row as it was; format 1 only gains the hint points it could not have.
    wanted = {**old_result, "hint_points": old_result.get("hint_points", 0)}
    if rows[0] != wanted:
        raise Failed(f"the old result changed: {rows[0]}, was {wanted}")
    check_row(rows[1], expect.new_row, "new run's")
    new_id = rows[1].get("run_id")
    if not new_id or new_id == run_id:
        raise Failed(f"the new run has run id {new_id!r}, the old one {run_id!r}")
    if rows[1].get("player_id") != old_result.get("player_id"):
        raise Failed("the new run is of another player id")
    check_saves(expect, new_id)
    time.sleep(2)
    written = saved_files()

    player.step = "reopening after the new run"
    player.fresh = False
    phone.force_stop()
    player.launch()
    open_finished(player, expect)
    report("after the restart")
    open_record(player, expect)
    newer = (
        total, expect.new_row["case_version"],
        [play.persian(texts["recordedHint"].replace("$points", str(points)))],
        [texts["olderRubric"]],
    )  # fmt: skip
    check_profile(player, expect, [older, newer], total, "after the restart")
    if stored_results(player, 2, expect.new_results) != rows:
        raise Failed("reopening changed the results")
    if saved_files() != written:
        raise Failed("reopening changed the saves or the record")
    note(
        f"PASS (finished story), versionCode {before['code']} to {after['code']}, "
        f"same signer, old result {expect.old_row['total']} kept as older rubric "
        f"{expect.old_row['rubric_version']}, new run {total} with "
        f"{expect.hints} hint under rubric {expect.new_row['rubric_version']}, "
        f"results format {expect.old_results} to {expect.new_results}, two rows, "
        "none added by reopening"
    )


def run(args):
    case = play.DEFAULT_CASE.relative_to(play.ROOT)
    old_case, old_texts = play.load_case(args.old_source / case)
    new_case, new_texts = play.load_case(play.DEFAULT_CASE)
    old_route = play.plan_route(old_case, old_texts)
    new_route = play.plan_route(new_case, new_texts)
    kept_route = play.plan_route(old_case, new_texts)
    old_names = old_labels(args.old_source)

    smoke.use_emulator(args.serial)
    args.out.mkdir(parents=True, exist_ok=True)
    expected = sign_mock.expected_certificate(args.rehearsal)
    if not compare_builds(args.old, args.new, expected):
        if args.rehearsal:
            raise Failed("the two rehearsal APKs have different signers")
        note(
            "upgrade NOT checked: the earlier build is signed with another key "
            "(a rotated key cannot update it)",
            warning=True,
        )
        return 0

    # From the sources alone, so that no outcome can choose it.
    if args.story == "finished":
        expect = finished_expectation(
            args.old_source, old_case, new_case,
            old_route.ending["id"], new_route.ending["id"],
        )  # fmt: skip
    else:
        expect = expectation(args.old_source, old_case, new_case)
    phone = smoke.Phone(args.out)
    phone.wait_for_boot()
    smoke.become_root()  # The saves can only be compared as root.
    for name in ("window_animation", "transition_animation", "animator_duration"):
        smoke.shell("settings", "put", "global", f"{name}_scale", "0")
    smoke.shell("svc", "power", "stayon", "true")
    smoke.shell("input", "keyevent", "82")
    smoke.adb("logcat", "-c", check=False)
    with phone.log.open("wb") as log:
        logcat = subprocess.Popen(
            smoke.command("logcat", "-v", "threadtime"), stdout=log
        )
    try:
        if args.story == "finished":
            check_finished_upgrade(
                phone, args.old, args.new, old_route, old_names, new_route,
                args.out, expect=expect,
            )  # fmt: skip
        else:
            check_upgrade(
                phone, args.old, args.new, old_route, old_names, new_route,
                args.out, args.rehearsal, kept_route,
                not scored_alike(args.old_source, old_case, new_case),
                expect=expect,
            )  # fmt: skip
        crashes = smoke.crash_lines(phone.read_log(), phone.pids)
        if crashes:
            raise Failed("crash or Flutter error:\n" + "\n".join(crashes[:40]))
    except smoke.SmokeFailure:
        phone.screenshot("upgrade-failure.png")
        print(smoke.diagnostics(phone), file=sys.stderr)
        raise
    finally:
        time.sleep(2)
        logcat.terminate()
        logcat.wait(timeout=30)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("find", "run"))
    parser.add_argument("--old", type=pathlib.Path)
    parser.add_argument("--new", type=pathlib.Path)
    parser.add_argument("--old-source", type=pathlib.Path)
    parser.add_argument("--out", type=pathlib.Path)
    parser.add_argument("--serial", help="emulator-PORT, default: ANDROID_SERIAL")
    parser.add_argument("--rehearsal", action="store_true",
                        help="run: both APKs signed with a throwaway key")
    parser.add_argument("--story", choices=STORIES, default=STORIES[0],
                        help="run: update mid-game, or after a scored ending")
    parser.add_argument("--flavor", choices=tuple(smoke.PACKAGES), default="mock",
                        help="run: a store flavor needs --rehearsal")
    args = parser.parse_args(argv)
    if args.flavor != "mock" and (args.action != "run" or not args.rehearsal):
        parser.error("a store flavor is for run --rehearsal only")
    use_flavor(args.flavor)
    if args.story == "finished" and args.rehearsal:
        parser.error("--story finished needs two versions, not a rehearsal")
    if args.action == "run" and None in (args.old, args.new, args.old_source, args.out):
        parser.error("run needs --old, --new, --old-source and --out")
    try:
        if args.action == "find":
            find()
            return 0
        return run(args)
    except (smoke.SmokeFailure, sign_mock.Failed, play.RouteError, OSError,
            KeyError, ValueError, StopIteration,
            subprocess.TimeoutExpired) as error:  # fmt: skip
        # A claim of success after any of these would be false.
        what = "REHEARSAL: upgrade check" if args.rehearsal else "upgrade check"
        print(f"FAILED: {what}: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
