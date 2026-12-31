#!/usr/bin/env python3
"""Plays a case in a release APK on a running emulator, to the full
ending, by what is on the screen.

Usage: emulator_play.py --apk APK --out DIR [--serial emulator-PORT]
                        [--flavor mock|bazaar|myket]
                        [--case DIR] [--timeout SECONDS]
       emulator_play.py --dry-run [--case DIR]

--flavor names the APK's flavor (default mock), which gives the package id.

It changes device settings and uninstalls the app, saved game included, so it
only runs on an emulator named by --serial or ANDROID_SERIAL and verified.

The route (replies and puzzle answers) is worked out from the case package's
case.json and locale file, so no case text is copied here. --dry-run prints it
without a device. On the way it answers a code wrong and then right with the
keyboard, takes a hint, opens a piece of evidence and its picture, and closes
and reopens the app in the middle of a chat and with a puzzle open. It reads the
introduction before the case and finds a total on the report card at the ending.
It fails if any of these did not happen.
"""

import argparse
import json
import pathlib
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

import emulator_smoke as smoke

ROOT = pathlib.Path(__file__).resolve().parent.parent
DEFAULT_CASE = ROOT / "scenarios/nilan-folio"
DEFAULT_TIMEOUT = 600

# Labels from app/lib/ui/strings.dart (checked by test_emulator_play.py).
LABELS = {
    "startCase": "شروع پرونده",
    "continueCase": "ادامهٔ پرونده",
    "navMessages": "پیام‌ها",
    "navEvidence": "مدارک",
    "waitingForYou": "منتظر شما",
    "open": "رفتن",
    "newMessages": "پیام‌های تازه",
    "nextMessage": "پیام بعدی",
    "chooseReply": "پاسخ خود را انتخاب کنید",
    "answerCall": "پاسخ دادن",
    "endCall": "پایان تماس",
    "openPuzzle": "دیدن معما",
    "puzzleTitle": "معما",
    "submit": "ثبت پاسخ",
    "wrongAnswer": "درست نبود. دوباره تلاش کنید.",
    "solved": "پاسخ درست بود",
    "reportFiled": "گزارش ثبت شد",
    "backToChat": "بازگشت به گفت‌وگو",
    "fileReport": "ثبت نهایی",
    "enlarge": "بزرگ‌نمایی تصویر",
    "zoomIn": "بزرگ‌تر",
    "imageUnavailable": "تصویر هنوز آماده نیست",
    "seeEnding": "دیدن پایان",
    "caseEnded": "پرونده به پایان رسید",
    "introFirstTitle": "شما کارآگاه این پرونده‌اید",
    "introNext": "بعدی",
    "introStart": "شروع تحقیق",
    "reportOldVersion": "این دور در نسخهٔ قبلی بازی شروع شده بود، پس کارنامه ندارد. اگر دوباره شروع کنید، در پایان نمره می‌گیرید.",
}
# Labels with a number or a name in them, as the app builds them.
SHOW_HINT = "دیدن راهنمایی {number} از {total}"
MOVE_UP = "بالا بردن «{item}»"
# The total on the report card.
TOTAL = re.compile("[۰-۹]{1,3} از ۱۰۰")

# A story that goes on longer than this has a loop.
MAX_STEPS = 1000
# How long one screen may stay as it is while something else is expected.
STALL_SECONDS = 45
ISOLATES = dict.fromkeys(range(0x2066, 0x206A))


class RouteError(Exception):
    pass


def persian(text):
    return text.translate({0x30 + i: 0x06F0 + i for i in range(10)})


def clean(text):
    """A screen or case text as compared: without direction marks."""
    return text.translate(ISOLATES).strip()


# ----------------------------------------------------------------------- route


@dataclass
class Step:
    """One thing the player does: kind is 'choice', 'call' or 'puzzle'."""

    kind: str
    node: str
    # The thread of a choice.
    thread: str = ""
    # choice: the reply. call: the transcript's first line.
    text: str = ""
    puzzle: dict = field(default_factory=dict)
    # choice: every message the thread holds when the choice is offered.
    history: list = field(default_factory=list)
    # Pictured evidence collected so far, as titles.
    pictured: list = field(default_factory=list)
    # choice: all evidence collected so far, pictured or not, as titles.
    collected: list = field(default_factory=list)


