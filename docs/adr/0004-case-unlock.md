# ADR 0004: Opening a locked case with a rewarded ad

Status: proposed.

## Decision
The owner decided: case 1 is free without ads; another bundled case can be
locked and is opened, for good on this phone, by watching one rewarded ad to the
end. The first step had the contract and a mock only: no SDK, no internet
permission, no payment. A real SDK is now tried in a test build, and put in the
two store flavors as a draft that cannot be signed without real ids (below).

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
- **A store build may lock only if its flavor has a real provider**
  (`tool/check_access.py`): bazaar and myket, in the draft below. The mock flavor's provider is a stand-in screen
  that says it is not an ad, chosen only in `app/lib/access/ads.dart`; the fake
  provider is for tests.

## Consequences
- Unlocks are lost with the app's data or a reinstall: saves are outside
  Android's backup.
- A kill between the reward and the write loses that ad.
- The file is checksummed, not signed. A rooted phone can edit it.
- A real ad SDK needs the internet permission, a privacy notice and the owner's
  approval, in a later decision.

## Adivery, in the test build
The owner approved Adivery for a test. Flavor `adtest` (`ir.gameone.game_app.adtest`)
is no store build: debug-signed, Adivery's published test ids, never published
(`tool/sign_release.py` refuses it), no account and no cost. mock has no ad SDK
and no internet permission. It may lock cases like the mock. What follows about
the SDK holds for bazaar and myket too.

- `com.adivery:sdk:4.10.1` directly, not its Flutter plugin, which would be in every
  flavor. Its file and what it adds are pinned by SHA-256 in the Gradle build.
- Nothing of it runs before the player has agreed: `configure` is called on the first
  `load`, after the app's consent sheet.
- Removed from its manifest: `AD_ID`, the exported uninstall receiver, the exported
  deep link activity (it opens any address handed to it) and the crash address
  entry. Google's advertising id is turned off. No user id, location or phone state.
- What still leaves the phone when it starts: the list of installed apps (all that
  are not part of the system; from Android 11 only those Android lets the app see),
  model, Android version, screen, carrier, the installer, and the game's version and
  install time. The server also sees the IP address. The consent sheet says so.
- The SDK's crash reporter (Sentry) cannot be switched off here: whether it runs and
  where it sends is in Adivery's server answer.
- It fetches the next ad by itself after one is closed and retries after a failure,
  after pauses that grow to 20 s, until the app ends. There is no public switch for
  that.
- The SDK reports a rewarded ad as loaded while its video is still downloading. A
  video it cannot open makes its error listener replace the view inside
  `surfaceCreated`, on which `SurfaceView` before API 26 crashes. Its video layout
  is given our `VideoView` subclass (a public `LayoutInflater` factory, set on the
  SDK's ad screen alone), which posts that listener. It also opens the video only
  once the file is whole (an MP4's boxes fill it; else its size is unchanged for
  12 s), for at most 25 s: a black screen with the SDK's own controls, which Back
  leaves. After that the video counts as failed. Probes in the adtest build check
  this with our own two-second video (`tool/emulator_adtest.py`).
- Whether the ad was watched is decided by the SDK's web page, served by Adivery,
  so its `rewarded` alone unlocks nothing: every video of the ad must also have
  completed, by completion or by the SDK's own "at most a second left", without an
  error. If the ad screen was not seen or had a video view that is not ours,
  nothing unlocks. An ad with no video unlocks on the SDK's word alone. This
  depends on how SDK 4.10.1 is built: check it again at every update.
- **At most one real ad per process.** The SDK hands an event to the newest
  listener of the placement, whichever ad it is about, so after a second `show` a
  late close of the first could not be told from the second's own, and could stand
  for a close that was never heard. Native code therefore marks the process just
  before `show` and from then on refuses `load` and `show`, over a recreated
  activity or engine; `load` answers `spent`. A load that failed before any show
  can be repeated. A try that earns nothing after that, and every later try,
  unlocks nothing and says to close the game fully and open it again; no consent
  is asked once the app knows, and no button that cannot work is left. Case 1 and
  the case list work as before. The stand-in ad of the mock flavor has no such
  limit.
- The SDK may report the one ad's close more than once. So every close is
  collected until 1 s after the ad screen is finished, and decided once: rewarded
  only if all say so. With no close or no finished screen nothing unlocks.
- Once the player agreed, the ad part stays active until the app is closed. The
  consent sheet says so; declining later in the same run shows no new ad but does
  not stop the SDK.

## Adivery, in the store flavors: a draft
Not approved for release: no real id, no merge, no production build.

- bazaar and myket share adtest's SDK, pins, manifest removals and native code
  (`app/android/app/src/ads/`). Both have INTERNET and ACCESS_NETWORK_STATE. The
  probe, its video and the test panel stay in adtest.
- Each store's app id and rewarded placement are build inputs from
  `ads.properties` of the private folder ([private cases](../private-cases.md)),
  never part of this repository. Without them the APK holds a placeholder with
  which nothing of the SDK runs.
- `tool/sign_release.py` refuses a placeholder, a test id, other ids than the
  file's, and a private build that does not lock every case but case 1.
- So the APKs of public CI cannot be signed, also one with case 1 alone.
- The SDK starts only after the player accepts an ad for a locked case. A build
  that locks nothing never starts it, but it has the internet permission.

Open before any release: consent wording and the installed-app list, the crash
reporter, the privacy notice and store text, the Myket and Bazaar rules, real
ids, and the checks on a real phone.

## Before a release with a real provider
The draft above is not approval. All of this needs the owner's approval first.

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
