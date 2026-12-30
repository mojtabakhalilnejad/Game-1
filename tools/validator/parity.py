#!/usr/bin/env python3
"""Data for comparing the validator with the Dart engine. Deterministic.

Usage: parity.py graph <package>        the states and transitions of one case
       parity.py scenarios <from> <to>  random small packages for those seeds
       parity.py mutations <base.json>  broken copies of a valid case.json

Everything is JSON on stdout. packages/engine/test/parity_*_test.dart compares
it with what the engine does by itself; docs/testing/parity.md has the format.
"""
import copy
import itertools
import json
import random
import re
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import validate

# Enough for every generated package that is kept.
GRAPH_CAP = 20_000


# ---------------------------------------------------------------- export

def graph(case, cap=validate.DEFAULT_CAP, full=True):
    """The validator's play states as the engine sees them.

    The validator also has states on branches and solved puzzles; the engine
    passes through those inside one action, so they are joined up here.
    """
    report, trace = validate.Report(), {}
    validate.explore(case, cap, report, trace=trace, full=full)
    nodes = {n["id"]: n for n in case["nodes"]}
    puzzles = {p["id"]: p for p in case["puzzles"]}
    states, edges, automatic = trace["states"], trace["edges"], trace["automatic"]

    def settle(number, problems):
        """Follows a transition to the state the player rests on."""
        problems, passed = list(problems), 0
        while automatic(states[number]):
            passed += 1
            if passed >= validate.MAX_AUTOMATIC_STEPS:
                return None, problems + ["automaticChainTooLong"]
            (_, number, more), = edges[number]
            problems += more
        node = nodes[states[number][0]]
        if node["type"] == "puzzle":
            puzzle = puzzles[node["puzzle"]]
            if puzzle["id"] in states[number][4]:
                problems.append("accusationAlreadySubmitted")
            elif not set(trace["needs"][puzzle["id"]]) <= states[number][2]:
                problems.append("puzzleEvidenceMissing")
        return number, problems

    def reports(puzzle):
        """Every possible report, by the outcome it leads to."""
        found = {}
        ids = [f["id"] for f in puzzle["fields"]]
        for choice in itertools.product(*[[o["id"] for o in f["options"]]
                                          for f in puzzle["fields"]]):
            right = {f["id"] for f, o in zip(puzzle["fields"], choice) if o == f["solution"]}
            outcome = next(i for i, o in enumerate(puzzle["outcomes"])
                           if set(o["requires_correct"]) <= right)
            found.setdefault(outcome, []).append(
                {"type": "accusation", "answers": dict(zip(ids, choice))})
        return found

    def transitions(number):
        node = nodes[states[number][0]]
        for action, target, problems in edges.get(number, []):
            to, problems = settle(target, problems)
            if isinstance(action, int):  # an accusation outcome
                actions = reports(puzzles[node["puzzle"]])[action]
            else:
                actions = [action]
            for one in actions:
                yield one, to, problems

    # A state is one line: the node, the flags, and each set as a hex bit
    # mask over the ids in declaration order.
    ids = {"nodes": list(nodes), "evidence": [e["id"] for e in case["evidence"]],
           "puzzles": list(puzzles),
           "options": [(n["id"], o["id"]) for n in case["nodes"]
                       for o in n.get("options", [])],
           "threads": [t["id"] for t in case["threads"]]}
    bits = {name: {v: 1 << i for i, v in enumerate(values)} for name, values in ids.items()}

    def public(number):
        node, flags, *sets = states[number]
        masks = [format(sum(bits[name][v] for v in members), "x") for name, members in
                 zip(("evidence", "nodes", "puzzles", "options", "threads"), sets)]
        values = ",".join(str(int(v)) for v in flags)
        return "|".join([node, values, *masks])

    actions = {}

    def numbered(action):
        return actions.setdefault(json.dumps(action, sort_keys=True), len(actions))

    result = {"complete": trace["complete"], "flags": trace["flags"],
              "ceilings": trace["ceilings"],
              "codes": sorted({f["code"] for f in report.findings if f["severity"] == "error"}),
              "validator_states": len(states)}
    if not trace["complete"]:
        return result
    start, problems = settle(0, trace["start_problems"])
    if problems:
        return {**result, "start": {"refused": problems[0]}, "actions": [], "states": [],
                "transitions": [], "endings": [], "dead_ends": [], "softlocks": []}
    numbers, order, out, i = {start: 0}, [start], [], 0
    while i < len(order):
        row = []
        for action, to, problems in transitions(order[i]):
            if problems:
                row.append([numbered(action), problems[0]])
                continue
            if to not in numbers:
                numbers[to] = len(order)
                order.append(to)
            row.append([numbered(action), numbers[to]])
        out.append(row)
        i += 1
    ending = [nodes[states[n][0]].get("ending") for n in order]
    dead = [i for i, row in enumerate(out)
            if ending[i] is None and not any(isinstance(to, int) for _, to in row)]
    # As in the validator: states from which play can neither reach an ending
    # nor stop, so loops that trap the player.
    before = [[] for _ in order]
    for i, row in enumerate(out):
        for _, to in row:
            if isinstance(to, int):
                before[to].append(i)
    alive = validate.closure([i for i, e in enumerate(ending) if e] + dead, before)
    return {**result, "start": {"to": 0}, "actions": [json.loads(a) for a in actions],
            "states": [public(n) for n in order],
            "transitions": out, "endings": sorted({e for e in ending if e}),
            "dead_ends": dead, "softlocks": [i for i in range(len(order)) if i not in alive]}