@dataclass
class Route:
    steps: list
    ending: dict
    texts: dict
    # The indexes of the steps after which the app is closed and reopened.
    chat_restart: int
    puzzle_restart: int
    evidence_titles: dict

    def text(self, key):
        return clean(self.texts[key])


def load_case(case_dir):
    case = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
    locale = case["case"]["default_locale"]
    path = case_dir / "locales" / f"{locale}.json"
    return case, json.loads(path.read_text(encoding="utf-8"))


def plan_route(case, texts):
    """Walks the case the way the engine does and returns the route to the full
    ending. Replies: the one that raises a flag most, else the first on offer.
    Puzzles: the right answer. Raises RouteError if that does not lead there, or
    lacks something the playthrough has to check."""
    nodes = {n["id"]: n for n in case["nodes"]}
    puzzles = {p["id"]: p for p in case["puzzles"]}
    evidence_of = {e["id"]: e for e in case["evidence"]}
    kinds = {a["id"]: a for a in case.get("assets", [])}
    flags = {f["id"]: f["initial"] for f in case.get("flags", [])}
    evidence, visited, used, solved = [], set(), set(), set()
    threads = {}
    steps = []

    def text(key):
        if key not in texts:
            raise RouteError(f"the locale file has no text '{key}'")
        return clean(texts[key])

    def holds(when):
        if "all" in when:
            return all(map(holds, when["all"]))
        if "any" in when:
            return any(map(holds, when["any"]))
        if "not" in when:
            return not holds(when["not"])
        if "has_evidence" in when:
            return when["has_evidence"] in evidence
        if "visited" in when:
            return when["visited"] in visited
        if "puzzle_solved" in when:
            return when["puzzle_solved"] in solved
        value, target = flags[when["flag"]], when["value"]
        return {"eq": value == target, "gte": value >= target, "lte": value <= target}[
            when["op"]
        ]

    def apply(effects):
        for effect in effects:
            if "add_evidence" in effect:
                if effect["add_evidence"] not in evidence:
                    evidence.append(effect["add_evidence"])
            elif "set_flag" in effect:
                flags[effect["set_flag"]] = effect["value"]
            elif "add_to_flag" in effect:
                flags[effect["add_to_flag"]] += effect["by"]

    def pictured():
        found = []
        for ident in evidence:
            asset = kinds.get(evidence_of[ident].get("asset"))
            if asset and asset["kind"] == "image" and asset["status"] == "final":
                found.append(text(evidence_of[ident]["title_key"]))
        return found

    node_id = case["case"]["start_node"]
    ending = None
    for _ in range(MAX_STEPS):
        if node_id not in nodes:
            raise RouteError(f"no node '{node_id}'")
        node = nodes[node_id]
        kind = node["type"]
        visited.add(node_id)
        apply(node.get("effects", []))
        if kind == "message":
            threads.setdefault(node["thread"], []).append(text(node["text_key"]))
            node_id = node["next"]
        elif kind == "call":
            lines = text(node["transcript_key"]).split("\n")
            steps.append(Step("call", node_id, text=clean(lines[0])))
            node_id = node["next"]
        elif kind == "branch":
            node_id = next(
                (c["next"] for c in node["cases"] if holds(c["when"])), node["else"]
            )
        elif kind == "choice":
            offered = [
                o
                for o in node["options"]
                if f"{node_id}/{o['id']}" not in used
                and ("when" not in o or holds(o["when"]))
            ]
            if not offered:
                raise RouteError(f"choice '{node_id}' offers nothing")
            option = max(
                offered,
                key=lambda o: sum(e.get("by", 0) for e in o.get("effects", [])),
            )
            history = threads.setdefault(node["thread"], [])
            steps.append(
                Step(
                    "choice",
                    node_id,
                    thread=node["thread"],
                    text=text(option["text_key"]),
                    history=list(history),
                    pictured=pictured(),
                    collected=[text(evidence_of[i]["title_key"]) for i in evidence],
                )
            )
            history.append(text(option["text_key"]))
            if option.get("once"):
                used.add(f"{node_id}/{option['id']}")
            apply(option.get("effects", []))
            node_id = option["next"]
        elif kind == "puzzle":
            puzzle = puzzles[node["puzzle"]]
            steps.append(Step("puzzle", node_id, puzzle=puzzle, pictured=pictured()))
            solved.add(puzzle["id"])
            apply(puzzle.get("on_solve", []))
            if puzzle["type"] == "accusation":
                right = {f["id"] for f in puzzle["fields"]}
                node_id = next(
                    o["next"]
                    for o in puzzle["outcomes"]
                    if set(o["requires_correct"]) <= right
                )
            else:
                node_id = node["next"]
        elif kind == "ending":
            ending = next(e for e in case["endings"] if e["id"] == node["ending"])
            break
        else:
            raise RouteError(f"unknown node type '{kind}'")
    if ending is None:
        raise RouteError(f"no ending after {MAX_STEPS} nodes")
    if ending["kind"] != "full":
        raise RouteError(f"the route reaches '{ending['id']}', not the full ending")

    unplayed = set(puzzles) - solved
    if unplayed:
        raise RouteError(f"the route never opens: {sorted(unplayed)}")
    choices = [i for i, s in enumerate(steps) if s.kind == "choice"]
    chat_restart = next((i for i in choices[1:] if steps[i].pictured), None)
    if chat_restart is None:
        raise RouteError("no later reply with a pictured evidence collected")
    codes = [
        i
        for i, s in enumerate(steps)
        if s.kind == "puzzle" and s.puzzle["type"] == "code"
    ]
    if not codes:
        raise RouteError("no code puzzle on the route")
    for i in codes:
        answer = steps[i].puzzle["solutions"][0]
        # `adb shell input text` types these as they are.
        if not re.fullmatch(r"[0-9A-Za-z]+", answer):
            raise RouteError(f"the code of '{steps[i].node}' cannot be typed")
    if not steps[codes[0]].puzzle.get("hints"):
        raise RouteError("the first code puzzle has no hint")
    titles = {e["id"]: text(e["title_key"]) for e in case["evidence"]}
    return Route(steps, ending, texts, chat_restart, codes[0], titles)


