# ADR 0004: Opening a locked case with a rewarded ad

Status: proposed.

## Decision
The owner decided: case 1 is free without ads; another bundled case can be
locked and is opened, for good on this phone, by watching one rewarded ad to the
end. This step has the contract and a mock only: no SDK, no internet permission,
no payment.

- **What is locked** is `access.json` in `packages/bundled_cases`. It belongs to
  the build, not to a case, so it changes no case version, rubric or save.
- **Only `earned` unlocks.** A provider gives earned, dismissed, unavailable or
  failed, once. The first deciding callback or timeout wins; later ones are
  ignored. One ad at a time.
- **A callback counts for its own attempt only.** A real adapter reports through
  `AdAttempts`, naming the placement and the token of the attempt its listener
  was made for. A late callback of an earlier attempt or of another placement,
  also a reward, opens nothing.
- **The unlock file** (`unlocks.json` and backup, format 1) holds case id and
  method, nothing else. Written atomically like the profile; a newer format is
  neither read nor overwritten. A file with an id that is not a case id, a method
  other than `rewarded_ad` or any other shape is damaged as a whole: it opens
  nothing, the backup is used and it is kept. A new method needs a new format. Deleting the profile keeps it.
- **No lockout.** A case with any save file, also a damaged or set-aside one, is
  open. If the write after a watched ad fails, the case is open while the app
  runs, the write is retried and no second ad is asked for.
- **A missing `access.json` locks nothing**, as before it existed.
- **A wrong one** (not JSON, other version or kind, unknown id) fails the build
  checks. Should it reach a phone, nothing crashes and no ad is offered: only
  cases unlocked or played before open, and the others show a problem. That
  includes case 1 on a new install, because the engine has no notion of a free
  case and guessing could unlock a locked one.
- **Store builds cannot lock** until their flavor has a real provider
  (`tool/check_access.py`). The mock flavor's provider is a stand-in screen
  that says it is not an ad, chosen only in `app/lib/access/ads.dart`; the fake
  provider is for tests.

## Consequences
- Unlocks are lost with the app's data or a reinstall: saves are outside
  Android's backup.
- A kill between the reward and the write loses that ad.
- The file is checksummed, not signed. A rooted phone can edit it.
- A real ad SDK needs the internet permission, a privacy notice and the owner's
  approval, in a later decision.

## Before a real provider
Nothing here is chosen or installed. All of it needs the owner's approval first.

- One network only, pinned to an exact version. No user id, profile data, location
  or phone state goes to it. The merged manifest is checked for every permission.
- The ad starts only from the player's own tap on a button that says so, and can be
  closed. Never at start-up or inside a case. The reward is for watching, never for
  installing an app.
- Myket: ads for apps that Myket carries may lead only to Myket
  ([its rule](https://myket.ir/docs/publishing-rules/publishing/advertising-content/)).
  The network must guarantee that, and the age category, for the Myket flavor.
- Bazaar's rules on ads could not be read yet. They are not confirmed.
- The store text ("no ads", "no internet") and the privacy notice change in the same
  release.
- Checked on API 24 and 27: offline, no ad available, closed early, 16 KB pages and
  each APK under 20 MB.