# ---------------------------------------------------------------- packages

def texts_for(case):
    """A locale table with every key the package uses."""
    table = {}
    for _, key, value in validate.walk(case):
        if key.endswith("_key") and isinstance(value, str):
            table[value] = "x"
        elif key == "hints" and isinstance(value, list):
            table.update({k: "x" for k in value if isinstance(k, str)})
    return table


def verdict(case, root):
    """The validator's error codes for a case.json written into root."""
    (root / "locales").mkdir(exist_ok=True)
    (root / "case.json").write_text(json.dumps(case), encoding="utf-8")
    # Any well named locale the package lists gets a table, so that only the
    # package itself is judged.
    listed = case.get("case") if isinstance(case, dict) else None
    listed = listed.get("locales") if isinstance(listed, dict) else None
    names = {n for n in listed if isinstance(n, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,99}", n)
             } if isinstance(listed, list) else set()
    for name in names | {"fa"}:
        (root / f"locales/{name}.json").write_text(json.dumps(texts_for(case)), encoding="utf-8")
    try:
        report, _ = validate.validate(root, cap=GRAPH_CAP)
    except validate.IOProblem:
        return ["CANNOT_READ"]
    except Exception as error:  # A crash is itself a defect to report.
        return [f"CRASH {type(error).__name__}"]
    return sorted({f["code"] for f in report.findings if f["severity"] == "error"})


# ---------------------------------------------------------------- random cases