def wrong_code(solution):
    wrong = "0" * len(solution)
    return wrong if wrong != solution else "1" * len(solution)


def describe(route):
    out = []
    for i, step in enumerate(route.steps):
        note = ""
        if i == route.chat_restart:
            note = "  [close and reopen the app, look at the evidence]"
        if i == route.puzzle_restart:
            note = "  [wrong code, hint, close and reopen the app]"
        what = step.puzzle["id"] if step.kind == "puzzle" else step.text[:40]
        out.append(f"{i + 1:3} {step.kind:6} {step.node:8} {what}{note}")
    out.append(f"ending: {route.ending['id']}")
    return "\n".join(out)


# ---------------------------------------------------------------------- screen


@dataclass(eq=False)
class Node:
    text: str
    bounds: tuple
    clickable: bool
    checkable: bool
    enabled: bool
    cls: str
    scrollable: bool
    scroller: "Node | None"
    focused: bool = False

    @property
    def center(self):
        left, top, right, bottom = self.bounds
        return (left + right) // 2, (top + bottom) // 2

    @property
    def lines(self):
        return [clean(line) for line in self.text.split("\n")]

    @property
    def reachable(self):
        """Its middle is not scrolled out from under the list's edge."""
        if self.scroller is None:
            return True
        x, y = self.center
        left, top, right, bottom = self.scroller.bounds
        return left <= x <= right and top <= y <= bottom


class Screen:
    def __init__(self, xml):
        self.xml = xml
        self.nodes = []
        try:
            root = ET.fromstring(xml)
        except ET.ParseError:
            return
        self._walk(root, None)

    def _walk(self, element, scroller):
        for child in element:
            numbers = [int(n) for n in re.findall(r"-?\d+", child.get("bounds", ""))]
            if len(numbers) != 4:
                continue
            # A field's value is its text; everything else is a description.
            content = child.get("content-desc") or child.get("text") or ""
            node = Node(
                clean(content),
                tuple(numbers),
                child.get("clickable") == "true",
                child.get("checkable") == "true",
                child.get("enabled") != "false",
                child.get("class", ""),
                child.get("scrollable") == "true",
                scroller,
                child.get("focused") == "true",
            )
            self.nodes.append(node)
            self._walk(child, node if node.scrollable else scroller)

    def line(self, label, **wanted):
        """The first node with this exact line. wanted: clickable, checkable."""
        for node in self.nodes:
            if label in node.lines and all(
                getattr(node, name) == value for name, value in wanted.items()
            ):
                return node
        return None

    def button(self, label):
        return self.line(label, clickable=True, enabled=True)

    def holds(self, text):
        return any(text in clean(node.text) for node in self.nodes)

    def field(self):
        return next((n for n in self.nodes if n.cls.endswith("EditText")), None)

    def scrollables(self):
        return [n for n in self.nodes if n.scrollable]

    def texts(self):
        return [n.text for n in self.nodes if n.text]

    def signature(self):
        return tuple((n.text, n.bounds) for n in self.nodes)


