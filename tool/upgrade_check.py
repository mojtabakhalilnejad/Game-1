#!/usr/bin/env python3
"""Does a new signed mock APK update the earlier one without losing the game?
(docs/mock-signing.md)

Usage: upgrade_check.py find
       upgrade_check.py run --old APK --new APK --old-source DIR --out DIR
                            [--serial emulator-PORT] [--rehearsal]

find asks GitHub (gh api, with GH_TOKEN) for the newest signed artifact of an
earlier successful run of the android workflow on main of this repository,
started by a push or by hand (workflow_dispatch), and writes found, run_id,
name and sha to GITHUB_OUTPUT.

run changes the device (root, uninstall, install, input), so it only runs on an
emulator named by --serial or ANDROID_SERIAL and verified. It installs the old
APK, plays case 1 to the middle, installs the new one over it with
`adb install -r`, checks that the game is still there and plays it to the end.
--old-source is a checkout of the old build's commit (scenarios and
app/lib/ui/strings.dart). MOCK_CERT_SHA256 is the expected certificate.

The new build's ending must show a report card with a total if the case and the
engine version are the same in both. Otherwise, or if --old-source does not hold
the engine's version, the card may say that the game began on an older one.

"NOT CHECKED" is not a pass: it means there was nothing to upgrade from.

--rehearsal is for the CI job where both APKs are of one commit, signed with a
key that job made. Every message says REHEARSAL, and a different signer is a
failure, not "NOT CHECKED".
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


class Failed(smoke.SmokeFailure):
    pass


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
    said = smoke.shell("dumpsys", "package", smoke.PACKAGE)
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
    lines = smoke.shell("pm", "path", smoke.PACKAGE).splitlines()
    match = len(lines) == 1 and re.fullmatch(r"package:(/\S+/base\.apk)", lines[0])
    if not match:
        raise Failed(f"pm path answered {lines}")
    pulled = out / "installed.apk"
    pulled.unlink(missing_ok=True)
    try:
        smoke.adb("pull", match[1], str(pulled), timeout=300)
        return sign_mock.signer(pulled)[0]
    finally:
        pulled.unlink(missing_ok=True)


def saved_files():
    """{path: SHA-256} of the saves, and the inode of the data folder (root)."""
    paths = smoke.shell("find", SAVES, "-type", "f").splitlines()
    if not paths or not all(re.fullmatch(rf"{SAVES}/[\w./-]+", p) for p in paths):
        raise Failed(f"no saved game under {SAVES}: {paths[:5]}")
    files = {
        path: hashlib.sha256(smoke.adb("exec-out", "cat", path)).hexdigest()
        for path in sorted(paths)
    }
    inode = smoke.shell("ls", "-d", "-i", DATA).split()
    if not inode or not inode[0].isdecimal():
        raise Failed(f"no inode of {DATA}: {inode}")
    return {"files": files, "inode": inode[0]}


def install(apk, *options):
    said = smoke.adb("install", *options, str(apk), timeout=300)
    if "Success" not in said.decode(errors="replace"):
        raise Failed(f"install failed: {said.decode(errors='replace')}")


def become_root():
    smoke.adb("root")
    time.sleep(5)  # adbd restarts; do not talk to the one that is leaving.
    smoke.adb("wait-for-device", timeout=60)
    if smoke.shell("id", "-u") != "0":
        raise Failed("no root shell, the saves cannot be compared")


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


def check_upgrade(
    phone, old, new, old_route, old_names, new_route, out, rehearsal=False,
    kept_route=None, may_lack_score=False,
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

    player = play.Player(phone, new_route, time.monotonic() + PHASE_TIMEOUT)
    reopen(player, new_step)
    look_at_state(player, new_step, "after the update", added=added)
    player.play_steps(resume, len(new_route.steps), restarts=False)
    player.step = "the ending"
    player.ending(may_lack_score)
    needed = {s.puzzle["id"] for s in new_route.steps[resume:] if s.kind == "puzzle"}
    if not needed | {"ending"} <= player.done:
        player.fail(f"not done: {sorted((needed | {'ending'}) - player.done)}")
    changed = old_step.history != kept.history
    note(
        f"{'the steps passed' if rehearsal else 'PASS'}, versionCode "
        f"{before['code']} to {after['code']}, same signer, saves unchanged, "
        f"continued at {old_step.node} and reached the ending, "
        f"{sum(map(len, added))} added items checked for absence"
        + (" (the case text before that point changed)" if changed else ""),
        rehearsal=rehearsal,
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
    expected = sign_mock.expected_certificate()
    if not compare_builds(args.old, args.new, expected):
        if args.rehearsal:
            raise Failed("the two rehearsal APKs have different signers")
        note(
            "upgrade NOT checked: the earlier build is signed with another key "
            "(a rotated key cannot update it)",
            warning=True,
        )
        return 0

    phone = smoke.Phone(args.out)
    phone.wait_for_boot()
    become_root()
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
        check_upgrade(
            phone, args.old, args.new, old_route, old_names, new_route, args.out,
            args.rehearsal, kept_route,
            not scored_alike(args.old_source, old_case, new_case),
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
    args = parser.parse_args(argv)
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