def scenario(seed):
    """A small package that is well formed; how it plays is left to chance."""
    r = random.Random(seed)
    hints = ["h.a", "h.b", "h.c"]
    evidence = [f"ev_{i}" for i in range(3)]
    threads = ["th_a", "th_b"]
    labelled = lambda ids: [{"id": i, "label_key": "t.x"} for i in ids]
    nodes = [f"n_{i}" for i in range(r.randint(3, 8))]
    endings = ["end_a", "end_b"]
    everywhere = nodes + ["n_end_a", "n_end_b"]
    puzzles = []
    # Kinds of flag: only growing, only assigned, moved by once options, and
    # one near the edge of the safe range. This keeps the state space finite.
    top = validate.MAX_SAFE_INTEGER
    flags = [{"id": "fl_grow", "initial": 0}, {"id": "fl_set", "initial": False},
             {"id": "fl_once", "initial": 0}, {"id": "fl_edge", "initial": top - 1}]
    # Half the seeds are calm: nothing locked, so that whole routes get played.
    calm = r.random() < 0.5

    def condition(depth=0):
        pick = r.randrange(9 if depth < 2 else 6)
        if pick == 0:
            return {"flag": "fl_grow", "op": r.choice(["eq", "gte", "lte"]),
                    "value": r.randint(0, 3)}
        if pick == 1:
            return {"flag": "fl_set", "op": "eq", "value": r.random() < 0.5}
        if pick == 2:
            return {"flag": "fl_once", "op": r.choice(["eq", "gte", "lte"]),
                    "value": r.randint(-1, 2)}
        if pick == 3:
            return {"has_evidence": r.choice(evidence)}
        if pick == 4:
            return {"puzzle_solved": r.choice(puzzles)["id"]} if puzzles else \
                {"has_evidence": r.choice(evidence)}
        if pick == 5:
            return {"visited": r.choice(everywhere)}
        if pick == 6:
            return {"not": condition(depth + 1)}
        return {"all" if pick == 7 else "any": [condition(depth + 1), condition(depth + 1)]}

    def effects(once=False):
        found = []
        while r.random() < 0.35:
            pick = r.randrange(7)
            if pick == 0:
                found.append({"add_evidence": r.choice(evidence)})
            elif pick == 1:
                found.append({"unlock_thread": r.choice(threads)})
            elif pick == 2:
                found.append({"set_flag": "fl_set", "value": r.random() < 0.5})
            elif pick == 3:
                found.append({"add_to_flag": "fl_grow", "by": 1})
            elif pick == 4 and once:
                found.append({"add_to_flag": "fl_once", "by": r.choice([-1, 1])})
            elif pick == 5 and r.random() < 0.3:
                found.append({"add_to_flag": "fl_edge", "by": 1})
            elif pick == 6:
                found.append({"enter_chapter": "ch_a"})
        return found

    def thread():
        return "th_a" if calm or r.random() < 0.8 else "th_b"

    def puzzle():
        kind = r.choice(["code", "order", "contradiction", "image_compare", "accusation"])
        p = {"id": f"pz_{len(puzzles)}", "type": kind, "prompt_key": "t.x", "hints": hints}
        if r.random() < 0.3:
            p["on_solve"] = effects()
        if kind == "code":
            p["solutions"] = ["12"]
        elif kind == "order":
            p.update(items=labelled(["it_a", "it_b", "it_c"]),
                     solution=r.sample(["it_a", "it_b", "it_c"], 3))
        elif kind == "contradiction":
            p.update(statement_key="t.x", character="ch_x", candidates=evidence,
                     solution=r.choice(evidence))
        elif kind == "image_compare":
            p.update(evidence=r.sample(evidence, 2), solution="rg_a",
                     regions=labelled(["rg_a", "rg_b", "rg_c"]))
        else:
            p["fields"] = [{"id": i, "prompt_key": "t.x", "solution": "op_a",
                            "options": labelled(["op_a", "op_b"])} for i in ("fd_a", "fd_b")]
            p["outcomes"] = [
                {"requires_correct": ["fd_a", "fd_b"], "next": r.choice(everywhere)},
                {"requires_correct": r.choice([["fd_a"], ["fd_b"]]),
                 "next": r.choice(everywhere)},
                {"requires_correct": [], "next": r.choice(everywhere)}]
        puzzles.append(p)
        return p

    built = []
    for index, ident in enumerate(nodes):
        kind = r.choices(["message", "call", "choice", "puzzle", "branch"],
                         [20, 5, 35, 25, 15])[0]
        ahead = nodes[index + 1] if index + 1 < len(nodes) else "n_end_a"
        target = lambda: ahead if r.random() < 0.5 else r.choice(everywhere)
        node = {"id": ident, "type": kind}
        if kind in ("message", "call"):
            node.update({"from": "ch_x", "next": target()})
            node.update({"thread": thread(), "text_key": "t.x"} if kind == "message"
                        else {"transcript_key": "t.x"})
        elif kind == "choice":
            node["thread"] = thread()
            node["options"] = []
            for i in range(r.randint(1, 3)):
                once = r.random() < 0.4
                option = {"id": f"op_{i}", "text_key": "t.x",
                          "next": ahead if i == 0 else r.choice(everywhere)}
                if once:
                    option["once"] = True
                if r.random() < 0.3:
                    option["when"] = condition()
                extra = effects(once)
                if extra:
                    option["effects"] = extra
                node["options"].append(option)
        elif kind == "puzzle":
            p = puzzle() if not puzzles or r.random() < 0.7 else r.choice(puzzles)
            node["puzzle"] = p["id"]
            if p["type"] != "accusation":
                node["next"] = target()
        else:
            node["cases"] = [{"when": condition(), "next": r.choice(everywhere)}
                             for _ in range(r.randint(1, 2))]
            node["else"] = ahead
        extra = effects()
        if extra:
            node["effects"] = extra
        built.append(node)
    if calm or r.random() < 0.5:
        built[0].setdefault("effects", []).extend({"add_evidence": e} for e in evidence)
    built += [{"id": f"n_{e}", "type": "ending", "ending": e} for e in endings]
    start = nodes[0]
    # Now and then, loops of branches that end late or never, around the
    # engine's limit on automatic steps.
    roll = r.random()
    if roll < 0.04:
        # Two nodes a round: 2 * rounds automatic nodes, then the story.
        rounds = r.choice([3, 499, 500, 600])
        built += [
            {"id": "n_loop", "type": "branch", "else": "n_back", "cases": [
                {"when": {"flag": "fl_loop", "op": "gte", "value": rounds}, "next": start}]},
            {"id": "n_back", "type": "branch", "else": "n_loop",
             "cases": [{"when": {"visited": "n_back"}, "next": "n_loop"}],
             "effects": [{"add_to_flag": "fl_loop", "by": 1}]}]
        flags.append({"id": "fl_loop", "initial": 0})
        start = "n_loop"
        if r.random() < 0.5:  # the loop follows an action instead of the start
            built.append({"id": "n_door", "type": "call", "from": "ch_x",
                          "transcript_key": "t.x", "next": "n_loop"})
            start = "n_door"
    elif roll < 0.05:
        built.append({"id": "n_loop", "type": "branch", "else": "n_loop",
                      "cases": [{"when": {"visited": "n_loop"}, "next": "n_loop"}]})
        built.append({"id": "n_door", "type": "call", "from": "ch_x",
                      "transcript_key": "t.x", "next": "n_loop"})
        start = "n_door"
    package = {
        "schema_version": "0.1.0",
        "case": {"id": "gen", "version": "1.0.0",
                 "engine": {"min": "0.1.0", "max_exclusive": "0.2.0"},
                 "title_key": "t.x", "summary_key": "t.x", "theme": "th",
                 "estimated_minutes": 1, "default_locale": "fa", "locales": ["fa"],
                 "access": {"type": "free"}, "start_chapter": "ch_a", "start_node": start},
        "characters": [{"id": i, "name_key": "t.x", "role_key": "t.x"}
                       for i in ("ch_x", "ch_y")],
        "assets": [{"id": "as_a", "kind": "image", "path": "a.png", "alt_key": "t.x",
                    "status": "planned"}],
        "flags": flags,
        "evidence": [{"id": i, "kind": "photo", "title_key": "t.x", "body_key": "t.x",
                      "asset": "as_a"} for i in evidence],
        "timeline": [],
        "chapters": [{"id": "ch_a", "title_key": "t.x", "goal_key": "t.x"}],
        "threads": [{"id": i, "title_key": "t.x", "characters": ["ch_x"],
                     "initially_unlocked": i == "th_a"} for i in threads],
        "nodes": built,
        "puzzles": puzzles,
        "endings": [{"id": e, "kind": "full", "title_key": "t.x", "text_key": "t.x"}
                    for e in endings],
    }
    # Last, so that it does not change what else a seed produces.
    accusations = [p for p in puzzles if p["type"] == "accusation"]
    if len(accusations) <= 1 and r.random() < 0.6:
        def scored(depth=0):
            pick = r.randrange(6 if depth < 1 else 4)
            solvable = [p["id"] for p in puzzles if p["type"] != "accusation"]
            if pick == 0 and accusations:
                return {"report_correct": ["fd_a"]}
            if pick == 1 and solvable:
                return {"wrong_answers_at_most": {"puzzle": r.choice(solvable), "count": 0}}
            if pick == 4:
                return {"not": condition()}
            if pick == 5:
                return {"all": [scored(depth + 1), scored(depth + 1)]}
            return condition()
        package["case"]["engine"]["min"] = validate.SCORE_ENGINE_MIN
        package["scoring"] = {"version": 1, "sections": [
            {"id": "sc_a", "title_key": "t.x", "criteria": [
                {"id": "cr_a", "points": 60, "when": scored()},
                {"id": "cr_b", "points": 40, "when": scored()}]}]}
        # Chance alone seldom ends a case with a report both with and without
        # one, so offer each way at the start.
        if accusations and start == nodes[0]:
            built.append({"id": "n_fork", "type": "choice", "thread": "th_a", "options": [
                {"id": "op_in", "text_key": "t.x", "next": start},
                {"id": "op_report", "text_key": "t.x", "next": "n_report"},
                {"id": "op_out", "text_key": "t.x", "next": "n_end_b"}]})
            built.append({"id": "n_report", "type": "puzzle", "puzzle": accusations[0]["id"]})
            package["case"]["start_node"] = "n_fork"
    return package


