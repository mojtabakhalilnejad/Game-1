# ADR 0001: Client technology

- Status: proposed, waiting for review
- Date: 2026-12-29

## Decision
Use **Flutter** for the app and **pure Dart** for the engine. The first Phase 1 task records the exact Flutter, Dart, JDK, Gradle and Android SDK versions, and CI uses the same ones. Minimum Android version: 7.0 (API 24).

## Why
The game is a text, list, image and audio interface, not a simulation. The deciding factors are Persian text quality, the two Iranian stores' billing, and a UI that looks the same on old phones.

## Comparison
"Documented" means a source below says so. "Judgment" is an engineering opinion to be tested.

| Criterion | Flutter | Godot 4 | TypeScript + Capacitor 8 |
|---|---|---|---|
| Phone-style UI | Strong: lists, sheets, text input, navigation (judgment) | Must be built from game UI nodes (judgment) | Strong: HTML and CSS (judgment) |
| Persian and RTL | Built-in RTL layout and text shaping, same on every device (judgment) | RTL supported, less proven for long mixed text (judgment) | Excellent, but depends on the phone's WebView version (judgment) |
| Android versions | API 24 to 37 supported and tested [1] | Not verified | API 24 and up [2] |
| Myket billing | Myket's own package, 2.0.1, October 2026 [3] | No package found | No package found |
| Cafe Bazaar billing | `flutter_poolakey` 2.2.0, last published about 16 months ago [4] | No package found | `capacitor-poolakey`, about 5 downloads a week [5] |
| Video | Platform player, MP4 (judgment) | Ogg Theora only in core [6] | WebView player, MP4 (judgment) |
| Offline and storage | Local files, SQLite (judgment) | Local files (judgment) | Local files, plugins (judgment) |
| Automated tests | Unit, widget, golden and integration tests in one toolchain (judgment) | Weaker UI test tools (judgment) | Strong web tools; device behavior needs extra tests (judgment) |
| APK size | Medium, about 10 MB or less per ABI before media (estimate, measure it) | Larger engine library (estimate) | Smallest (estimate) |
| iOS and web later | Both supported [1] | Both possible | Both possible |
| AI development speed | High: one typed language, fast tests (judgment) | Medium: scenes are awkward to review as text (judgment) | High (judgment) |

## Consequences
- The engine package must not import Flutter, so it runs in fast tests and could serve other clients.
- Each store gets its own Android build flavor holding only that store's billing code.
- Amended in Phase 1, task 1: both stores use their native Android SDK directly (Poolakey 2.2.0, Myket billing 2.2), behind one small Kotlin interface. Flutter packages would put both stores in every APK, and Bazaar's is ageing.
- Both SDKs come from their own Maven servers, each limited to its own package group.
- Note, 30 December 2026: the owner decided the first store version is free with no purchases, so both SDKs and their Maven servers were removed. The flavors and the Kotlin interface stay. The amendment above and check 3 below record what was built and proved before; Git history has the adapters.

## Proof required in the first Phase 1 task
**Status: check 2 is OPEN.** The owner has no Android 7 or 8 phone with 2 GB now. Check 2 must be closed on a borrowed suitable phone before any store release. Meanwhile:

- a smoke test on the owner's current phone (steps in `app/README.md`). Its result will normally be NOT ELIGIBLE, which is expected;
- a free emulator compatibility test in CI (API 24 and 27, x86_64, 2048 MB): install, five cold starts, one benchmark run, logs and screenshots. It fails on crashes and missing reports, never on speed.

Neither proves performance.

Smoke test result, 2026-12-29, commit `767e175`, reported by the reviewer: Samsung SM-F956B, Android 16, arm64, 11.4 GiB usable, 60 Hz. Installed, ran and reported; NOT ELIGIBLE, as expected. Frames over 16.7 ms and over 33 ms: 0.06% each. Lost refreshes: 0.33%. Memory: 183.2 MB. One frame took 114.1 ms and one gap 116.8 ms, both over the 100 ms limit. To do: profile that pause on the real chat screen. The limits stay as they are.

Possible cause of that pause, a **hypothesis only**: if the list had been scrolled before a run, starting it jumped back to the newest message and laid out every bubble on the way in one measured frame (202 new bubbles at 360x800 and 52 at 750x850 in a test on a computer; at most 1 in any later frame). There is no evidence that the chat was scrolled before the run above, so what caused its 114.1 ms frame is unknown, and the pause is neither explained nor fixed. The benchmark now builds a new list before the window starts, reports the time and that frame separately (in no verdict), and says where its worst frames and gap were. Still to do, on the phone: one run on a freshly opened chat and one after scrolling far up.

