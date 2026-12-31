# Architecture

Status: proposed. Three layers, with dependencies in one direction only.

```mermaid
flowchart TB
  subgraph Data["Scenario packages (data only)"]
    CASE["case.json"] --- LOC["locales/fa.json"] --- MEDIA["media files"]
  end
  subgraph UI["Presentation (Flutter)"]
    SCREENS["Home, chat, calls, evidence, notebook, puzzles, store"]
    THEME["Theme and branding"]
  end
  subgraph ENGINE["Core engine (pure Dart)"]
    LOADER["Loader and compatibility check"] --> REDUCER["Reducer: state + action = new state + events"]
    REDUCER --> SAVE["Save, restore, migrate"]
  end
  subgraph PORTS["Ports, each with a mock"]
    BILL["Billing: mock, Bazaar, Myket"]
    ANA["Analytics: none, local, remote"]
    STORE["File storage"]
  end
  Data --> LOADER
  SCREENS -- actions --> REDUCER
  REDUCER -- "view state, events" --> SCREENS
  THEME --> SCREENS
  SAVE --> STORE
  SCREENS --> BILL
  SCREENS --> ANA
  TOOL["Validator (command line)"] -- checks --> Data
```

## Engine contract
- `reduce(state, action) -> (state, events)`. No clock, randomness, network or file access inside it.
- The same scenario, version and action list always gives the same state. A recorded action list is therefore a regression test.
- Actions: continue, choose option, and one submit action per puzzle type. Request hint reveals the next of the current puzzle's hints. Opening evidence changes nothing in play, so it is not an engine action.
- A refused action returns the unchanged state and a typed reason. A wrong puzzle answer is accepted and reported as an event.
- Hints are counted per puzzle in the state. No condition can read the count, so they never change the story and never block play. They can only cost points in the report card; the engine has no notion of money for them.
- Code answers are normalised by one rule, written in [scenario authoring](scenario-authoring.md#code-answers).
- A state is used only if it fits the package: same case id and exact case version, only known ids, no repeats, correct flags, not on a branch. Otherwise `incompatibleState`. Carrying a state to another version is the save layer's job.
- Evidence is submitted only if it is a candidate and collected. An image comparison needs all its evidence, and a contradiction its solution, before it opens; otherwise the action is refused (authoring error), as the validator reports.
- Package numbers and integer flags stay within +/-(2^53-1); package JSON nests at most 64 deep and repeats no key. Loader and validator share these limits.
- There is one current node per playthrough; threads are places messages appear, not parallel story positions.
- One action may pass through at most 1000 branches and solved puzzles, so a looping package cannot hang the engine.
- Events tell the UI what to present (message, call, choice, puzzle, answer result, evidence, timeline, thread, chapter, ending). Typing delays and animation belong to the UI.
- `scoreOf(playthrough)` gives the optional report card ([scoring](scenario-authoring.md#scoring)). It replays the journal, judges the state just before the accusation and stores nothing, so saves do not change. A rubric's `hint_cost` takes points off the total for hints revealed up to then; `nextHintCost` tells the UI what the next one costs. A run played across versions is not scored.
- Conditions and effects are closed lists in the schema. A package cannot run code or read device data.
- A node's effects apply on each entry. Everything except `add_to_flag` is idempotent.
- `on_solve` applies once, the first time a puzzle is solved. Entering a solved puzzle again goes straight to `next`.
- An accusation is submitted once per playthrough. A route back into it is an authoring error.
- In a `branch`, the first matching case wins.
- Threads start locked unless `initially_unlocked` is true. Only an `unlock_thread` effect opens one; writing to a locked thread is an authoring error, not an automatic unlock.

## Saves and versions
| Rule | Detail |
|---|---|
| Content | save version, engine version, case id and version, state (current node, chapter, flags, evidence, timeline, threads, visited nodes, used options, solved puzzles, hints, action count), journal (every accepted action and what it showed, as ids and text keys), CRC32 (accidents, not tampering) |
| History | State and journal are one file. Under the same case and engine version the journal must replay to the state; after an update it is kept as written and replay starts again from the migrated state. Replay proves past steps only: a package changed without a new version can pass it. At most 10000 actions and 8 MiB |
| Engine version | Malformed or newer than installed is refused; older loads. A change to what stored state means ships a save migration |
| After an update | The state is accepted only if a bounded search still finds a way to an ending; otherwise the save is refused and kept |
| Timing | After every accepted action, written to a temporary file, flushed and renamed in; the previous save is kept as a backup |
| Published ids | Never renamed, reused or deleted; a retired node points to its replacement (not yet in the schema) |
| Package version | Patch: text and media. Minor: added content. Major: changed structure, needs a migration. A save loads under the same major at its version or higher; new flags start at their initial values and new open threads open. A case migration can repair saves within a major too |
| Format version | Ordered pure migrations from N to N+1 (`saveMigrations`). Format 2 added the run id of ADR 0003; a format 1 save plays on but its run does not count |
| Failure | An unreadable or unmigratable save is kept and the player is told. It is never silently reset; starting over is an explicit call |

`SaveCodec` is pure and part of the core. The file store is a separate library, `package:detective_engine/save_files.dart`, the only one that uses `dart:io`; details are in the [engine README](../packages/engine/README.md#saves).

A package declares the engine range it supports. The app refuses a package outside the range and explains why.

## Purchases
The first store version sells nothing: no flavor has a billing SDK, only the Kotlin interface that names the store. The rest of this section is the plan for later.

- `BillingPort`: list products, buy, restore, stream of purchase updates. The engine only sees "case unlocked: yes or no".
- The mock provider simulates success, cancel, failure, pending, duplicate and refund.
- Myket documents a server endpoint that verifies a purchase token [1]. Bazaar's verification runs through its developer API with server-held credentials [2]; its exact contract is still to be confirmed from its official documentation.
- Verification credentials cannot live in the app, so Phase 3 needs one small server function. That is the only planned backend and needs cost approval.
- A verified purchase becomes a signed entitlement stored on the phone, so a bought case works offline. Refunds apply at the next online check.

## Locked cases
[ADR 0004](adr/0004-case-unlock.md). `access.json` of the build says which
bundled cases need a rewarded ad; case 1 never does. `packages/billing` holds
the pure Dart port `RewardedAds` and its mock, the engine's `UnlockFiles` stores
what was opened, and `app/lib/access/` joins them in `CaseAccess` for the
screens. As a draft, bazaar and myket have Adivery's SDK, as the adtest test
build does; mock has a stand-in. Nothing of the SDK runs before the player
accepts an ad for a locked case.

## Delivery
- The free case ships inside the APK. Paid cases download as signed archives with a hash check.
- **This repository is public.** Case 1 is public by decision ([ADR 0002](adr/0002-public-repository.md)). Every later case, free or paid, lives in private storage from its first commit. How it builds and is tested against this repository: [private cases](private-cases.md).
- Large media stays out of Git; choose storage when the first real media exists.

## New games from the same engine
A game = app configuration (name, id, store products) + theme + list of scenario packages. No engine change.

## Repository structure
```
app/                 Flutter app: screens, themes, flavors           (Phase 1)
packages/engine/     Pure Dart engine and save migrations            (Phase 1)
packages/bundled_cases/  List of the cases a build bundles           (Phase 1)
packages/billing/    Ports and mocks; later Bazaar and Myket adapters
packages/analytics/  Port and no-op implementation                   (Phase 3)
scenarios/<case>/    case.json, locales/, assets/ (case 1 only; later cases are private)
schema/              Scenario JSON Schema
tools/validator/     Command-line validator and tests
docs/                Decisions, authoring, design, testing
.claude/agents/      Five Sonnet 5.6 development agents
```

## Sources
1. [Myket: verifying in-app purchases on the server](https://myket.ir/kb/en/pages/verification-of-in-app-purchases-on-the-server)
2. [cafebazaar-purchase-validator](https://app.unpkg.com/cafebazaar-purchase-validator@1.0.10/files/README.md), a third-party client showing the credentials involved
