# Scenario authoring

A case is data. Writing one never requires an engine change.

```
scenarios/<case>/
  case.json          structure, against schema/scenario.schema.json
  locales/fa.json    every player-visible string, by key
  assets/            pictures
  published.json     register of published versions
saves/<case>/        save sets for the upgrade check, never part of the app
```

## Steps
1. Write the bible: truth first, then clues, then the order in which the player meets them. Every clue comes before the puzzle that needs it.
2. List characters, evidence, timeline, chapters, threads and endings with stable ids.
3. Write the nodes and the text.
4. Run the validator until it reports no errors.
5. Play it, then have someone play it who does not know the solution.

## Building blocks
| Node | Purpose |
|---|---|
| `message`, `call` | Someone speaks |
| `choice` | Player replies or picks a question; `once` hides a used option, `when` shows it conditionally |
| `puzzle` | Opens a puzzle; continues when solved |
| `branch` | Picks the next node from conditions |
| `ending` | Ends the case |

| Puzzle | Player does |
|---|---|
| `code` | Enters a code; see [Code answers](#code-answers) |
| `order` | Orders events |
| `contradiction` | Matches a statement with the evidence that disproves it |
| `image_compare` | Finds the telling region across pictures |
| `accusation` | Files the report; the answers choose the outcome |

Conditions: `all`, `any`, `not`, `flag` with `eq/gte/lte`, `has_evidence`, `puzzle_solved`, `visited`.
Effects: `set_flag`, `add_to_flag`, `add_evidence`, `reveal_timeline`, `unlock_thread`, `enter_chapter`.

## Scoring
A case may give a report card from 0 to 100, in the optional `scoring` of `case.json`. A case without it gives no score. The engine only reports what was met; showing it is the app's work.

```json
"scoring": {"version": 1, "sections": [
  {"id": "sc_clues", "title_key": "score.sc_clues.title", "criteria": [
    {"id": "cr_note", "points": 100, "when": {"has_evidence": "ev_note"},
     "met_key": "score.cr_note.met", "missed_key": "score.cr_note.missed"}]}]}
```

- Points are whole numbers of at least 1 and add up to 100 over all sections. Section ids are unique, criterion ids are unique over the whole rubric. `met_key` and `missed_key` are optional. Raise `version` when the rubric changes.
- Any change to `scoring` needs both a higher `scoring.version` and a new `case.version`. A score is worked out again from the save, so under an unchanged case version an old run would silently be scored with the new weights. `tools/validator/tests/test_rubric_versions.py` checks this for the bundled cases.
- `when` takes any condition, and two that only a score may use, also inside `all` and `any` but never inside `not`, at any depth: full marks are checked for a faultless run, so doing better may not lose points.
  - `{"wrong_answers_at_most": {"puzzle": id, "count": 1}}`: the puzzle is solved and got at most that many wrong answers. Refused input and hints never count here. Not for an accusation.
  - `{"report_correct": ["field_id"]}`: the submitted report has these fields right.
- `hint_cost` is optional: `"hint_cost": {"points": 2, "max": 10}` takes `points` off the total for each revealed hint, `max` at most, and the total never goes below 0. Both are whole numbers; `points` is at least 1 and `max` is from `points` to 100 (`HINT_COST_MAX`). Without it hints cost nothing. It counts the hints of every puzzle, revealed up to the submitted report (those on the accusation included), or up to the ending if none was submitted. Reading a revealed hint again costs nothing, and hints never block play. Full marks mean a run without hints.
- A scored case has at most one accusation puzzle.
- Every other condition is judged on the state just before the report was submitted, so what an ending reveals never scores. A run that submitted none is judged at its ending, where `report_correct` is never met.
- 100 must be possible in one playthrough (`SCORE_UNREACHABLE`): two criteria that exclude each other are an error. That playthrough may end with or without a report.
- No score is given before an ending, or when part of the run was played on another case or engine version.
- A case with `scoring` sets `engine.min` to 0.1.1 or higher (`SCORE_ENGINE_MIN`), and with `hint_cost` to 0.1.2 or higher (`HINT_COST_ENGINE_MIN`); the loader refuses it otherwise.

## Published versions
A published version never changes, because saved games and past results refer to it. `published.json` lists every published version with the SHA-256 of each content file (`case.json`, everything under `locales/` and `assets/`), one fingerprint over that list, the ids that a save or a history can name, and the SHA-256 of the version's [save set](#upgrade-check). It is not part of the app. `{"format": 1, "versions": []}` means never published, and then nothing is restricted.

`python3 tools/validator/published.py check [--base REV]` fails when:
- the save set of a recorded version is missing, changed or not of that case and version, or `saves/` holds a file that is neither the set of a recorded version nor of a current one;
- the current `case.version` is the last recorded one and a content file was added, removed or changed;
- the current version is neither the last recorded one nor higher than it, so going back to an earlier published version fails too;
- an id of any recorded version is gone or is now of another kind. This covers nodes, options (and whether they are `once`), puzzles and their type, items, regions, fields, evidence, flags and their type, timeline, chapters, threads, characters, endings, assets, score sections and criteria, the product id and the text keys of each locale;
- with `--base`, a record of that commit was removed, moved or rewritten, or its register or case folder is gone. A base that cannot be read is a failure;
- with `--base`, a case has more than one record that the commit does not have, or a new record that is not for the current `case.version`, or a new record whose files are not exactly the content files of that case in the commit (a symlink or other special file there fails), or whose save set is not the one in the commit. This also holds for a case or register the commit does not have.

CI passes the base of a pull request, or the commit before a push to `main`.

On release day:
1. Merge the final content, with its new `case.version` and its [save set](#upgrade-check). Neither can go in the same change as the record.
2. On a new branch, run `python3 tools/validator/validate.py --release scenarios/<case>`, then `python3 tools/validator/published.py record scenarios/<case>`. It refuses a version that is already recorded, a case folder with anything uncommitted, and a save set that is missing, uncommitted or of another case or version.
3. Commit `published.json`, open a pull request and merge it. Only then build: the published package is the build of a commit that holds the record.

`tool/sign_release.py` enforces this: it signs a store APK only if every case in it is under `scenarios/`, and the last record there is for the case's version in the APK, with exactly the files in the APK. Both APKs must also hold the same cases with the same files, exactly the dependencies of `packages/bundled_cases/pubspec.yaml`, and its `access.json` byte for byte, valid by the rules of `tool/check_access.py`, under which a store flavor without a real ad provider locks no case. The save set of every record must be in the same commit's ZIP and match it. No option skips these checks. Cases of a private folder are checked with `--private` ([release signing](release-signing.md#a-build-with-private-cases)).

The script takes the copy of the repository it runs from as the source of the build commit. A git checkout must be clean and at that commit; a ZIP it trusts as it is, except that a folder named after another commit is refused. So passing it is **not proof** that a record was reviewed or merged: a record written by hand into a ZIP passes. That is checked before, by CI (`published.py check --base`) and review.

Records are only added. A record that reached `main` cannot be corrected: publish a higher version instead. Keeping an id does not prove that an old save still loads; that is the upgrade check.

## Upgrade check
Before a published case gets a new version, CI shows that the saves of every earlier published version still work. `saves/<case>/<version>.saves.gz` holds saves that the real engine and codec wrote for that version. In `packages/engine`:

```
dart run bin/save_set.dart ../../scenarios/<case> ../../saves
```

It writes the set of the current version: a save resting at every node play can rest on, every option taken, each puzzle after a wrong answer (a report has none), with every hint and solved, and every ending. It writes nothing and names what is missing if it cannot cover all of that.

- Run it after every change to a case that is not published yet, and after an engine change: a test compares the current set with what the engine writes now.
- When an unpublished version number goes up, delete the set of the old one.
- Once a version is recorded its set is frozen: the command refuses to write it, and `published.py check` fails if it differs.

`app/test/upgrade_saves_test.dart` restores every save of every set on the current package, with the app's own save store and projection. A save must load with its node, visited nodes, evidence, flags, solved puzzles, hints and history unchanged (only new flags and new threads open from the start are added), every text and picture its history and state name must still be there, an ending must be reachable by playing, and saving again must give the same. It reads other folders from `CASES_DIR` and `SAVES_DIR`; `tool/private_cases.py` gives it `cases/` and `saves/` of a private folder that has sets.

If it fails, keep what was removed, or register a case migration in `appSaves` (`app/lib/ui/case_library.dart`). A migration that changes what the list above keeps also needs the check to allow that change.

Limits:
- A set samples routes. It does not hold every combination of flags, evidence and visited nodes that players can have, so passing is not proof that every old save loads.
- It holds saves of the engine that wrote it. An engine released later, with the same case version, writes saves that no set holds.
- It restores a published version straight into the current package, not through the versions between.
- For private cases it runs in `tool/private_cases.py`, and only if their folder has sets.

## Code answers
The engine and the validator compare an answer and a solution after the same steps:

1. Remove ZWNJ (U+200C), tatweel (U+0640) and bidirectional control marks (U+061C, U+200E, U+200F, U+202A to U+202E, U+2066 to U+2069).
2. Turn each run of white space into one space and remove it from both ends. White space means U+0009 to U+000D, U+0020, U+0085, U+00A0, U+1680, U+2000 to U+200A, U+2028, U+2029, U+202F, U+205F and U+3000.
3. Read U+064A and U+0649 as U+06CC, and U+0643 as U+06A9.
4. Read `A` to `Z` as `a` to `z`. Other letters keep their case.
5. Unless `normalize_digits` is false, read Persian (U+06F0 to U+06F9) and Arabic (U+0660 to U+0669) digits as `0` to `9`.

Nothing else is changed: a space inside a code counts, and so do accents and punctuation. An answer or solution over 256 Unicode code points (counted before these steps) is refused. `packages/engine/test/fixtures/code_normalisation.json` holds the test cases for both implementations.

## Hints
Every puzzle has exactly three, revealed in order, from a nudge to the last step. None states the answer. The validator reports `HINT_STATES_ANSWER` when a hint contains a code solution: an error for a whole word or number of three or more characters, a warning for a shorter one or one inside a longer word. It does not catch an answer spelled out in words or split by spaces, and cannot judge hints of other puzzle types.

## Rules the engine applies
- Effects on a node run each time it is entered; `on_solve` runs once.
- A solved puzzle is not asked again. An accusation can be submitted once.
- A puzzle opens only when its required evidence is collected: every compared item of an `image_compare`, the solution of a `contradiction`. Other candidates may be missing; the player is offered only the collected ones.
- Every piece of evidence an `image_compare` lists is listed once and has an asset of kind `image` (planned is enough).
- One action passes through fewer than 1000 branches and solved puzzles; the validator reports `AUTOMATIC_CHAIN_TOO_LONG`.
- A finished (not `planned`) asset is `kind: image` and its path ends in `.webp`, `.png`, `.jpg` or `.jpeg`, in lower case. **Audio and video cannot ship for now:** nothing here decodes or plays them, so they may be listed only as `planned`, which `--release` refuses. They return with a decoder check and a real playback test.
- A `planned` asset has no file: one that exists would be bundled unchecked, so it is an error (`ASSET_PLANNED`), with or without `--release`.
- An asset path is relative, stays inside the package and names a file. It is written exactly as on disk, including upper and lower case, with no `.` or empty parts (`./a.webp` and `a//b.webp` are refused).
- A package holds no symlinks, not even one pointing inside it. A linked `case.json` or locale file cannot be read (exit 2); a linked asset is `ASSET_PATH`, and any link is `PACKAGE_SYMLINK`.
- A package holds only `pubspec.yaml`, `case.json`, `published.json`, the locale files of `case.locales` and the paths in `assets`. Any other file, hidden or nested, is `PACKAGE_UNLISTED_FILE`: Flutter bundles whole folders, and an unnamed file is never checked.
- Do not add resolution variants such as `2x/a.webp`, even listed in `assets`: Flutter would show them in place of the named file.
- Player text may use the half-space (ZWNJ) and direction marks. Control characters other than tab and line ends, and the overrides U+202D and U+202E, are refused (`TEXT_CHARACTER`).
- `add_to_flag` may not take a flag beyond +/-9007199254740991; the engine refuses the action and the validator reports `FLAG_OUT_OF_RANGE`.
- JSON files repeat no key and nest at most 64 objects and arrays. Numbers are integers in that same range, written without a fraction or exponent. `packages/engine/test/fixtures/strict_json.json` holds the test cases for both implementations.
- The first matching `branch` case wins.
- A thread must be unlocked before anyone writes in it.
- Evidence text states facts. Conclusions belong to characters and to the player.

## Validator
`python3 tools/validator/validate.py scenarios/<case> [--release] [--json] [--engine 0.1.2]`. Exit code 0 means clean, 1 errors, 2 cannot read the package.

It checks the schema, ids, references, text keys, media paths, the format of each finished media file, that every picture is still, decodes fully and is at most 2048 pixels a side, and their total size (600,000 bytes a case), reachability, dead ends, conditions that can never be true, evidence missing when a puzzle opens (all compared images, or a contradiction's solution), solutions, hints that state a code, endings and version ranges. It walks the real play states, not only the graph, and reports an error rather than passing if it hits its limit.

It cannot judge whether a puzzle is fair, fun or well written. That needs people.

## Draft limits (0.1.0)
- A choice whose options are all hidden has no automatic fallback; the validator reports it.
- Group chats, video calls, timed events and several correct accusations are not in the draft.
- Plurals and gendered text for other languages are not designed yet.
