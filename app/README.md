# game_app

Technology proof for the client (see `docs/adr/0001-client-technology.md`).
All text in it is invented sample text.

## Toolchain

Flutter 3.50.4 (Dart 3.14.4), JDK 17.0.16+8 (Temurin), Gradle 9.5.0,
Android Gradle Plugin 9.3.1, Kotlin 2.4.20, compile and target SDK 36,
build tools 36.0.0, NDK 28.2.13676358, minimum Android 7.0 (API 24).
`tool/install_flutter.sh DIR` installs the pinned Flutter on Linux.

## Run, test, build

Run from `app/`. Building needs an Android SDK.

    flutter pub get --enforce-lockfile
    dart format --output=none --set-exit-if-changed .
    flutter analyze
    flutter test
    python3 -m unittest discover -s ../tool

| Store | Run on a phone | Build |
|---|---|---|
| mock (default) | `flutter run --flavor mock` | `flutter build apk --release --flavor mock --split-per-abi` |
| Cafe Bazaar | `flutter run --flavor bazaar` | `flutter build apk --release --flavor bazaar --split-per-abi` |
| Myket | `flutter run --flavor myket` | `flutter build apk --release --flavor myket --split-per-abi` |

APKs appear in `build/app/outputs/flutter-apk/`. Check one with
`python3 ../tool/check_apk_billing.py bazaar <apk>`.

The bazaar flavor downloads from jitpack.io and the myket flavor from
maven.myket.ir. No flavor makes a purchase or holds a store key. Release
builds use the throwaway debug key; a real key never goes in the repository.

Golden images: after an intended visual change, run
`flutter test --update-goldens test/golden_test.dart` and look at the PNGs.

A date or phone number with hyphens (2026-12-29) after Persian letters is
reversed by the standard Unicode direction rule. Message bubbles fix this only
when drawing (`lib/display_text.dart`); stored text is unchanged. Other screens
must call the same helper.

CI also installs the mock APK on emulators (API 24 and 27), cold starts it five
times and runs the benchmark (`tool/emulator_smoke.py`). The `emulator-api...`
artifact holds the log, screenshots and report. It proves compatibility only,
not performance.

CI stamps each build with its commit: `--dart-define=GIT_SHA=<full SHA>`. A
build without it can never report PASS.

## Smoke test on any current phone

This checks that the app works. It does **not** measure whether it is fast
enough: on a newer phone the result is normally `NOT ELIGIBLE`, and that is
expected.

1. Install the app (steps under **Install** below). Most current phones need the
   `arm64-v8a` file.
2. Open **Game One**. The home screen should appear without a crash.
3. Tap «باز کردن گفت‌وگو» and read some messages. Persian letters should be
   joined, and numbers, times and English words in the right order.
4. Tap «شروع آزمون سرعت» and do not touch the phone for about 35 seconds.
5. On the report screen tap «کپی گزارش», paste it into a message and send it,
   with the phone's exact model and advertised RAM, and anything that looked
   wrong.

## Measuring on a phone (no computer or cable needed)

Use a real phone with Android 7.0 to 8.1 and 2 GB of memory. We have none now;
one must be borrowed before any store release. The exact rules are in ADR 0001.

**Install**

1. On GitHub, open the repository, then **Actions**, then the latest green
   **android** run. You must be signed in to download.
2. Under **Artifacts**, download **apk-mock-** (the long code after it is the
   commit) and unzip it.
3. Most phones need the file with `armeabi-v7a` in its name. Newer 64-bit
   phones use `arm64-v8a`. If one refuses to install, try the other.
4. Open the file on the phone and allow installing from this source if asked.
   If an older copy refuses to update, uninstall it first.

**Before measuring:** charge above 50%, turn off battery saver, close other
apps and wait a minute.

**Five cold starts** (the app records them itself)

1. Close the app completely: phone Settings, Apps, Game One, **Force stop**.
2. Open Game One from its icon in the app list.
3. Wait until the home screen shows «راه‌اندازی‌های ثبت‌شده». The number there
   should grow by one each time.
4. Repeat steps 1 to 3 until it shows «۵ از ۵». Only the last five count.

«این بار راه‌اندازی سرد نبود» means the app was not fully closed: force stop
again. «(نامطمئن)» means the phone started the app unusually slowly or in an
unusual way: do more cold starts until the last five have no such mark, and
tell us that it happened.

**Benchmark** (right after the fifth start)

1. Tap «باز کردن گفت‌وگو», then «شروع آزمون سرعت».
2. Do not touch the phone for about 35 seconds. The list scrolls by itself.
   Do not leave the app or let the screen turn off. If you do, the app says the
   run is invalid: start it again.
3. On the report screen tap «کپی گزارش».
4. Paste it into a message, add the phone's **exact model** and **advertised
   RAM** (from the box or the maker's page), and send it. The report only shows
   usable memory, which is lower.

**The result at the end of the report** (send the report whatever it says)

- `PASS`: every limit was met on a suitable phone.
- `FAIL`: the app missed a limit.
- `N/A`: something could not be measured, for example fewer than five cold starts.
- `INVALID`: the measurement itself is broken or incomplete. Run it again.
- `NOT ELIGIBLE`: this phone or build cannot decide the question (newer Android,
  more memory, an emulator, a debug build). The lines under it say why.
