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

## Proof required in the first Phase 1 task
Test phone: a real arm device, Android 7 to 8, 2 GB of memory, release build, model and OS build named in the report. Stop and reopen this decision if any of these fails:
1. Release APK without media is 20 MB or less per ABI.
2. Performance on that phone, with a chat of 500 mixed Persian and Latin messages:
   - Automatic scrolling for 30 seconds, frame time as max(build, raster) from Flutter's frame timings: at most 5% of frames over 16.7 ms, at most 1% over 33 ms, none over 100 ms.
   - Cold start to a usable home screen: median of 5 runs at most 3 seconds.
   - Memory (total PSS) after the scroll: at most 250 MB.
3. Both store packages compile on the pinned version, each in its own flavor, with no real purchase.
4. Vazirmatn renders half-spaces, Persian digits, times and mixed-direction text correctly in golden tests.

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
