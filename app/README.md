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

A date written with Latin digits and hyphens (2026-12-29) is shown reversed
after Persian letters. This is the standard Unicode direction rule. Wrap it in
U+2066 and U+2069, or write it with Persian digits and slashes.

## Measuring on a phone (no computer or cable needed)

Use a real phone with Android 7 or 8 and 2 GB of memory.

**Install**

1. On GitHub, open the repository, then **Actions**, then the latest green
   **android** run. You must be signed in to download.
2. Under **Artifacts**, download **apk-mock** and unzip it.
3. Most phones need the file with `armeabi-v7a` in its name. Newer 64-bit
   phones use `arm64-v8a`. If one refuses to install, try the other.
4. Open the file on the phone and allow installing from this source if asked.
   If an older copy refuses to update, uninstall it first.

**Before measuring:** charge above 50%, turn off battery saver, close other
apps and wait a minute.

**Five cold starts**

1. Close the app completely: phone Settings, Apps, Game One, **Force stop**.
2. Open Game One from its icon in the app list.
3. Write down the number after «زمان راه‌اندازی سرد» (milliseconds).
4. Repeat steps 1 to 3 until you have five numbers. Sort them; the third one
   is the median. It passes at 3000 or less.

If it says «در دسترس نیست», force stop and open it from the icon again. If
that keeps happening, write that down: it may mean the start is very slow.

**Benchmark**

1. Force stop and open the app from its icon.
2. Tap «باز کردن گفت‌وگو», then «شروع آزمون سرعت».
3. Do not touch the phone for about 35 seconds. The list scrolls by itself.
4. On the report screen tap «کپی گزارش».
5. Paste it into a message, add the five cold start numbers, and send it.

A `N/A` result means something could not be measured; send the report anyway.
