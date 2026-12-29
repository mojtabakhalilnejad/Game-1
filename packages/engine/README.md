# detective_engine

Plays a data-only case package. Pure Dart: no Flutter, clock, randomness,
network access, and no story in the code. The one exception to "no file access" is
the save store, a separate library.

## API
```dart
final engine = Engine(parseScenario(caseJsonText)); // throws ScenarioException
var step = engine.start();                          // state + opening events
step = engine.reduce(step.state, const Continue()); // state + events
if (step.rejection != null) { /* refused; step.state is unchanged */ }
```

| Item | Purpose |
|---|---|
| `parseScenario`, `scenarioFromMap` | Strict load of `case.json`; refuses anything outside the schema |
| `Engine.start`, `Engine.reduce` | Play |
| `Engine.availableOptions` | Options choosable on the current choice |
| `Engine.availableEvidence` | Collected candidates of the open contradiction; show only these |
| `Engine.revealedHints` | Text keys of the hints already revealed for a puzzle |
| `GameAction` | `Continue`, `ChooseOption`, `SubmitCode`, `SubmitOrder`, `SubmitEvidence`, `SubmitRegion`, `SubmitAccusation`, `RequestHint` |
| `GameEvent` | What to present |
| `GameState` | Immutable and comparable; `toJson` / `fromJson` |
| `Rejection`, `ScenarioError` | Why an action or a package was refused |

Actions, events and state have a plain JSON form. Event lists cannot be changed.

## Refusals worth knowing
| Rejection | When |
|---|---|
| `incompatibleState` | The state has another case id or exact version, an unknown or repeated id, a wrong or out-of-range flag or hint count, rests on a branch or has a negative action count (`lib/src/integrity.dart`, meant for save restoring too) |
| `evidenceNotCollected` | The evidence is a candidate but not collected |
| `invalidAnswer` | The answer is not made of what the puzzle offers |
| `puzzleEvidenceMissing` | Authoring error: a puzzle would open, or be answered, without its required evidence |
| `flagOutOfRange` | Authoring error: `add_to_flag` would leave +/-(2^53-1) |

`parseScenario` also refuses repeated JSON keys (`duplicateKey`), nesting over
64 and numbers that are not integers in the safe range. `scenarioFromMap`
applies all but the key check, which needs the text.

The loader checks structure, ids, references and types. It does not read the
locale files or prove a case solvable; run `tools/validator` for that.

## Answers and hints
- A wrong answer is accepted (`AnswerIncorrect`) and may be repeated. An answer
  made of things the puzzle does not offer is refused (`invalidAnswer`).
- Code answers are compared after `normalizeCode`; its rule is in the source and
  `test/fixtures/code_normalisation.json` pins it for any other implementation.
  An answer over 256 code points is refused.
- `RequestHint` reveals the next hint of the current, unsolved puzzle (only one
  whose required evidence is collected) and counts
  it in `GameState.hintsUsed`; after the last it is refused (`noMoreHints`).
  Hints are free here and no condition can read the count.

## Saves
```dart
import 'package:detective_engine/save_files.dart'; // the only dart:io library

final saves = SaveFiles(appDirectory);      // one instance per directory
await saves.save(scenario, step.state);     // after every accepted action
final result = await saves.load(scenario);  // NoSave, Loaded or LoadRefused
await saves.startOver(scenario.info.id);    // only when the player asks
```

| Item | Purpose |
|---|---|
| `SaveCodec.encode`, `SaveCodec.restore` | Pure bytes to state and back; `Restored` or `RestoreRefused` with a `SaveProblem` |
| `Loaded.source`, `Loaded.mainRefused` | Whether the backup was used, and why |
| `SaveRefused` | Nothing was written: no usable save exists, a read or write failed, or the state does not fit the package |
| `saveMigrations`, `CaseMigration` | Change of the save format, and of a case |

- A refused save is never overwritten or deleted. With one good copy, the next
  write moves the bad file to `save.kept-N.json`; with none, writing is refused
  until `startOver`, which keeps the files too.
- The checksum is CRC32. It detects accidents, not tampering. The text must be
  exactly as written, so a reformatted file is refused.
- Restore checks ids, types, repeats and that play can rest on the node. It does
  not prove that a hand-made state could have been reached by playing.
- Writes flush the file, but Dart cannot flush a directory: after a power cut,
  unlike a kill, the last writes may be lost.

A new save format adds one function to `saveMigrations` and a fixture in
`test/fixtures/saves/`; keep the older fixtures.

### Newer packages
A save loads under the same major with the same or a higher version. Then:

- new flags take their initial values, and new `initially_unlocked` threads open;
- new nodes, options, evidence, timeline entries and puzzles are just not yet
  seen;
- effects added to places the player already passed are not applied, so added
  content must not require them;
- anything removed, or a changed node or option that no longer fits the state,
  refuses the save: that needs a new major and a `CaseMigration`.

The scenario schema has no way yet for a retired node to point to a replacement.

## Behaviour fixtures
`test/fixtures/behaviour/*.json` hold a scenario path, actions, and the expected
events, state or rejection of every step, so they can check a rewrite in another
language.

## Commands
Run in `packages/engine` with Dart 3.14.4. The tests also run the validator, so
`python3` needs `tools/validator/requirements.txt`.

```sh
dart pub get --enforce-lockfile
dart format --output=none --set-exit-if-changed .
dart analyze --fatal-infos
dart test
```