def scenarios(first, last):
    with tempfile.TemporaryDirectory() as tmp:
        for seed in range(first, last):
            case = scenario(seed)
            codes = verdict(case, Path(tmp))
            # What the validator concludes, tracking only what matters to it,
            # and what it concludes tracking everything.
            full = graph(case, GRAPH_CAP)
            if not full["complete"]:
                yield {"seed": seed, "skipped": True}
                continue
            narrow = graph(case, GRAPH_CAP, full=False)
            yield {"seed": seed, "case": case, "validator": codes, "graph": full,
                   "narrow_codes": narrow["codes"],
                   "narrow_states": narrow["validator_states"]}


# ---------------------------------------------------------------- mutations

def paths(value, path=()):
    yield path, value
    if isinstance(value, dict):
        for key, child in value.items():
            yield from paths(child, path + (key,))
    elif isinstance(value, list):
        for i, child in enumerate(value):
            yield from paths(child, path + (i,))


def apply(case, ops):
    """["set", path, value] and ["del", path], as in fixtures/packages.json."""
    case = copy.deepcopy(case)
    for op in ops:
        path = op[1]
        if not path:
            case = copy.deepcopy(op[2])
            continue
        target = case
        for key in path[:-1]:
            target = target[key]
        if op[0] == "del":
            del target[path[-1]]
        elif isinstance(target, list) and path[-1] == len(target):
            target.append(copy.deepcopy(op[2]))
        else:
            target[path[-1]] = copy.deepcopy(op[2])
    return case