Test phone: a real arm device, Android 7 to 8, 2 GB of memory, release build, model and OS build named in the report. Stop and reopen this decision if any of these fails:
1. Release APK without media is 20 MB or less per ABI.
2. Performance on that phone, with a chat of 500 mixed Persian and Latin messages (exact rules below):
   - Automatic scrolling for 30 seconds, frame time as max(build, raster) from Flutter's frame timings: at most 5% of frames over 16.7 ms, at most 1% over 33 ms, none over 100 ms.
   - Cadence in the same run: at most 5% of refreshes lost, at most 1% of gaps losing two or more, no gap over 100 ms.
   - Cold start to a usable home screen: median of the last 5 recorded starts at most 3 seconds.
   - Memory (total PSS) after the scroll: at most 250 MB.
3. Both store packages compile on the pinned version, each in its own flavor, with no real purchase.
4. Vazirmatn renders half-spaces, Persian digits, times and mixed-direction text correctly in golden tests.

### Exact rules for check 2
Constants are in `Limits` (`app/lib/proof/benchmark_stats.dart`). The app applies them and prints one result with reasons. The first that applies wins: INVALID, NOT ELIGIBLE, FAIL, N/A, PASS.

- **Gaps:** differences between the vsync start times of consecutive frames. A gap loses max(0, round(gap x refresh rate) - 1) refreshes. The time from the window start to the first frame (which loses round(gap x rate)) and from the last frame to the window end also count. Total span, vsync start to raster finish, is information only.
- **Rounding and jitter:** a gap is rounded to the nearest whole number of refreshes, a half rounding up. A gap that differs from a whole number of refreshes by less than half a refresh (8.33 ms at 60 Hz, 5.56 ms at 90 Hz) counts as that number, so such jitter is tolerated; a gap of 1.5 refreshes or more loses one. There is no other tolerance.
- **Lost share:** lost refreshes over expected refreshes, which are round(measured window x rate), not the number of frames.
- **Refresh rate:** Android's `Display.getRefreshRate`, noted at the start, on every display change and at the end; the start value is used for the cadence. Flutter's `View.of(context).display.refreshRate` is not used: in the pinned engine it is resent only at start and on a configuration change, so it can miss a switch.
- **INVALID:** the app left the resumed state (the run stops and no report is made); the refresh rate changed by more than 0.5 Hz during the run, an unknown (-1), repeated or non-increasing frame number or vsync time; recorded frames span under 95% of 30 s; or timings are missing for more than 5% of the frames the engine began. Frame numbers need not be consecutive: the engine also numbers vsyncs that begin no frame. A frame the app never began is therefore a lost refresh (FAIL), while a begun frame with no timing is missing data.
- **NOT ELIGIBLE:** not a release build, an emulator (heuristic), not an arm device, not API 24 to 27, more than 2 GiB of usable memory, or no full commit SHA. Unknown counts as not eligible.
- **Memory ceiling:** Android reports usable memory (`MemoryInfo.totalMem`), which is below the advertised RAM. A 2 GB phone is therefore under 2 GiB, while a 3 GB phone would have to keep about 850 MB (over a quarter) from Android to get under it, far more than we expect of any phone (judgment). The report labels the figure "usable" and asks the tester for the exact model and advertised RAM as a cross-check.
- **N/A:** unknown refresh rate, no frames, no memory figure, or cold start not decided.
- **Cold start:** launcher starts of a new process, stored on the phone per commit. A start whose activity follows the application by more than 1 s is stored as uncertain. PASS or FAIL only when the last 5 are all certain; otherwise N/A.

## Rejected
- **Godot:** good engine, wrong strengths. We would rebuild a phone UI and both billing plugins.
- **Capacitor:** the closest alternative, and the first fallback. Rejected because behavior varies with the installed WebView and both store plugins would be ours to maintain.

## Sources (read 2026-12-29)
1. [Flutter supported platforms, 3.50](https://docs.flutter.dev/reference/supported-platforms)
2. [Capacitor support policy](https://capacitorjs.com/docs/v8/main/reference/support-policy)
3. [myket_iap changelog](https://pub.dev/packages/myket_iap/changelog)
4. [flutter_poolakey](https://pub.dev/packages/flutter_poolakey)
5. [capacitor-poolakey](https://www.npmjs.com/package/capacitor-poolakey)
6. [Godot 4.6, playing videos](https://docs.godotengine.org/en/4.6/tutorials/animation/playing_videos.html)