def describe_screen(screen):
    texts = [t.replace("\n", " / ")[:160] for t in screen.texts()]
    return "\n".join(f"  | {t}" for t in texts[-40:]) or "  | (no texts)"


# ---------------------------------------------------------------------- driver


class Player:
    def __init__(self, phone, route, deadline):
        self.phone = phone
        self.route = route
        self.deadline = deadline
        self.screen = Screen("")
        # Nothing was done since the last dump, so it need not be taken again.
        self.fresh = False
        self.done = set()
        self.intro_read = False
        # Faults that do not stop the playthrough; they fail it at the end.
        self.defects = []
        self.step = "start"
        self.shots = 0
        # The report card's total, once it has been read.
        self.total = None

    # ------------------------------------------------------------------ device

    def fail(self, message):
        raise smoke.SmokeFailure(
            f"at {self.step}: {message}\nlast screen:\n{describe_screen(self.screen)}"
        )

    def look(self, again=False):
        """The screen now. A dump takes seconds on an emulator, so the last one
        is used as long as nothing was tapped or typed, unless again is set."""
        if self.fresh and not again:
            return self.screen
        if time.monotonic() > self.deadline:
            self.fail("the playthrough ran out of time")
        self.phone.check_alive()
        for _ in range(3):
            self.screen = Screen(self.phone.dump())
            # uiautomator now and then writes nothing on a busy emulator.
            if self.screen.nodes:
                break
            time.sleep(1)
        # A slow emulator can show "... isn't responding" over the app.
        if self.screen.holds("isn't responding"):
            wait = self.screen.line("Wait")
            if wait:
                self.tap(wait)
                self.screen = Screen(self.phone.dump())
        self.fresh = True
        return self.screen

    def act(self, *command):
        """Every command that can change the screen goes through here."""
        self.fresh = False
        return smoke.shell(*command)

    def tap(self, node):
        self.fresh = False
        self.phone.tap(node.center)

    def key(self, *codes):
        self.act("input", "keyevent", *map(str, codes))

    def back(self):
        self.key(4)

    def shot(self, name):
        self.shots += 1
        self.phone.screenshot(f"play-{self.shots:02}-{name}.png")

    def swipe(self, area, down, milliseconds=600):
        """Moves the view down the content (down=True) or back up, within area."""
        left, top, right, bottom = area.bounds
        x = (left + right) // 2
        height = bottom - top
        low, high = top + height * 4 // 5, top + height // 5
        start, end = (low, high) if down else (high, low)
        # Slow by default, so that the list is not flung past what is looked for.
        self.act(
            "input", "swipe", str(x), str(start), str(x), str(end), str(milliseconds)
        )

    # ------------------------------------------------------------------- waits

    def wait(self, what, found, timeout=STALL_SECONDS):
        """The first truthy found(screen)."""
        end = time.monotonic() + timeout
        screen = self.look()
        while True:
            result = found(screen)
            if result:
                return result
            if time.monotonic() > end:
                self.fail(f"{what} did not appear in {timeout} s")
            time.sleep(1)
            screen = self.look(again=True)

    def scroll_to(self, what, found, lowest=False):
        """Like wait, scrolling down and then up until found(screen) is a node
        that can be tapped. The largest list is scrolled, or the lowest one."""
        down, turns, moves = True, 0, 0
        end = time.monotonic() + STALL_SECONDS
        previous = None
        again = False
        while True:
            node = found(self.look(again))
            again = True
            if node and node.reachable:
                return node
            areas = self.screen.scrollables()
            if areas:
                if lowest:
                    area = max(areas, key=lambda n: n.bounds[1])
                else:
                    area = max(areas, key=lambda n: n.bounds[3] - n.bounds[1])
                signature = self.screen.signature()
                if signature == previous or moves >= 30:
                    down, turns, moves = not down, turns + 1, 0
                previous = signature
                if turns < 3:
                    self.swipe(area, down)
                    moves += 1
                    continue
            if time.monotonic() > end:
                self.fail(f"{what} is not on the screen, also after scrolling")
            time.sleep(1)

    def press(self, what, label, lowest=False):
        self.tap(self.scroll_to(what, lambda s: s.button(label), lowest))

    def go(self, what, found):
        """Follows the story until found(screen): opens the case and the chat it
        goes on in, and otherwise waits while messages arrive."""
        previous, since = None, time.monotonic()
        screen = self.look()
        while True:
            result = found(screen)
            if result:
                return result
            # A build with an introduction shows it before a new case.
            if not self.intro_read and screen.line(LABELS["introFirstTitle"]):
                self.intro_read = True
                self.shot("intro")
            move = None
            for label in (
                "introNext",
                "introStart",
                "startCase",
                "continueCase",
                "open",
                "backToChat",
                "newMessages",
                "nextMessage",
                "seeEnding",
            ):
                move = move or screen.button(LABELS[label])
            waiting = screen.line(LABELS["waitingForYou"], clickable=True)
            move = move or waiting
            if move and move.reachable:
                if self.intro_read and LABELS["introStart"] in move.lines:
                    self.done.add("intro")
                self.tap(move)
            signature = screen.signature()
            if signature != previous:
                previous, since = signature, time.monotonic()
            elif time.monotonic() - since > STALL_SECONDS:
                self.fail(f"waiting for {what}, but the screen does not change")
            time.sleep(0.5)
            screen = self.look(again=True)

    # --------------------------------------------------------------------- app

    def launch(self):
        self.phone.new_launch()
        self.fresh = False
        smoke.start_app(self.phone, f"at {self.step}: launch")
        print(f"PLAY| start: {smoke.marks_text(self.phone.attempt.marks)}", flush=True)

    def restart(self):
        """Closes the app for good, opens it and the case again."""
        # The last action's save is written in the background.
        time.sleep(2)
        self.fresh = False
        self.phone.force_stop()
        self.launch()
        self.press("the button to continue the case", LABELS["continueCase"])
        self.wait("the case screen", lambda s: s.line(LABELS["navEvidence"]))

    # ------------------------------------------------------------------- steps

    def play(self):
        self.launch()
        self.wait(
            "the home screen",
            lambda s: s.button(LABELS["startCase"]) or s.scrollables(),
            timeout=120,
        )
        self.shot("home")
        self.play_steps(0, len(self.route.steps))
        self.step = "the ending"
        self.ending()
        self.check_complete()

    def play_steps(self, start, stop, restarts=True):
        """Plays route.steps[start:stop] from where the app is now. restarts
        says whether to close and reopen the app at the route's two places."""
        for index, step in enumerate(self.route.steps[start:stop], start):
            self.step = f"step {index + 1} ({step.kind} {step.node})"
            print(f"PLAY| {self.step}", flush=True)
            if step.kind == "call":
                self.call(step)
            elif step.kind == "choice":
                self.choice(step, restarts and index == self.route.chat_restart)
            else:
                self.puzzle(step, restarts and index == self.route.puzzle_restart)

    def call(self, step):
        button = self.go("a call", lambda s: s.button(LABELS["answerCall"]))
        self.tap(button)
        self.wait("the call's transcript", lambda s: s.holds(step.text))
        self.shot("call")
        self.press("the button to end the call", LABELS["endCall"])

    def offered(self, step):
        """The reply buttons are up; scrolls among them to the wanted one."""
        self.go(
            "the replies",
            lambda s: s.line(LABELS["chooseReply"]) or s.button(step.text),
        )
        return self.scroll_to(
            f"the reply '{step.text}'", lambda s: s.button(step.text), lowest=True
        )

    def choice(self, step, restart):
        button = self.offered(step)
        if restart:
            self.restart_in_chat(step)
            button = self.offered(step)
        self.tap(button)
        # The reply becomes a message and the buttons go.
        self.wait(
            "the reply to be taken",
            lambda s: not (s.button(step.text) and s.line(LABELS["chooseReply"])),
        )

    def chat_list(self):
        """The messages' list: the highest one, the replies are below it."""
        areas = self.screen.scrollables()
        return min(areas, key=lambda n: n.bounds[1]) if areas else None

    def leave_the_end(self):
        """Scrolls up from the newest message as a finger would. If only a fast
        flick moves the chat, that is a defect of the app; the flick is then
        used so that the rest can still be checked."""
        before = self.look().signature()
        area = self.chat_list()
        if area is None:
            return
        self.swipe(area, False)
        if self.look().signature() != before:
            return
        self.swipe(area, False, milliseconds=80)
        if self.look().signature() != before:
            defect = (
                "a normal swipe does not scroll a chat up from its newest "
                "message, only a fast flick does"
            )
            if defect not in self.defects:
                print(f"PLAY| DEFECT: {defect}", flush=True)
                self.defects.append(defect)
                self.shot("chat-will-not-scroll")

    def read_through(self, what, list_of):
        """The screens seen while scrolling the list list_of() to its top and
        then to its end. An end is where two swipes in a row change nothing."""
        screens = []
        for down in (False, True):
            previous, still = None, 0
            for _ in range(30):
                screens.append(self.look())
                area = list_of()
                signature = self.screen.signature()
                still = still + 1 if signature == previous else 0
                if area is None or still == 2:
                    break
                previous = signature
                self.swipe(area, down)
            else:
                self.fail(f"{what} never stops scrolling")
        return screens

    def transcript(self):
        """Every text of the open chat, from its top to its end."""
        seen = {clean(t) for t in self.look().texts()}
        self.leave_the_end()
        for screen in self.read_through("the chat", self.chat_list):
            seen.update(clean(t) for t in screen.texts())
        return seen

    def check_history(self, step, when):
        seen = self.transcript()
        missing = [m for m in step.history if not any(m in text for text in seen)]
        if missing:
            self.fail(
                f"{len(missing)} of {len(step.history)} messages are missing from "
                f"the chat {when}, the first: {missing[0]}"
            )
        return seen

    def restart_in_chat(self, step):
        self.check_history(step, "before closing the app")
        self.shot("chat-before-restart")
        self.restart()
        self.look_at_evidence(step)
        self.press("the messages tab", LABELS["navMessages"])
        # The row of the thread the story waits in.
        self.tap(
            self.wait(
                "the waiting chat",
                lambda s: s.line(LABELS["waitingForYou"], clickable=True),
            )
        )
        self.check_history(step, "after reopening the app")
        self.shot("chat-after-restart")
        self.done.add("restart in a chat")

    def look_at_evidence(self, step):
        """From the case screen: one piece and its picture, then back."""
        title = step.pictured[0]
        self.press("the evidence tab", LABELS["navEvidence"])
        self.shot("evidence-list")
        self.press(f"the evidence '{title}'", title)
        enlarge = self.scroll_to(
            "the button to enlarge the picture",
            lambda s: s.button(LABELS["enlarge"]),
        )
        if self.screen.holds(LABELS["imageUnavailable"]):
            self.fail("the picture is a placeholder")
        self.shot("evidence")
        self.done.add("evidence")
        self.tap(enlarge)
        zoom = self.wait("the picture", lambda s: s.button(LABELS["zoomIn"]))
        if self.screen.holds(LABELS["imageUnavailable"]):
            self.fail("the picture did not load")
        self.shot("picture")
        self.tap(zoom)
        time.sleep(1)
        self.shot("picture-zoomed")
        self.done.add("picture")
        self.back()
        self.wait("the evidence", lambda s: s.button(LABELS["enlarge"]))
        self.back()
        self.wait("the evidence list", lambda s: s.line(LABELS["navEvidence"]))

    # ----------------------------------------------------------------- puzzles

    def open_puzzle(self, puzzle):
        def there(screen):
            if screen.line(LABELS["puzzleTitle"]):
                return True
            button = screen.button(LABELS["openPuzzle"])
            if button:
                self.tap(button)
            return False

        self.go(f"the puzzle {puzzle['id']}", there)
        prompt = self.route.text(puzzle["prompt_key"])
        self.scroll_to(
            "the puzzle's question",
            lambda s: next((n for n in s.nodes if prompt in clean(n.text)), None),
        )

    def submit(self):
        self.press("the button to submit", LABELS["submit"])

    def solved(self, puzzle, label="solved"):
        self.wait(f"'{LABELS[label]}'", lambda s: s.line(LABELS[label]))
        self.shot(puzzle["id"])
        self.done.add(puzzle["id"])
        self.press("the way back to the chat", LABELS["backToChat"])

    def puzzle(self, step, restart):
        puzzle = step.puzzle
        self.open_puzzle(puzzle)
        kind = puzzle["type"]
        if kind == "code":
            if restart:
                self.code_with_restart(puzzle)
            self.type_code(puzzle["solutions"][0])
            self.submit()
            self.solved(puzzle)
        elif kind == "order":
            self.order(puzzle)
            self.submit()
            self.solved(puzzle)
        elif kind == "contradiction":
            title = self.route.evidence_titles[puzzle["solution"]]
            self.press(f"the evidence '{title}'", title)
            self.submit()
            self.solved(puzzle)
        elif kind == "image_compare":
            region = next(
                r for r in puzzle["regions"] if r["id"] == puzzle["solution"]
            )
            self.choose(self.route.text(region["label_key"]))
            self.submit()
            self.solved(puzzle)
        else:
            for part in puzzle["fields"]:
                option = next(
                    o for o in part["options"] if o["id"] == part["solution"]
                )
                self.choose(self.route.text(option["label_key"]))
            self.submit()
            file = self.wait(
                "the report to confirm",
                lambda s: s.button(LABELS["fileReport"]),
            )
            self.shot("report-dialog")
            self.tap(file)
            self.solved(puzzle, "reportFiled")

    def choose(self, label):
        """One of the answers with a radio mark."""
        self.tap(
            self.scroll_to(
                f"the answer '{label}'", lambda s: s.line(label, checkable=True)
            )
        )

    def order(self, puzzle):
        labels = {
            i["id"]: self.route.text(i["label_key"]) for i in puzzle["items"]
        }
        order = [i["id"] for i in puzzle["items"]]
        for place, ident in enumerate(puzzle["solution"]):
            while order.index(ident) > place:
                self.press(
                    f"the button to move '{labels[ident]}' up",
                    MOVE_UP.format(item=labels[ident]),
                )
                at = order.index(ident)
                order[at - 1], order[at] = order[at], order[at - 1]
                time.sleep(0.5)

    def type_code(self, code):
        """Replaces what the field holds, with the keyboard."""
        entry = self.scroll_to("the code field", lambda s: s.field())
        self.tap(entry)
        time.sleep(1)
        # To the end, then delete more than was there.
        self.key(123, *[67] * (len(entry.text) + 4))
        self.act("input", "text", code)
        shown = persian(code)

        def typed(screen):
            current = screen.field()
            return current if current and current.text == shown else None

        self.wait(f"the field showing '{shown}'", typed)
        self.shot("code-keyboard")
        if "mInputShown=true" in smoke.shell_read("dumpsys", "input_method"):
            self.back()
            time.sleep(1)
        # Back with no keyboard up leaves the puzzle; the answer is still there.
        if not self.look().line(LABELS["puzzleTitle"]):
            self.press("the puzzle again", LABELS["openPuzzle"])

    def code_with_restart(self, puzzle):
        wrong = wrong_code(puzzle["solutions"][0])
        self.type_code(wrong)
        self.submit()
        self.scroll_to(
            "the note that the answer is wrong",
            lambda s: s.line(LABELS["wrongAnswer"]),
        )
        self.shot("wrong-answer")
        self.done.add("wrong answer")

        total = len(puzzle["hints"])
        self.press(
            "the hint button",
            persian(SHOW_HINT.format(number=1, total=total)),
        )
        hint = self.route.text(puzzle["hints"][0])
        self.show_hint(hint, "after asking for it")
        self.shot("hint")
        self.done.add("hint")

        self.restart()
        self.open_puzzle(puzzle)
        self.show_hint(hint, "after reopening the app")
        self.shot("puzzle-after-restart")
        self.done.add("restart in a puzzle")

    def show_hint(self, hint, when):
        self.scroll_to(
            f"the hint {when}",
            lambda s: next((n for n in s.nodes if hint in clean(n.text)), None),
        )

    # ------------------------------------------------------------------ ending

    def ending(self, may_lack_score=False):
        """may_lack_score: the game may have begun on an older version, which
        the card says instead of giving a total."""
        title = self.route.text(self.route.ending["title_key"])

        def card(screen):
            return screen.line(LABELS["caseEnded"]) and screen.holds(title)

        # From the chat of the last message, go() presses "see the ending".
        self.go(
            "the ending card",
            lambda s: card(s) and not s.button(LABELS["seeEnding"]),
        )
        for line in self.route.text(self.route.ending["text_key"]).split("\n"):
            line = clean(line)
            if line:
                self.scroll_to(
                    "the ending's text",
                    lambda s: next(
                        (n for n in s.nodes if line in clean(n.text)), None
                    ),
                )
        self.shot("ending")
        self.done.add("ending")
        self.report_card(may_lack_score)

    def report_card(self, may_lack_score):
        def found(screen):
            for node in screen.nodes:
                if any(map(TOTAL.fullmatch, node.lines)):
                    return node
            if may_lack_score:
                return screen.line(LABELS["reportOldVersion"])
            return None

        node = self.scroll_to("the report card's total", found)
        self.shot("report-card")
        total = next(filter(TOTAL.fullmatch, node.lines), None)
        if total:
            self.total = int(total.split()[0])
            self.done.add("report card")

    def required(self):
        return {
            "wrong answer",
            "hint",
            "evidence",
            "picture",
            "restart in a chat",
            "restart in a puzzle",
            "ending",
            "intro",
            "report card",
        } | {s.puzzle["id"] for s in self.route.steps if s.kind == "puzzle"}

    def check_complete(self):
        missing = self.required() - self.done
        if missing:
            self.fail(f"not done: {sorted(missing)}")


