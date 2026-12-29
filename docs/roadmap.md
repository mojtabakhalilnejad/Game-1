# Roadmap and backlog

Each phase ends with a pull request, Dot's review of the exact commit, and approval. No dates are promised; size is in bounded agent tasks.

| Phase | Result | Gate |
|---|---|---|
| 0 | Decisions, draft schema, validator, first case script, prototype | Direction approved |
| 1 | Case 1 playable on Android | Test APK passes review; about 5 outsiders play it |
| 2 | A second, different case with no engine change | Diff shows no engine source change for case 2 |
| 3 | Five cases, mock then sandbox purchases, help, analytics | Release candidate passes review |
| 4 | Store release, more cases | Product Owner approves publication |

## Phase 1 backlog, in order
| # | Task | Owner | Done when |
|---|---|---|---|
| 1 | Technology proof from ADR 0001 | Android | All four checks measured and reported |
| 2 | Workspace, pinned toolchain, CI for Dart | Android | Clean clone builds and tests from the README |
| 3 | Engine: loader, conditions, effects, nodes | Engine | Plays case 1 to all three endings in tests |
| 4 | Engine: five puzzle types, hints | Engine | Right, wrong and edge answers covered |
| 5 | Saves: atomic write, backup, restore, migration | Engine | Survives a kill after every action of a full playthrough |
| 6 | Parity: engine and validator agree on case 1 | QA | Same reachable endings and no engine dead end |
| 7 | Theme, typography and RTL components | UI | Golden tests at 320 and 480 dp and 130% text |
| 8 | Chat, calls, voice messages | UI | Case 1 text renders from data only |
| 9 | Evidence, notebook, puzzles, hints | UI | All case 1 puzzles playable; reaching the 10,000-action limit shows an explicit message and never truncates or resets |
| 10 | Case 1 edit after Persian readthrough, media list | Narrative | Edits merged, validator clean |
| 11 | Case 1 media | Narrative | `--release` passes; any paid tool approved first |
| 12 | Full playthrough tests and test APK | QA, Android | Three endings automated; APK hash in the pull request |

Tasks 3 to 5 run in sequence. Task 7 can run beside task 3. Task 10 can start any time.

Before Phase 2: a private scenario repository, provided by the Product Owner (ADR 0002).

Phase 2: second case with a different structure, validator improvements, authoring guide tested by writing case 2.
Phase 3: three more cases, billing adapters, verification function, entitlements, private delivery of paid cases, analytics, help and FAQ, release build.

Phase 3, before first publication:
- CI rule: a published case version is immutable, checked by a canonical fingerprint over `case.json`, the locales and the media manifest.
- Text keys and media named by old histories stay available, or get a history migration.
- Upgrade check: old saves are replayed on the new package.

## Cost
Spent in money so far: nothing. All work ran on the existing subscription.

| Phase 0, measured per agent run | Tokens |
|---|---|
| Narrative agent | 132,607 |
| QA agent | 86,266 |
| UI agent | 170,347 |
| QA agent, review fixes | 43,139 |
| Narrative agent, review fixes | 65,618 |
| **Sonnet 5.6 total** | **497,977** |

The Opus 5.6 manager's own use is not reported to it, so it is not listed.

| Phase 1 so far, measured per agent run | Sonnet tokens |
|---|---|
| Android technology proof | 92,912 |
| Android benchmark fixes | 127,438 |
| Engine core | 130,061 |
| Android emulator test | 108,692 |
| Hints | 112,331 |
| Saves | 95,052 |
| Engine review fixes | 130,409 |
| Merge and history | 140,939 |
| Save upgrade fixes | 104,027 |
| History limit fix | 61,179 |
| Engine and validator parity | 167,931 |
| Theme and components | 191,621 |
| App session layer | 128,210 |
| Chat and call screens | 199,264 |
| Evidence, notebook and puzzles | 241,038 |
| Chat review fixes | 67,702 |
| Save worker | 82,770 |
| Emulator diagnostics | 53,278 |
| App tests with the save worker | 95,466 |
| Case 1 text edit and media list | 147,752 |
| APK size | 67,461 |
| Case 1 pictures | 196,708 |
| APK size measurements | 140,282 |
| Emulator playthrough | 249,659 |
| Chat scroll fix | 45,633 |
| Case 1 proof | 82,940 |
| Chat scroll, extra tests | 87,057 |
| APK size, second round | 90,965 |
| Release validation | 90,634 |
| **Total** | **3,529,411** |

Estimates, assuming about 130,000 tokens per bounded task, the average of the three first runs, and 1.5 runs per task. They exclude the manager and could be off by half or double:

| Phase | Tasks | Sonnet tokens |
|---|---|---|
| 1 | 12 | about 2.3 million |
| 2 | 8 | about 1.6 million |
| 3 | 25 | about 4.9 million |

Costs that will need approval later: the verification function and private storage, media tools or artists, voice recording, a test phone if none is available, store fees.
