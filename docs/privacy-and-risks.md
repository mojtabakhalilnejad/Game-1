# Privacy and risks

## Privacy model

### First store release
The player's text is the [privacy policy](store/privacy-policy.fa.md) (draft). The plan is in [store release](store-release.md).

- The app asks for no access to messages, contacts, files, location, camera, microphone or phone calls. All of these are simulated. It asks for no location or advertising id permission. That does not mean there are no identifiers (below).
- The game itself sends nothing: no name, no progress, no saves. It has no analytics and no purchases.
- Saved games, scores, the optional nickname, the random player id ([ADR 0003](adr/0003-local-profile-and-scores.md)) and the unlock stay on the phone. They are excluded from cloud backup and deleted with the app.
- Network use: only the rewarded ad that unlocks case 2 ([ADR 0004](adr/0004-case-unlock.md)). Case 1 needs no network. Case 2 needs none once open.
- One ad network, Adivery. No user id is set. Nothing of the SDK runs, and nothing is sent, before the player agrees on a sheet that lists the data. The sheet is shown each time.
- After that, Adivery receives: the list of installed apps (not system apps; from Android 11 only those Android lets the app see), phone model, Android version, screen, network operator, install store, app version and install time, IP address and an approximate location derived from it, SDK identifiers and cookies, ad events, and crash and diagnostics data of the ad part.
- Identifiers: the SDK has its own, and may read others, such as OAID, where the phone gives access.
- Purposes: showing ads, measuring them and finding faults.
- The data is sent encrypted (TLS) to Adivery's servers and kept there. We do not state how long it is kept.
- We found no way to turn the installed-app list off. Never claim it is off, optional or limited by us.
- After an ad closes, the SDK fetches the next one by itself until the app's process ends. Closing the screen may not be enough. It is configured only after the player agreed in that run of the app. A later refusal in the same run starts no ad, but does not stop what is already running.
- The player may ask for deletion. The request goes to Adivery, at the public contact in [its policy](https://docs.adivery.ir/privacy-policy): adivery.ads@gmail.com.
- These SDK facts come from reading SDK 4.10.1 and Adivery's policy (SDK 4.9.x onward). The store build does not have the SDK yet. Check them again on the final build.
- CI checks the permissions of each finished APK. The check must be updated for the permissions of the ad build.

### Later versions, not in this release
- Permissions: the store's billing permission for purchases. Nothing else without a recorded decision.
- No account. A random install id, resettable in settings, is the only analytics identifier.
- Analytics events: first launch, onboarding done, case start and end, chapter reached, hint used, offer seen, purchase result, crash. No free text and no device identifiers.
- Analytics is queued offline, can be switched off, and is off in development. The provider is chosen in Phase 3; it must be reachable from Iran.
- Purchase tokens go only to the verification function and are never logged.

## Risks
| Risk | Effect | Response |
|---|---|---|
| The repository is public | Free-case solution, story and code can be read or copied | Accepted by the Product Owner for case 1 ([ADR 0002](adr/0002-public-repository.md)). All later cases are private from the first commit |
| Store terms, commission and age-rating duties not confirmed | Could change price, timing or content | The stores' own pages could not be read from the development environment. Confirm from the developer panels before Phase 3 |
| Bazaar's Flutter package is ageing | Billing work grows | Proof in the first Phase 1 task; own adapter as fallback |
| Paid content copied from a phone | Lost sales | Signed entitlements and packages; accept that no offline game is copy-proof |
| Persian reads as machine-written | Players leave | Human readthrough before case 1 is final |
| Cases take longer to write than expected | Slow revenue | Measure the cost of case 2 before promising five |
| Title already in use | Rebranding | Store and trademark check before branding is final |
| Low-end phones | Bad reviews | Measured limits in ADR 0001 |
| The ad SDK sends the list of installed apps, and we found no way to stop it | Players refuse or distrust the game; a store may refuse it | Consent sheet before every ad, plain policy and store text. Declining leaves case 1 whole |
| The ad SDK's server decides the ad and the page after it | A player may be sent to another store or to unfit content; Myket's ad rule may be broken | Check Adivery's official documents and the panels, and test on the final build. Myket's rule on where ads may lead for installs stays an open check. We cannot control it from the app |
| Adivery says its SDK is not suitable for child-directed games | The rating or the listing may conflict with that rule | Never present the game as for children. The owner has 15+ in mind for the whole game. The final rating follows from both cases and the stores' rules (open) |
| No ad available, no internet or Adivery down | Case 2 cannot be unlocked | Say so on screen; case 1 is unaffected; an opened case stays open |
