# detective_engine

Plays a data-only case package. Pure Dart: no Flutter, clock, randomness,
network access, and no story in the code. The one exception to "no file access" is
the store of saves and profile, a separate library, which also is the only one to use isolates.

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
| `RunResult`, `PersonalRecord`, `resultOf`, `cleanNickname` | Local record, pure |
| `Playthrough` | State plus ordered history; what the app plays with and saves |
| `Rejection`, `ScenarioError` | Why an action or a package was refused |

`dart run bin/save_set.dart CASE_DIR SAVES_DIR` writes the save set of the upgrade check ([how](../../docs/scenario-authoring.md#upgrade-check)).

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
  No condition can read the count. A rubric's `scoring.hint_cost` takes points
  off the report card: `Scored.hintsUsed`, `Scored.hintPoints`, and
  `nextHintCost(scenario, state)` for what the next one would cost.

`test/parity_*_test.dart` compare the engine with the validator; see
`docs/testing/parity.md`.

## Saves
```dart
import 'package:detective_engine/save_files.dart'; // only dart:io and isolates

var game = Playthrough.start(engine);       // history holds the opening
final turn = game.apply(const Continue());  // turn.result: state + live events
game = turn.playthrough;                    // unchanged if refused

final saves = SaveFiles(appDirectory);      // one instance per directory
await saves.save(scenario, game);           // after every accepted action
final result = await saves.load(scenario);  // NoSave, Loaded or LoadRefused
await saves.startOver(scenario.info.id);    // only when the player asks
```

| Item | Purpose |
|---|---|
| `SaveCodec.encode`, `SaveCodec.restore` | Pure playthrough to bytes and back; `Restored` or `RestoreRefused` with a `SaveProblem` |
| `Loaded.source`, `Loaded.mainRefused` | Whether the backup was used, and why |
| `SaveRefused` | Nothing was written: no usable save exists, a read or write failed, or the state does not fit the package |
| `saveMigrations`, `CaseMigration` | Change of the save format, and of a case |

- A refused save is never overwritten or deleted. With one good copy, the next
  write moves the bad file to `save.kept-N.json`; with none, writing is refused
  until `startOver`, which keeps the files too.
- The checksum is CRC32. It detects accidents, not tampering. The text must be
  exactly as written, so a reformatted file is refused.
- Restore checks ids, types, repeats, that play can rest on the node and the
  journal as below. Someone editing a file can still write a consistent one.
- Writes flush the file, but Dart cannot flush a directory: after a power cut,
  unlike a kill, the last writes may be lost.

### History
`Playthrough.history` is the opening and then every accepted action, oldest
first. Each `HistoryStep` has the `action`, the `nodeId` it was taken on, the
`choiceTextKey` of a chosen option and the `events` it showed: ids and text
keys, never story text. Draw a restored chat from this; it is not a stream of
new events. Refused actions are not recorded; wrong answers and hints are.

The state and this journal are in one file under one checksum. On restore:

- written by the same case and engine version: the journal is played again and
  must show the same and end in exactly the saved state, else `invalidHistory`;
- after an update of either: nothing is replayed. The history is kept as it was
  written, the state is migrated as below, and that state is saved as the base
  from which later steps are verified.

**Limit:** replay only proves the steps already played. A package or engine
changed without a new version is noticed only if one of those steps now shows
or does something else. A change further on, for example one that blocks the
rest of the case, loads without a word and without the ending check below. So
every change to a package needs a new case version, and every change to engine
behaviour a new engine version; nothing here enforces that.

So an update cannot break a save by replaying differently. What is lost: steps
before the base are trusted like any stored data and no longer reproduce the
state under the new package, and after a major migration they may name ids the
package no longer has. The UI must tolerate a missing id or text key.

A playthrough holds at most 10000 actions (`maxHistorySteps`), then refuses
with `historyFull`; only `startOver` gets past that.

A save at the limit, written by the same case and engine version, is valid: it
loads and its history can be shown, but `apply` returns
`Rejection.historyFull`. The app should then say that this playthrough has
reached its length limit and cannot continue, keep the history readable, and
offer to start over. Call `startOver` only when the player chooses it; the old
save is kept as `save.kept-N.json`.

After an update the ending check counts the actions left, so a save at or near
the limit can be refused with `SaveProblem.historyFull`. Its history cannot be
shown through `load` then. The app should say the same and offer the same; the
files stay as they are until the player chooses, and a later package with a
short enough route would load them.

A file over 8 MiB
(`maxSaveBytes`) is refused and not read in full. Each save rewrites the whole
file.

### Worker isolate
Files are read and written on the calling isolate with asynchronous IO.
`SaveCodec` encodes and verifies on a short-lived `Isolate.run`, so the app's UI
isolate only copies the playthrough to it. Consequences:

- a codec and its migration functions must be sendable and pure;
- a loaded playthrough holds an equal copy of the `Scenario`, not the instance;
- a failed worker is a refusal (`writeFailed` for the save being made,
  `readFailed` for a file being checked), and nothing is written. If the newest
  save could not be checked, `load` does not fall back to the older backup.

`SaveFiles(worker:)` replaces `Isolate.run`. It exists for tests with a faked
clock, such as Flutter widget tests, where an isolate never answers; an app
leaves it alone.

Longest time the calling isolate could not run a 1 ms timer, AOT build on a
Linux development machine with 4 cores. **Not measured on a phone**, which may
be several times slower:

| Playthrough | File | Save, before | Save | Load, before | Load | Save, total |
|---|---|---|---|---|---|---|
| Case 1, 126 actions | 23 KB | 6 ms | 1.5 ms | 4.5 ms | 1.2 ms | 10 ms |
| 1000 actions | 128 KB | 32 ms | 3 ms | 22 ms | 3 ms | 38 ms |
| 10000 actions (limit) | 1.2 MB | 280 ms | 14 ms | 230 ms | 16 ms | 0.3 to 0.4 s |

The longer ones are wrong code answers added to case 1. The total is the time
until the future completes, which the work still takes; on a slow phone at the
limit that may be seconds.

A new save format adds one function to `saveMigrations` and a fixture in
`test/fixtures/saves/`; keep the older fixtures.

### Save format 2
The envelope has `run_id`, not the game state. The engine has no randomness, so
the app makes the id and gives it to `Playthrough.start(engine, runId: id)`.
The migration from format 1 sets it to null: such a run plays on, never gets an
id and is never recorded.

An app that reads only format 1 refuses a format 2 file (`newerSaveFormat`) and
never overwrites or deletes it. If an older **format 1** backup lies beside it,
which is the case just after the first save by the new app, the old app loads
that backup and says so, and its next save renames the format 2 file to
`save.kept-N.json`. The progress is kept, but that app cannot show it. From
this version on, a save from a newer app (`newerSaveFormat`, `newerEngine`) is
never passed over for its backup and nothing is written.

## Unlocks
[ADR 0004](../../docs/adr/0004-case-unlock.md). `UnlockFiles`, in
`save_files.dart`, keeps which locked cases were opened in `unlocks.json` of the
saves directory: `unlock(caseId, how:)`, `read()`. `SaveFiles.hasSave(caseId)`
tells whether a case was played, usable save or not.

## Local profile and results
[ADR 0003](../../docs/adr/0003-local-profile-and-scores.md). `ProfileFiles`, in
`save_files.dart`, keeps `profile.json` and `results.json` in the saves
directory, written and backed up like saves.

```dart
final profile = ProfileFiles(saves, newId: uuidV4, now: isoTime);
await profile.record(game);   // at an ending, and when a finished save opens
final view = await profile.read();                 // ProfileView
final record = PersonalRecord(view.results, {caseId: scoring.sha256});
view.whyNotCounted(game);                          // NotCounted? of a run
await profile.setNickname(text, graphemeCount);    // NicknameResult
await profile.delete(openRuns: startedRunIds);     // bool
```

The results file has format 2 (`RunResult.hintPoints`); format 1 is migrated on
reading with 0 points and rewritten only with the next result. The profile file
is format 1. A format 1 fixture is in `test/fixtures/records/`.

Choices the ADR leaves open:

- A run without `run_id` or listed in `closed_runs` is not recorded at all.
  Other runs that do not count are recorded as `not_counted` with a `reason`,
  `total` null and no sections.
- The current rubric is the one with the same `rubric_sha256`: SHA-256 of the
  `scoring` block as JSON with sorted keys and no spaces. The order of the file
  is the order of results; `finished_at` decides nothing.
- `profile_lost` in the profile and `earlier_lost` in the results keep the
  notices after the files are written again.
- A file of a newer format, or one that cannot be read now, blocks every write;
  the backup is not used instead of a newer one.
- A results file with one self-contradicting result is damaged as a whole; the
  backup is used.
- Deletion fails as a whole if a save cannot be read, or if the new profile
  would pass `maxSaveBytes`. `closed_runs` is never pruned: that no save or
  memory still holds a run cannot be proved here. An id takes about 40 bytes,
  so the limit is about 200,000 closed runs.
- A profile recovered without a good copy closes the runs of all saves and of
  memory (those given to `record` or `delete`, and those seen closed by this
  instance), except runs in the results, and is written at once. So `read` may
  write. Call it at app start, before a new run is saved. One too large to read
  again is not written; the call reports the failure.
- `delete` repairs nothing first: it reads, checks the size of the new profile
  and only then changes files.
- A damaged save has no readable `run_id`; it cannot be loaded either. Kept files of the profile and
  results are deleted, as they hold the old identity.
- A nickname is also refused with line separators, bidi marks or over 200 code
  points; one of joiners only counts as empty.

**Limits:** a finished run whose save is first opened after an update, without
having been recorded, becomes `not_counted`. If the profile files are removed
altogether, not damaged, and no results or kept files remain, this looks like a
new player, and a deleted result could be recorded again from its save.

### Engine versions
`engine_version` must be `major.minor.patch`, else the save is `corrupt`. One
newer than the installed engine is refused (`newerEngine`). An older one loads,
without replay and with the ending check. An engine change that alters the
meaning of stored state must ship a `SaveMigration` (a new save format), which
can read the old `engine_version` from the envelope.

### Newer packages
A save loads under the same major with the same or a higher version. Then:

- new flags take their initial values, and new `initially_unlocked` threads open;
- new nodes, options, evidence, timeline entries and puzzles are just not yet
  seen;
- effects added to places the player already passed are not applied, so added
  content must not require them;
- anything removed, or a changed node or option that no longer fits the state,
  refuses the save: that needs a `CaseMigration` (and a new major);
- a state that fits but cannot reach an ending is refused too (below).

A `CaseMigration` runs on every save of its `fromMajor` older than its
`toVersion`, nearest first, also within one major; so it must not harm a save
that needed no change. It also runs where the package could not load the save
at all. It changes the state only, never the history or the action count.

### Ending check
When the case or engine version differs from the save's, after migration, the
engine searches from the state for any ending: open options, right answers and
one report per outcome, breadth first. It changes neither state nor history.
A route counts only if it fits in `maxHistorySteps`; an ending reached by the
last allowed action counts.

| Result | Refusal |
|---|---|
| No ending can be reached, including a current node with no accepted action | `noEndingReachable` |
| No ending within the actions left, and the search stopped at the limit | `historyFull` |
| More than 20000 different states (`maxSearchStates`) | `endingSearchTooLarge` |

States that no condition can tell apart count once. A counter that only rises,
or only falls, is merged beyond the numbers it is compared with; one that moves
both ways without limit ends at the state cap or at the action limit. A refused file stays as it is; the
usual backup and `startOver` rules apply, and a later `CaseMigration` can still
repair it.

The check asks whether *some* way to an ending is left, not every way: a player
can still walk into a blocked route that the new package has. It runs on the
first load after the update; once saved under the new version it is not
repeated.

On case 1, in the Dart VM on the development machine (not a phone): at most 882
states and about 18 ms from the start (worst run 33 ms), 7 ms a quarter in,
2 ms from the middle on, under 0.5 ms near the end. Reaching the cap on the
test fixture takes about 0.3 s.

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