WRONG_TYPES = [None, True, 1, "x", [], {}]
NUMBERS = [0, -1, 1, 2**53 - 1, -(2**53 - 1), 2**53, 1.0, 1.5]
STRINGS = ["", "a", "a" * 64, "a" * 65, "Ab", "a.b", "nope", "\u06a9\u06cc", "ab\u06f1",
           "a\u0000b", "\ud800", "./.", "a/../b", "c:\\a", "1.0", "\u06f1.\u06f0.\u06f0",
           "9" * 30 + ".0.0"]


def shape(base, path):
    """The field a path names, the same for every item of a list of one kind."""
    found, value = [], base
    for key in path:
        value = value[key]
        if isinstance(key, int):
            key = f"*{value.get('type', '')}" if isinstance(value, dict) else "*"
        found.append(key)
    return tuple(found)


def mutations(base):
    """(name, ops) for every small way of damaging the package.

    Each field is damaged where it first appears, not in every item of a list.
    """
    seen = set()
    for path, value in paths(base):
        kind = shape(base, path)
        if kind in seen:
            continue
        seen.add(kind)
        where = "/".join(map(str, path)) or "(root)"
        parent = base
        for key in path[:-1]:
            parent = parent[key]
        if path:
            yield f"{where}: removed", [["del", list(path)]]
        for wrong in WRONG_TYPES:
            if type(wrong) is not type(value) or wrong != value:
                yield f"{where}: = {wrong!r}", [["set", list(path), wrong]]
        if isinstance(value, dict):
            yield f"{where}: unknown field", [["set", list(path) + ["zz_extra"], 1]]
        elif isinstance(value, list):
            for n in range(len(value)):
                if n < 4:
                    yield f"{where}: first {n}", [["set", list(path), value[:n]]]
            if value:
                yield f"{where}: repeated", [["set", list(path) + [len(value)], value[0]]]
                yield f"{where}: reversed", [["set", list(path), value[::-1]]]
        elif isinstance(value, str):
            # Its own value damaged, and other ids that exist elsewhere.
            variants = STRINGS + [value + "\n", value.upper()]
            variants += sorted({v for p, v in paths(base)
                                if p and path and p[-1] == path[-1] and isinstance(v, str)})[:4]
            for new in variants:
                if new != value:
                    yield f"{where}: = {new!a}", [["set", list(path), new]]
        elif isinstance(value, int) and not isinstance(value, bool):
            for new in NUMBERS:
                yield f"{where}: = {new!r}", [["set", list(path), new]]


