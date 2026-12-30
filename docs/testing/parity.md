# Engine and validator parity

Two implementations read the same packages: the Dart engine plays them, the
Python validator judges them. These tests keep them agreeing.

| Check | Input | Test |
|---|---|---|
| One case plays alike, every ending reached | `scenarios/nilan-folio`, or the folder in `CASE_DIR` | `parity_play_test.dart` |
| Small packages play alike | 600 seeded random packages | `parity_play_test.dart` |
| Full marks possible or not | Random packages with a rubric, and case 1 | `parity_play_test.dart` |
| Same packages accepted | `fixtures/packages.json`, both languages | `parity_packages_test.dart`, `test_parity.py` |
| Same file bytes | `fixtures/text_packages.json` | `app/test/text_parity_test.dart`, `test_parity.py` |
| Same verdict on damage | About 5,000 damaged copies of a fixture | `parity_packages_test.dart` |

`tools/validator/parity.py` produces the data. To reproduce a random failure,
run `python3 tools/validator/parity.py scenarios <seed> <seed + 1>`.

## Text and paths
The validator may refuse more than the engine and the app, never less.

Refused by the validator, accepted by the app:

| Input | Why it is safe, or why it is refused |
|---|---|
| One byte order mark | The app drops it and reads the same content |
| Missing text key, such as one with an invisible character | The app would show a placeholder |
| Control characters in a text, other than tab and line ends | Never meant in player text |
| Bidi overrides U+202D, U+202E in a text | They show letters and digits in another order than the file has them. Marks, embeddings, isolates and ZWNJ are normal and kept |
| Any file the case does not name (`pubspec.yaml`, `case.json`, its locales, its asset paths are named) | Flutter bundles whole folders and the file is never checked. Validator only: the engine gets texts, not a folder |
| Asset with a `2x/`, `3.0x/`, ... variant | Flutter bundles it unasked and shows it on dense screens, and it is never checked |
| A `planned` asset whose file exists | Flutter bundles it and it is never checked. Validator only: the engine has no files |
| Asset path spelled unlike the file, on a disk that ignores case or Unicode form | The app looks the path up exactly |
| Any symlink inside a package, wherever it points | Flutter would bundle the target. The package folder itself may be reached through one |

Refused by both: a finished asset that is not `kind: image` with a lower case
`.webp`, `.png`, `.jpg` or `.jpeg` suffix (audio and video cannot ship for now;
the private packaging check accepts the same suffixes), UTF-16, invalid UTF-8, two byte order marks, raw control
characters in JSON, a repeated key in `case.json` or a locale file, half a
surrogate pair in a locale key or text, ids and text keys outside ASCII, and
asset paths that are absolute, have a backslash or a drive letter, or have an empty, `.` or `..`
part (the app's asset key would not match).

Accepted by both, as written: percent signs, spaces, trailing dots and
non-ASCII letters in asset paths. Flutter 3.50.4 bundled and loaded such names
in `flutter test` on Linux. Text is not normalised: NFC and NFD, and Arabic and
Persian yeh and kaf, stay as authored.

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

For case 1 (0.5.0) the validator's verdict uses 2721 states. Tracking everything
gives 124,391, of which 118,375 are states where the player waits.

## Not proven
- Agreement is shown for case 1 and for the generated and damaged packages, not
  for every possible package. The random generator is small: at most 8 story
  nodes, three pieces of evidence and two threads.
- Each damaged copy has one change. Text-level damage is covered only by the
  `strict_json.json` and `text_packages.json` vectors.
- Asset names were not tried on a phone or in a Windows or macOS build. The
  case-blind disk is only simulated.
- The validator does not read a case's `pubspec.yaml`: a file in a folder that
  is not listed there is found by `case_bundle_test.dart`, for bundled cases.
- Code solutions that no keyboard can type are not looked for.
- A locale table or media file that is missing is noticed by the validator only.
- Save files, events and the app are outside these tests.
