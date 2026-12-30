# ADR 0003: Local player profile and scores, online ranking later

- Status: proposed, 2026-12-30. The Product Owner asked for player profiles and rankings, then decided that this version has no server. Online ranking is a later update.

## Decision
- This version keeps one profile, its finished cases and its scores **on the phone only**. No account, network call, server or cost.
- The app never shows a global rank, other players or sample rivals. It shows "your record", nothing that looks like a leaderboard.
- The data is written now in a form a later server can check, so records made today are not lost or ambiguous.

## Data
Profile, one file in the app's own directory:

| Field | Rule |
|---|---|
| `player_id` | Random (UUID v4) made on the phone. Not derived from the device, and never shown |
| `nickname` | Optional, chosen by the player, up to 24 characters. The screen says not to use a real name |
| `created_at` | Local display only |

One result per finished run, append only:

| Field | Why |
|---|---|
| `run_id` | Random, given when a run starts. Makes recording, and later sending, idempotent |
| `case_id`, `case_version` | A score belongs to one version of a case |
| `rubric_version`, `rubric_sha256` | The hash covers the canonical `scoring` block, so an unannounced change is visible |
| `engine_version` | Replay is only promised for the same version |
| `ending_id`, `sections`, `total` | Whole numbers; the total is 0 to 100 |
| `status` | `ranked` or `unranked`, with a reason |
| `finished_at` | Phone clock: for display, never for ranking |

`run_id` lives in the save envelope, not in the game state, so the engine stays free of randomness. That makes save format 2 and the first format migration. A format 1 save gets no `run_id` and stays playable.

## What counts
A run is `ranked` only if it was played from start to ending on one case version and one engine version, that version has a `scoring` block, and its history replays to its state. The journal already records a version change (`base`).

- A run started on 0.3.1 is `unranked`, finished or not: later clues could not be found in it. The screen says «برای این نسخه امتیاز رقابتی ثبت نشده» and the save is kept.
- The same holds for a run that crosses any later update, a patch included.
- The score uses only what happened before the accusation, the accusation, and reaching the ending. Anything learned afterwards, such as a confession, adds nothing.

## Personal record
| Figure | Rule |
|---|---|
| Best of a case | Highest ranked total under the current rubric. Results under an older rubric stay in the history, marked with their version |
| Total | Sum of the best of each case. Replaying never adds up |
| Average | Mean of the bests, shown from 3 cases on; before that "after 3 cases" |
| Equal scores | The earlier result stays the record |

With one case today, only the best and the history have content.

## Failure and deletion
- Files are written like saves: temporary file, flush, rename, backup. An unreadable file is kept and reported, never reset.
- A result is recorded when the ending is reached and checked again when a finished save is opened, so a kill in between loses nothing and `run_id` prevents a second entry.
- "Delete my profile" removes the profile and the results after confirmation. Saves are separate and say so.
- Both files go in Android's no-backup directory, next to the saves: not in cloud backup or device transfer, and gone when the app is removed.

## Later: online ranking
Needs the Product Owner's approval of the service, its cost and the privacy text. Direction only:

- The app would send `run_id`, versions, rubric hash and the **action list**, not a score. The server replays it on the same engine and package and computes the score itself. The engine is pure Dart, so it can run there; private packages stay on the server.
- Sending the same `run_id` twice changes nothing.
- **Limit of trust:** replay proves that the actions give the score. It cannot prove that a person found the answers alone, or stop someone copying a solution. Case 1's solution is public (ADR 0002), so its ranking can only be for fun.
- Offline results are untrusted until replayed. A local record is never uploaded without the player's consent.
- Ranking per case, total and average use the rules above, compared only within one rubric. Ties share a rank.
- An online identity, public nickname moderation and account deletion are decided then. `player_id` alone is not a login.

A `ResultSync` port with a mock is **not** built now: nothing would call it. The result record is the contract.

## Consequences
- Save format 2, a results store and a profile screen are new code; the engine only gains pure scoring.
- Changing a rubric means a new case version. Old bests are not converted.
- [Privacy](../privacy-and-risks.md) must be updated: a player id and nickname are stored on the phone and are not sent.
