# Test strategy

| Level | Covers | When | Phase |
|---|---|---|---|
| Scenario validation | Structure, solvability, dead ends, media | Every pull request | 0, running |
| Validator tests | At least one failing example per check | Every pull request | 0, running |
| Parity | Engine and validator agree on packages and play, see [parity](parity.md) | Every pull request | 1 |
| Engine unit tests | Conditions, effects, puzzles, hints | Every pull request | 1 |
| Playthrough replays | Every ending of every case from recorded actions | Every pull request | 1 |
| Save tests | Kill after each action, damaged file, old versions | Every pull request | 1 |
| Upgrade check | Kept save sets of earlier case versions on the current package, see [upgrade check](../scenario-authoring.md#upgrade-check) | Every pull request | 1 |
| Golden and widget tests | RTL, mixed text, 320 to 480 dp, 130% text | Every pull request | 1 |
| Emulator run | Install, play, interrupt, resume, offline | Each milestone | 1 |
| Purchase simulation | Success, cancel, failure, pending, duplicate, refund, restore | Each milestone | 3 |
| Real phones | Speed, memory, sound, calls interrupting play | Each milestone | 1 on |
| People | Fairness, fun, natural Persian | Each case | 1 on |

Rules:
- Reports name the commit, the command, the real result, and whether it ran locally, in CI, on an emulator or on a phone.
- The internal QA agent's results do not replace Dot's review. Approval belongs to one commit.
- P0 and P1 defects block a merge. P2 needs a ticket. P3 is optional.
- Every fixed defect gets a test that fails without the fix.
- A test is never skipped or weakened to pass.

## Phase 1 results (CI, commit `03bf284`)
- 65 validator tests; case 1 passes `--release` with 0 errors and 0 warnings, 984 play states, three endings.
- 367 engine tests and 229 Flutter tests, including screenshots at 320 and 480 dp.
- Emulators, Android 7.0 and 8.1: the release build plays case 1 to `end_truth`, with 12 of 12 checks (typed codes, a hint, a wrong answer, a zoomed picture, all five puzzles, two forced restarts).
- Largest APK 9,743,240 bytes. APK + extracted native libraries (excludes compiled code and app data), measured x86_64: 27,205,632 bytes. With both included, that build takes 28,778,496 bytes.

Not tested: a full play on a real phone, TalkBack, a phone's own Persian keyboard, 16 KB pages, speed on a 2 GB phone, and people who do not know the story.

## Phase 0 results (local, Python 3.13.18)
- 34 validator tests pass, including a regression test for each defect Dot found in the first review.
- Case 1: 0 errors, 9 warnings for planned media, 984 play states, all three endings reached.
- Three deliberate breaks (missing target, bad engine range, impossible solution) were each caught.
- `--release` fails as expected: the nine media files do not exist.

Not tested: the case has not been played by a person, the 15 to 20 minute length is an estimate from word count, and nothing has run on a phone.
