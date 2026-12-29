# Engine and validator parity

Two implementations read the same packages: the Dart engine plays them, the
Python validator judges them. These tests keep them agreeing.

| Check | Input | Test |
|---|---|---|
| One case plays alike, every ending reached | `scenarios/nilan-folio`, or the folder in `CASE_DIR` | `parity_play_test.dart` |
| Small packages play alike | 600 seeded random packages | `parity_play_test.dart` |
| Same packages accepted | `fixtures/packages.json`, both languages | `parity_packages_test.dart`, `test_parity.py` |
| Same verdict on damage | About 5,000 damaged copies of a fixture | `parity_packages_test.dart` |

`tools/validator/parity.py` produces the data. To reproduce a random failure,
run `python3 tools/validator/parity.py scenarios <seed> <seed + 1>`.

## Export format
`parity.py graph <case>` prints JSON.

| Field | Content |
|---|---|
| `states` | One line each: `node\|flags\|evidence\|visited\|solved\|used\|threads` |
| `flags` | The flag ids, in the order of the values in a state (booleans as 0 or 1) |
| `ceilings` | Values at which a counter that never goes down stops being counted |
| `actions` | Actions in the engine's JSON form |
| `transitions` | Per state, `[action, next state]` or `[action, refusal]` |
| `start` | `{"to": 0}` or `{"refused": reason}` |
| `endings`, `dead_ends`, `softlocks` | Ending ids; state numbers |

The sets in a state are hexadecimal bit masks over the ids in the order the
package declares them (options: node by node).

The Dart test does not replay this list. It explores with the engine alone,
writes each state it reaches in the same form, and requires equal state sets,
and for every state the equal set of transitions.

## Differences in abstraction
| Subject | Validator | Engine | How it is compared |
|---|---|---|---|
| Branches, solved puzzles | States of their own | Passed through in one action | The export joins them |
| Missing evidence, accusation again | Reported at the puzzle | Refuses the action that leads there | The export refuses that action |
| After a refusal | Explores on | Stops | Only the reason of the first is certain |
| What is tracked | Verdicts: only what a condition or puzzle reads | Everything | The export tracks all evidence, nodes and puzzles; both ways must give the same findings |
| Flags no condition reads | Not tracked | Stored | Not compared, unless they can overflow |
| Wrong answers, hidden options | Not modelled | No-op, refused | Asserted on the engine |
| Accusation | Outcomes that can occur | One report | Every combination of answers |
| Timeline, chapter, order of collection, hints, events | Not modelled | Kept | Not compared; no condition reads them |
| Texts, media files, reachability, solvability | Checked | Not read | Validator-only codes, listed in `fixtures/packages.json` |

For case 1 the validator's verdict uses 984 states. Tracking everything gives
39,460, of which 37,412 are states where the player waits.

## Not proven
- Agreement is shown for case 1 and for the generated and damaged packages, not
  for every possible package. The random generator is small: at most 8 story
  nodes, three pieces of evidence and two threads.
- Each damaged copy has one change. Text-level damage is covered only by the
  `strict_json.json` vectors; a file starting with a byte order mark is not
  covered (the validator refuses it).
- A locale table or media file that is missing is noticed by the validator only.
- Save files, events and the app are outside these tests.
