# First store release: plan

- Status: draft, 2026-12-31. The owner made the decisions below. Nothing is released: no production signing, no real ad SDK in a store build, no upload. Those wait for the privacy points, the tests and the owner's key.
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

## Open
- Support email.
- Age rating. The proposal is 12+. Adivery says its SDK is not suitable for child-directed games. **The owner must check that 12+, and the rating each store gives, fit that rule.**
- Whether Myket needs an electronic id for this content (6.20 below).
- Where the [privacy policy](store/privacy-policy.fa.md) is published, if a panel asks for a link.
- Adivery's answers on the installed-app list and its end page.

## Packages and signing
| File, built once per store | Version code |
|---|---|
| armeabi-v7a | build number + 1000 |
| arm64-v8a | build number + 2000 |

- Bazaar lists only these two ABIs and requires the arm64 code to be higher [2]. The x86_64 APK is for emulators only.
- Android updates an app only with the same id, the same certificate and a higher version code. So one store's app can update the other's, and the saved game stays. This is not yet tested with store builds.
- A player must not be told to uninstall. That deletes the saved game and the unlock of case 2.
- Bazaar does not keep the developer's key [3]. **A lost key means no update ever again.**
- The release key is new and separate from the mock key. The owner makes it offline, keeps two backups and tests one ([release signing](release-signing.md)). It never reaches GitHub.
- We upload APKs, not an App Bundle.
- **A build that holds case 2 is never made in this repository's Actions.** Its logs and artifacts are public ([private cases](private-cases.md)). The release build comes from the private store build path.
- The mock app has another id and stays beside the store app. Its saved game does not move.

## Order of work
1. Review and merge the store id, the signing guard and the Adivery test build.
2. Finish the private store build path. Test it with both cases and test ids.
3. Settle the privacy points: Adivery's answers, the policy, the support email, the age rating.
4. The owner makes the key and gets the production ids. The owner and Dot give the go for production ids.
5. Turn the provider on in store builds. Record both cases as published. Make the final build.
6. Test the final build.
7. Dot reviews the exact commit. The owner approves the exact files by SHA-256. Upload to both stores.

<a id="checklist-for-the-first-bazaar-release"></a>

## Checklist

State on 31 December 2026, as reported for open work. "Open" means not merged.

| Item | Who | State |
|---|---|---|
| Store application id `ir.baazistudio.lastvisit` | Engineer | done (PR 57) |
| Signing guard for locked and private cases | Engineer | PR 58 open |
| Adivery in a test build | Engineer | PR 56 open |
| Private store build path | Engineer | in work |
| Real provider in store builds, with production ids | Engineer | blocked: needs the owner's and Dot's go |
| Publish records for both cases, before the release build. The record of case 2 stays private | Engineer | not done |
| Final build of both stores from one build number | Engineer | not done |
| Emulator upgrade test under the store id (API 24 and 27) | Engineer | not done |
| Install test: Bazaar over Myket and Myket over Bazaar, with a saved game and an unlocked case 2 | Engineer | not done |
| Final build: permissions read from each APK, under 20,000,000 bytes each ([ADR 0004](adr/0004-case-unlock.md)) | Engineer | not done |
| Unlock tests: offline, no ad, closed early, declined (API 24 and 27) | Engineer | not done |
| [16 KB pages](testing/release-devices.md), again on a build with the ad SDK | Engineer | passed at `a93cb77b`, without an ad SDK; repeat |
| Debug symbols of the release build [kept](release-signing.md#keep-the-debug-symbols) | Owner | not done |
| Production app and placement ids at Adivery, shared privately, never in the repository | Owner | waiting |
| Adivery's answer on the installed-app list and on its end page | Owner | waiting |
| Myket developer account and titles | Owner | registered; profile review in progress |
| Bazaar developer account | Owner | not reported |
| Support email | Owner | waiting |
| Release key, two backups, one tested | Owner | waiting |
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

Myket's published rule on ads: ads for apps that Myket carries may lead only to Myket [6]. Whether Adivery guarantees this, also on its end page, is not confirmed.

## Not verified
- The Bazaar pages were not opened again. Myket's contract and panel were not read.
- Adivery's behaviour comes from reading SDK 4.10.1 and its policy [7]. It was not measured in our final build.
- The states of the pull requests are as reported on 31 December 2026.

## Sources
1. [Package name](https://developers.cafebazaar.ir/en/guidelines/build-app/package-name)
2. [Several packages in one release](https://developers.cafebazaar.ir/en/guidelines/features/device-specification)
3. [App bundle and signing](https://developers.cafebazaar.ir/en/guidelines/app_bundle/)
4. [Publishing rules](https://developers.cafebazaar.ir/en/app-publish-guidelines/app-publish-guidelines-print/)
5. [Developer panel](https://developers.cafebazaar.ir/en/guidelines/developer-panel-guideline/guideline/)
6. [Myket: advertising content](https://myket.ir/docs/publishing-rules/publishing/advertising-content/)
7. [Adivery privacy policy](https://docs.adivery.ir/privacy-policy)
