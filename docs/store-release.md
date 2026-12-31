# First store release: plan

- Status: draft, 2026-12-31. The owner made the decisions below. Nothing is released: no production signing, no real ad SDK in a store build, no upload. Those wait for the privacy points, the tests and the owner's approval.
- Bazaar rules come from its developer pages [1-5], read on 30 December 2026 through a stored copy. They were not read again for this plan.

## Decided
| Topic | Decision |
|---|---|
| Stores | Cafe Bazaar and Myket, at the same time |
| Store name, icon | «آخرین بازدید», icon B (`docs/store/art/`). Bazaar refuses a name similar to an existing one, so search it first |
| Publisher | «استودیوبازی / BAAZISTUDIO» |
| Application id | `ir.baazistudio.lastvisit` in both stores. It never changes after the first release |
| Signing and versions | Same certificate in both stores. Same version codes, from one build number |
| Cases | Two. Case 1 («تابلوی نیلان») is free, without ads, and works offline. Case 2 is locked |
| Unlocking case 2 | One full watching of one rewarded ad (Adivery). It stays open on that phone and then works offline. Unlocking needs internet. Declining keeps it locked |
| Money | No purchases. No ads inside the game. Nothing else |
| Support email, production ad ids | Decided. Not written in this repository. The final values go in after the owner's approval |

## Open
- Age rating. 12+ was only an earlier proposal for case 1. For the whole game the owner has 15+ in mind. The final rating follows from the content of both cases and the stores' rules. Adivery says its SDK is not suitable for child-directed games: check the final rating against that too.
- Whether Myket needs an electronic id for this content (6.20 below).
- Where the [privacy policy](store/privacy-policy.fa.md) is published, if a panel asks for a link.
- Myket's rule on where ads may lead for installs (below).
- What the ad's end page does, and the installed-app list: settle them from official documents, checks in the panels and tests.

## Packages and signing
| File, built once per store | Version code |
|---|---|
| armeabi-v7a | build number + 1000 |
| arm64-v8a | build number + 2000 |

- Bazaar lists only these two ABIs and requires the arm64 code to be higher [2]. The x86_64 APK is for emulators only.
- Android updates an app only with the same id, the same certificate and a higher version code. So one store's app can update the other's, and the saved game stays. This is not yet tested with store builds.
- A player must not be told to uninstall. That deletes the saved game and the unlock of case 2.
- Bazaar does not keep the developer's key [3]. **A lost key means no update ever again.**
- The owner's release key exists on the owner's own computer. It is separate from the mock key and never reaches GitHub. Still to confirm: two backups, one of them tested ([release signing](release-signing.md)).
- We upload APKs, not an App Bundle.
- **A build that holds case 2 is never made in this repository's Actions.** Its logs and artifacts are public ([private cases](private-cases.md)). The release build comes from the private store build path.
- The mock app has another id and stays beside the store app. Its saved game does not move.

## Order of work
1. Review and merge the store id, the signing guard and the Adivery test build.
2. Finish the private store build path. Test it with both cases and test ids.
3. Settle the privacy points from official documents, checks in the panels and tests: the policy, the end page and the age rating.
4. The owner confirms the key backups. The owner and Dot give the go for production ids.
5. Turn the provider on in store builds. Record both cases as published. Make the final build.
6. Test the final build.
7. Dot reviews the exact commit. The owner approves the exact files by SHA-256. Upload to both stores.

<a id="checklist-for-the-first-bazaar-release"></a>

## Checklist

State on 31 December 2026, as reported. "Open" means not merged.

