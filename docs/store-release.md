# First store release: proposal

- Status: proposed, 2026-12-30. Nothing here is done: no release key, no upload, no publication. Each of those needs the Product Owner's approval.
- Scope decided by the owner: Cafe Bazaar first, free, offline, no ads, no purchases. Myket later.
- Bazaar rules below come from its developer pages [1-5], read on 30 December 2026 through a stored copy. Myket's publishing pages could not be read: confirm those points in its panel.

## Decisions for the owner
| # | Question | Proposal |
|---|---|---|
| 1 | Application id | `ir.<domain>.<game>`, on a domain the owner holds. The current `ir.gameone.game_app` is a placeholder. The id must name the game, not one case, because later cases go in the same app |
| 2 | Store name and icon | The owner chose the name «آخرین بازدید» and icon B (`docs/store/art/`); the app and the launcher use them. Bazaar refuses a name similar to an existing one, so search it first |
| 3 | Support email | Required by Bazaar and public. Not the account's own address |
| 4 | Who makes and keeps the release key | The owner, on their own computer (see below) |

The id cannot be changed after the first release: a new id is a new app, without its users, rating or saved games.

## Signing
- Android updates an app only if the new APK has the **same id, the same certificate** and a higher version code. Bazaar does not keep the developer's key, so **losing it means no update ever again**.
- The release key is new and separate from the mock key: another file, another password, another place. The mock key has been in CI and signs test builds; it must never sign a store build.
- The owner makes it offline and keeps two backups in different places, one outside the computer, and tests that one of them opens.
- Proposal for the first release: CI builds the APK unsigned or with its throwaway key, and the owner signs it locally with a script that first checks the APK's build commit and the key's fingerprint and prints the checksum before and after ([release signing](release-signing.md)). The key never reaches GitHub. Signing in CI can be decided later.
- We upload APKs, not an App Bundle: a bundle for Bazaar needs its own signing tool, and gains little for an app split by ABI already.

## Packages for one release
| File | Version code |
|---|---|
| armeabi-v7a | build number + 1000 |
| arm64-v8a | build number + 2000 |

Bazaar's page lists only these two ABIs and requires the arm64 code to be the higher one, which it is. The x86_64 APK stays for emulators.

## Bazaar and Myket on one phone
| | Same id and key in both (proposed) | Different ids |
|---|---|---|
| Second store's app over the first | Updates it if its version code is higher; the saved game stays | Installs beside it: two icons, two saved games |
| Lower or equal version code | Not a normal update. The player must not be told to uninstall: that deletes the saved game | Does not apply |
| Different key | Android refuses the install | Does not apply |

So both stores must get the **same version code for the same release**, from one build number counter. This has not been tested with store builds. The test: install Bazaar 1, play to the middle, install Myket 2 over it, finish, and the reverse. `upgrade_check.py` already does this for the mock builds.

The mock app has another id (`.mock`), so it stays beside the store app and its saved game does not move to it.

## Work before the first upload
1. Done in branch `phase-1/store-build-without-billing`: no flavor has a billing SDK. Bazaar may refuse extra permissions, and an app that sells nothing should ask for none.
2. Done in the same branch: CI reads each finished APK (`tool/check_apk_manifest.py`, `tool/check_apk_billing.py`) and fails on a wrong id or build commit, a debuggable or test-only app, any permission but the one androidx adds for itself (so no `INTERNET` or billing), or a trace of a store SDK.
3. Final name, icon, label and at least one screenshot, without spoilers.
4. The save test above on the store flavor, on API 24 and 27, and one real arm64 phone.
5. ADR 0001 check 2 on a 2 GB phone, the 16 KB page check, and the debug symbols kept outside CI ([roadmap](roadmap.md)).
6. About 5 people who do not know the story have played it.
7. Dot reviews the exact commit; the owner approves the exact file by its SHA-256.

