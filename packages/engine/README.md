# detective_engine

Plays a data-only case package. Pure Dart: no Flutter, clock, randomness,
network or file access, and no story in the code.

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

`test/parity_*_test.dart` compare the engine with the validator; see
`docs/testing/parity.md`.

Not here yet: save files and migrations.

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