| Item | Who | State |
|---|---|---|
| Store application id `ir.baazistudio.lastvisit` | Engineer | merged (PR 57) |
| Signing guard for locked and private cases | Engineer | done (PR 58) |
| Adivery in a test build | Engineer | PR 56 open |
| Private store build path | Engineer | built; its PR follows |
| Real provider in store builds, with production ids | Engineer | draft in work, with a placeholder id that signing refuses. Production ids need the owner's and Dot's go |
| Publish records for both cases, before the release build. The record of case 2 stays private | Engineer | not done |
| Final build of both stores from one build number | Engineer | not done |
| Emulator upgrade test under the store id (API 24 and 27) | Engineer | not done |
| Install test: Bazaar over Myket and Myket over Bazaar, with a saved game and an unlocked case 2 | Engineer | not done |
| Final build: permissions read from each APK, under 20,000,000 bytes each ([ADR 0004](adr/0004-case-unlock.md)) | Engineer | not done |
| Unlock tests: offline, no ad, closed early, declined (API 24 and 27) | Engineer | not done |
| [16 KB pages](testing/release-devices.md), again on a build with the ad SDK | Engineer | passed at `a93cb77b`, without an ad SDK; repeat |
| Debug symbols of the release build [kept](release-signing.md#keep-the-debug-symbols) | Owner | not done |
| Production app and placement ids at Adivery, never in the repository | Owner | decided; go in after approval |
| Installed-app list and the ad's end page: official documents, panels, tests | Engineer, Owner | not done |
| Myket's rule on where ads may lead for installs | Owner, Engineer | open check |
| Myket panel | Owner | ready |
| Bazaar panel | Owner | ready |
| Support email | Owner | decided; goes in before publication |
| Release key on the owner's own computer | Owner | exists |
| Two backups of the key, one tested | Owner | to confirm |
| `main` protected on GitHub: pull requests only, checks required, no force push (not protected on 30 December; not checked since) | Owner | waiting |
| Both panels' forms ([listing](store/listing.fa.md)), privacy policy, screenshots from the final build | Owner | waiting |
| Playtest by about 5 new people | Owner | waiting |
| [2 GB phone with Android 7 or 8](testing/release-devices.md) (ADR 0001, check 2) | Owner borrows one | waiting |
| Review of the exact commit | Dot | not done |
| Approval of the exact files by SHA-256, then upload | Owner | waiting |

## Bazaar
- Needed: APKs, category (cannot be changed later), specifications form, name, description, support email, icon, at least one screenshot [4][5]. The pages give no picture sizes and no age rating question; read them in the panel.
- The price of a free app cannot be changed after release. **Ask Bazaar whether in-app purchases can still be added later.**
- Review takes up to 3 working days. Thursday, Friday and holidays do not count. 31 December 2026 is a Thursday. A file sent then or on Friday is not looked at before Saturday 2 January 2027, and may be published as late as the middle of that week.
- Bazaar's rules on ads have not been read.

## Myket
These rows were given by our reviewer. We have not read the contract. **Check each one in the current contract.**

| Row | Point | What it means here |
|---|---|---|
| 6.9 | Payments for digital services go through Myket | We sell nothing. A reward for watching an ad is not a purchase |
| 6.10 | Only needed permissions | Read the merged permissions of the final APK |
| (no number given) | Clear notice and consent for personal data | The sheet before the ad, and the policy |
| 6.20 | Electronic id of digital content from the Ministry of Culture | Owner: find out whether it applies and how to get it |
| 6.22 | Updates on Myket at the same time as elsewhere, or before | Never release to Bazaar first |

**Open check.** Myket's published rule on ads: ads for apps that Myket carries may lead only to Myket [6]. It is not confirmed that Adivery's ads and end page keep to this for installs.

## Not verified
- The Bazaar pages were not opened again. Myket's contract and panel were not read.
- Adivery's behaviour comes from reading SDK 4.10.1 and its policy [7]. It was not measured in our final build. The purposes, servers, TLS and contact address come from our reviewer's reading of the policy on 31 December 2026.
- The states of the pull requests and panels are as reported on 31 December 2026.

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
6. [Myket: advertising content](https://myket.ir/docs/publishing-rules/publishing/advertising-content/)
7. [Adivery privacy policy](https://docs.adivery.ir/privacy-policy)