## Panel
Needed: APKs, category (cannot be changed later), specifications form, name, description, support email, icon, at least one screenshot. The page does not give picture sizes or an age rating question; read them in the panel. The price of a free app cannot be changed after release, so **ask Bazaar whether in-app purchases can still be added later** before publishing it as free.

Review takes up to 3 working days, and Thursday, Friday and holidays do not count. 31 December 2026 is a Thursday, so a file sent then or on Friday is not looked at before Saturday 2 January and may be published as late as the middle of that week.

## Checklist for the first Bazaar release

State on 30 December 2026. "Done" means written and tested here, not reviewed or
run on a real device unless it says so.

| Item | Who | State |
|---|---|---|
| Store build without billing, checked by CI (work 1 and 2 above) | Engineer | done |
| Application id (decision 1) | Owner | waiting for owner |
| Store name, launcher label and icon (decision 2) | Owner | waiting for owner |
| Support email (decision 3) | Owner | waiting for owner |
| Description, category, specifications form ([Panel](#panel)) | Owner | waiting for owner |
| Screenshots without spoilers | Owner | waiting for owner |
| Bazaar's answer on adding purchases later ([Panel](#panel)) | Owner | waiting for owner |
| Signing script and [its guide](release-signing.md) | Engineer | done |
| Each case's version [recorded as published](scenario-authoring.md#published-versions) and merged, **before** the release build (the signing script refuses otherwise) | Engineer | not done |
| `main` is protected on GitHub: pull requests only, checks required, no force push. **It is not protected today**, so a direct push can bypass every check, the one for published versions too | Owner | waiting for owner |
| Release key, two backups, one tested | Owner | waiting for owner |
| `arm64-v8a` package of the release commit, signed | Owner | waiting for owner |
| `armeabi-v7a` package of the release commit, signed | Owner | waiting for owner |
| `release-checksums.txt` and certificate fingerprint recorded | Owner | waiting for owner |
| Debug symbols of that run [kept](release-signing.md#keep-the-debug-symbols) outside CI, private and backed up | Owner | waiting for owner |
| Save test on the store flavor (work 4) | Engineer, owner's phone | waiting for test |
| [2 GB Android 7 or 8 phone](testing/release-devices.md) (ADR 0001 check 2) | Owner borrows one | waiting for test |
| [16 KB pages](testing/release-devices.md), run on an emulator (`page-16k`), for the release commit | Engineer | passed at `a93cb77b`; repeat for the release commit |
| Playtest by about 5 new people (work 6) | Owner | waiting for test |
| Review of the exact commit | Dot | waiting for test |
| Approval of the exact files by SHA-256, then upload | Owner | waiting for owner |

The two packages come from the `apk-bazaar-<commit>` artifact of that commit's
`android` run; how to download and sign them is in
[release signing](release-signing.md). The `x86_64` APK in it is not uploaded.

## Myket's panel contract, if ads are added
Rows our reviewer gave from the contract in Myket's panel. To be checked with the
current contract before any store build with ads.

| Row | What it asks |
|---|---|
| 6.9 | Payments for digital services go through Myket, if an ad or content leads to buying them. A reward for watching an ad is not a purchase. |
| 6.10 | Only the permissions that are needed, and clear notice and consent for personal data. |
| 6.20 | The electronic id of digital content from the Ministry of Culture. |
| 6.22 | Updates on Myket at the same time as on other stores, or before. |

## Sources
1. [Package name](https://developers.cafebazaar.ir/en/guidelines/build-app/package-name)
2. [Several packages in one release](https://developers.cafebazaar.ir/en/guidelines/features/device-specification)
3. [App bundle and signing](https://developers.cafebazaar.ir/en/guidelines/app_bundle/)
4. [Publishing rules](https://developers.cafebazaar.ir/en/app-publish-guidelines/app-publish-guidelines-print/)
5. [Developer panel](https://developers.cafebazaar.ir/en/guidelines/developer-panel-guideline/guideline/)