def prepare(apk):
    for name in ("window_animation", "transition_animation", "animator_duration"):
        smoke.shell("settings", "put", "global", f"{name}_scale", "0")
    smoke.shell("svc", "power", "stayon", "true")
    smoke.shell("input", "keyevent", "82")
    # A save from an earlier run would start the case in the middle.
    smoke.adb("uninstall", smoke.PACKAGE, timeout=120, check=False)
    installed = smoke.adb("install", "-r", apk, timeout=300).decode(errors="replace")
    if "Success" not in installed:
        raise smoke.SmokeFailure(f"install failed: {installed}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apk")
    parser.add_argument("--out", type=pathlib.Path)
    parser.add_argument("--case", type=pathlib.Path, default=DEFAULT_CASE)
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--serial", help="emulator-PORT, default: ANDROID_SERIAL")
    parser.add_argument("--flavor", choices=tuple(smoke.PACKAGES), default="mock")
    args = parser.parse_args()
    smoke.use_flavor(args.flavor)
    try:
        route = plan_route(*load_case(args.case))
    except (RouteError, KeyError, OSError, ValueError, StopIteration) as error:
        print(f"FAILED: no route through {args.case}: {error!r}", file=sys.stderr)
        return 1
    if args.dry_run:
        print(describe(route))
        return 0
    if not args.apk or not args.out:
        parser.error("--apk and --out are needed without --dry-run")
    try:
        smoke.use_emulator(args.serial)
    except smoke.NotVerified as stopped:
        print(f"FAILED: {stopped}", file=sys.stderr)
        return 1

    args.out.mkdir(parents=True, exist_ok=True)
    phone = smoke.Phone(args.out)
    problems = []
    logcat = None
    started = time.monotonic()
    player = Player(phone, route, started + args.timeout)
    try:
        phone.wait_for_boot()
        smoke.adb("logcat", "-c", check=False)
        with phone.log.open("wb") as log:
            logcat = subprocess.Popen(smoke.command("logcat", "-v", "threadtime"), stdout=log)
        prepare(args.apk)
        started = time.monotonic()
        player.deadline = started + args.timeout
        player.play()
    except smoke.SmokeFailure as failure:
        problems.append(str(failure))
        phone.screenshot("play-failure.png")
        (args.out / "play-failure-ui.xml").write_text(phone.ui, encoding="utf-8")
    finally:
        if logcat:
            time.sleep(2)
            logcat.terminate()
            logcat.wait(timeout=30)

    problems += player.defects
    crashes = smoke.crash_lines(phone.read_log(), phone.pids)
    if crashes:
        problems.append(
            "crash or Flutter error in the log:\n" + "\n".join(crashes[:40])
        )
    if problems:
        print(smoke.diagnostics(phone), file=sys.stderr)
    for problem in problems:
        print(f"FAILED: {problem}", file=sys.stderr)
    seconds = round(time.monotonic() - started)
    print(
        f"PLAY| result: {'FAILED' if problems else 'PASS'} in {seconds} s, "
        f"{len(player.done & player.required())}/{len(player.required())} checks: "
        f"{', '.join(sorted(player.done)) or 'none'}"
    )
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
