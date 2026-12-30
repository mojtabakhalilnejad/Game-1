# ADR 0003: Local player profile and scores, online ranking later

- Status: accepted, 2026-12-30; the local part is built (`packages/engine`, profile screen). The Product Owner asked for player profiles and rankings, then decided that this version has no server. Online ranking is a later update.

## Decision
- This version keeps one profile, its finished cases and its scores **on the phone only**. No account, network call, server or cost.
- The app never shows a global rank, other players or sample rivals. It shows "your record", nothing that looks like a leaderboard.
- Records made today are for the player only. They are **never imported** into a later online ranking (below).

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
| `run_id`, `player_id` | Random; the first is given when a run starts and makes recording idempotent |
| `case_id`, `case_version` | A score belongs to one version of a case |
| `rubric_version`, `rubric_sha256` | The hash covers the canonical `scoring` block, so an unannounced change is visible |
| `engine_version` | Replay is only promised for the same version |
| `ending_id`, `sections`, `total` | Whole numbers; the total is 0 to 100 |
| `hint_points` | What hints took off the sections: the total is their sum less this, at least 0 |
| `status` | `counted` or `not_counted`, with a reason. It only says whether the run counts in the player's own record. It is not a public rank |
| `finished_at` | Phone clock: for display, never for ranking |

`run_id` lives in the save envelope, not in the game state, so the engine stays free of randomness. That makes save format 2 and the first format migration. A format 1 save gets no `run_id` and stays playable.

## What counts
A run is `counted` only if it was played from start to ending on one case version and one engine version, that version has a `scoring` block, and its history replays to its state. The journal already records a version change (`base`).

- A run started on 0.3.1 is `not_counted`, finished or not: later clues could not be found in it. The screen says «این دور در کارنامهٔ شخصی شما حساب نمی‌شود» and the save is kept.
- The same holds for a run that crosses any later update, a patch included.
- The score uses only what happened before the accusation, the accusation, and reaching the ending. Anything learned afterwards, such as a confession, adds nothing.
- Hints revealed up to the accusation cost points if the rubric has `hint_cost` ([authoring](../scenario-authoring.md#scoring)). The count is taken from the replayed history.

## Personal record
| Figure | Rule |
|---|---|
| Best of a case | Highest counted total under the current rubric. Results under an older rubric stay in the history, marked with their version |
| Total | Sum of the best of each case. Replaying never adds up |
| Average | Mean of the bests, shown from 3 cases on; before that "after 3 cases" |
| Equal scores | The earlier result stays the record |

With one case today, only the best and the history have content.

## Failure and deletion
- Files are written like saves: temporary file, flush, rename, backup. An unreadable file is kept and reported, never reset.
- A result is recorded when the ending is reached, and checked again when a finished save is opened, so a kill in between loses nothing and `run_id` prevents a second entry.
- **Deleting the profile** asks first, then removes the profile, the results and the nickname, and makes a new `player_id`. Saved games stay, and the question says so. A deleted result must not come back when its finished save is opened again, so the new profile keeps the `run_id` of every save present at that moment in `closed_runs`. A run listed there still shows its report card but is never recorded. A run in progress at that moment is listed too: the new record starts with the next new run.
- Order of deletion: first write the new profile with `closed_runs`, then remove the results. Results carry the `player_id` they belong to, and those of another id are ignored and removed at the next start. So a kill in between cannot bring them back. The backups of the old profile and results are replaced or removed in the same steps, so that recovery cannot restore a deleted identity.
- **An unreadable profile file** is not a deletion: the backup is used. Without one, the app says so, keeps the bad file, and recovers what it can from the results file. It never treats this as a new player silently. `closed_runs` is lost with the profile, so recovery fails closed: it closes the `run_id` of every save present, and of runs still in memory that it knows of, except those already in the readable results, and writes the profile at once. A run started afterwards counts; an unrecorded run from before does not, even if no deletion ever happened. If the saves cannot be read, nothing is written and the problem is shown.
- If results are unreadable without a backup, only the last finished save of each case can be recorded again (none, if the profile is lost too). The screen says that earlier results are lost.
- A result whose fields contradict each other (sections and hint points against total, status or rubric), or with a rubric version below 1 or a hash that is not 64 lowercase hex digits, makes its file damaged, like a bad checksum: the backup is used, and the bad file is kept.
- The results file has format 2, which added `hint_points`; the profile file is still format 1. A format 1 results file is read with `hint_points` 0, so its totals stand, and is written as format 2 with the next result. An app from before reports a newer file and writes nothing.
- Deletion changes nothing and fails if the new profile would be too large to read again. That takes about 200,000 closed runs. A recovered profile that large is not written either, and the problem is shown.
- Both files go in Android's no-backup directory, next to the saves: not in cloud backup or device transfer, and gone when the app is removed.

## Later: online ranking
Needs the Product Owner's approval of the service, its cost and the privacy text. Direction only:

- **Results from before online ranking stay local.** A result keeps no action list, and the save that held it is overwritten when the case is started again, so a server could not replay it. The app says this when online ranking arrives. The other choice, keeping a versioned journal of every run now, was refused: it stores more about the player for a service that may never exist.
- From that version on, and only with the player's consent, a run would keep its versioned action list until it is sent. The app would send `run_id`, versions, rubric hash and that **action list**, not a score. The server replays it on the same engine and package and computes the score itself. The engine is pure Dart, so it can run there; private packages stay on the server.
- Sending the same `run_id` twice changes nothing.
- **Limit of trust:** replay proves that the actions give the score. It cannot prove that a person found the answers alone, or stop someone copying a solution. Case 1's solution is public (ADR 0002), so its ranking can only be for fun.
- Ranking per case, total and average use the rules above, compared only within one rubric. Ties share a rank.
- An online identity, public nickname moderation and account deletion are decided then. `player_id` alone is not a login.

A `ResultSync` port with a mock is **not** built now: nothing would call it. The rubric hash and versions in a result tell later versions how to show it, not how to upload it.

## Consequences
- Save format 2, a results store and a profile screen are new code; the engine only gains pure scoring.
- Changing a rubric means a new case version. Old bests are not converted.
- [Privacy](../privacy-and-risks.md) must be updated: a player id and nickname are stored on the phone and are not sent.