def enrich(base):
    """The fixture with every optional field, so that each gets damaged."""
    case = copy.deepcopy(base)
    case["case"]["access"] = {"type": "paid", "product_id": "pr_one"}
    case["characters"][0].update(avatar="as_one", bio_key="t.bio")
    case["flags"][0]["note"] = "x"
    case["nodes"][0]["asset"] = "as_one"
    case["nodes"][1]["asset"] = "as_one"
    case["puzzles"][0]["normalize_digits"] = False
    criterion = lambda i, points, when: {
        "id": i, "points": points, "when": when, "met_key": "t.met", "missed_key": "t.missed"}
    case["case"]["engine"]["min"] = validate.SCORE_ENGINE_MIN
    case["scoring"] = {"version": 1, "sections": [
        {"id": "sc_one", "title_key": "t.sc", "criteria": [
            criterion("cr_solved", 40, {"all": [
                {"puzzle_solved": "pz_code"},
                {"wrong_answers_at_most": {"puzzle": "pz_code", "count": 1}}]}),
            criterion("cr_report", 30, {"report_correct": ["f_one", "f_two"]})]},
        {"id": "sc_two", "title_key": "t.sc", "criteria": [
            criterion("cr_world", 30, {"any": [
                {"not": {"has_evidence": "ev_three"}},
                {"flag": "fx_count", "op": "gte", "value": 1},
                {"visited": "n_image"}]})]}],
        "hint_cost": {"points": 2, "max": 10}}
    case["case"]["engine"]["min"] = validate.HINT_COST_ENGINE_MIN
    return case


def score_rules(case):
    """(name, ops) for the rules of a rubric that no single damaged field reaches."""
    yield "engine before scores", [["set", ["case", "engine", "min"], "0.1.0"]]
    yield "engine before hint costs", [["set", ["case", "engine", "min"], "0.1.1"]]
    for points, most in ((1, 1), (100, 100), (101, 101), (3, 2), (2, 101), (10, 10)):
        yield (f"hint cost {points} of {most}",
               [["set", ["scoring", "hint_cost"], {"points": points, "max": most}]])
    when = ["scoring", "sections", 1, "criteria", 0, "when"]
    report = {"report_correct": ["f_one"]}
    wrong = {"wrong_answers_at_most": {"puzzle": "pz_code", "count": 0}}
    for name, child in (("report", report), ("wrong answers", wrong),
                        ("nested report", {"all": [{"any": [report]}]}),
                        ("nested wrong answers", {"not": wrong}),
                        ("play condition", {"not": {"has_evidence": "ev_one"}})):
        yield f"not around {name}", [["set", when, {"not": child}]]


def judge(case):
    with tempfile.TemporaryDirectory() as tmp:
        return verdict(case, Path(tmp))


def mutation_results(base):
    bases = {"fixture": base, "enriched": enrich(base)}
    found = []
    for name, case in bases.items():
        found.append({"name": f"{name}: unchanged", "base": name, "ops": []})
        for what, ops in mutations(case):
            # The enriched copy only where it differs from the fixture.
            if name == "enriched" and not what.startswith(
                    ("case/access", "case/engine", "characters/0", "flags/0", "nodes/0", "puzzles/0",
                     "scoring")):
                continue
            found.append({"name": f"{name}: {what}", "base": name, "ops": ops})
    found += [{"name": f"enriched: {what}", "base": "enriched", "ops": ops}
              for what, ops in score_rules(bases["enriched"])]
    # Checking the schema is slow enough to be worth several processes.
    with ProcessPoolExecutor() as pool:
        cases = (apply(bases[m["base"]], m["ops"]) for m in found)
        for mutation, codes in zip(found, pool.map(judge, cases, chunksize=50)):
            yield {**mutation, "validator": codes}


def main(argv):
    command, *args = argv
    if command == "graph":
        try:
            case = validate.load_json(Path(args[0]) / "case.json", "case.json",
                                      validate.Report())
        except validate.IOProblem as exc:
            print(f"error: {exc}", file=sys.stderr)
            sys.exit(2)
        narrow = graph(case, full=False)
        result = {**graph(case), "narrow_states": narrow["validator_states"],
                  "narrow_codes": narrow["codes"]}
    elif command == "scenarios":
        result = list(scenarios(int(args[0]), int(args[1])))
    elif command == "mutations":
        base = json.loads(Path(args[0]).read_text(encoding="utf-8"))
        result = {"bases": {"fixture": base, "enriched": enrich(base)},
                  "mutations": list(mutation_results(base))}
    else:
        sys.exit(__doc__)
    json.dump(result, sys.stdout, separators=(",", ":"))


if __name__ == "__main__":
    main(sys.argv[1:])
