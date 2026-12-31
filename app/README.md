# game_app

The game client: the theme, the reusable right-to-left components, the session
layer, the case list, introduction, chat, call, evidence, notebook and puzzle
screens, the report card and, in
the mock flavor only, the technology proof of
`docs/adr/0001-client-technology.md`. Sample text in the proof and the gallery
is invented; the screen tests use case 1 and small invented cases.

Not built yet: sound playback. Case 1 needs none: its one voice message is text.

## Layout

| Path | What |
|---|---|
| `lib/ui/theme/` | Colour, spacing, radius, type and motion tokens; the theme |
| `lib/ui/components/` | Components, fed by parameters; no story text or ids |
| `lib/ui/strings.dart` | Every interface label |
| `lib/ui/session/` | Loads a bundled case, plays and saves it, and turns its history into chat threads |
| `lib/ui/case_library.dart`, `home_screen.dart` | Loads the bundled cases and lists them |
| `lib/ui/play/` | Introduction, case shell, thread list, chat, calls, evidence, notebook, puzzles and report card |
| `lib/ui/display_text.dart`, `content_text.dart` | Persian digits, mixed-direction text |
| `lib/proof/` | Benchmark, report, cold start and component gallery; mock flavor only |
| `assets/fonts/SOURCES.md` | Font origin, hashes and licences |

Show authored text with `ContentText` and numbers through `toPersianDigits`.
Incoming bubbles are on the right, the player's on the left.

## Cases and saves

A case is bundled by listing its folder in
`packages/bundled_cases/pubspec.yaml`; the folder's own data-only `pubspec.yaml`
lists the files. Cases that may not be public are added from outside
([private cases](../docs/private-cases.md)). The app finds every bundled `case.json`
in the asset manifest, so no code names a case. Add each media folder to the
case's `pubspec.yaml` when its first file exists (a test fails otherwise).

Saves are in `saves/` under Android's no-backup directory, so they are not in
cloud backup or device transfer, and are lost when the app is uninstalled. What
was read in a chat is not saved: restored messages count as read.

## How a case plays

The story moves on by itself only while the player looks at the chat of its
newest message: not under another screen or a dialog, not in the background,
and not while scrolled up (a message already being typed still arrives). A tap
skips the typing delay. With reduced motion there is no delay; with a screen
reader there is a button for the next message instead. A call is answered and
ended by the player; leaving it keeps it waiting.

A case with no action yet opens with a short introduction, which can be skipped
and read again from the case's card on the home screen or from the case's app
bar. Nothing about it is stored.

## Report card

The ending shows the score of `scoreOf` for a case that has a rubric. It is
worked out once per finished game on the save worker and is not stored. A game
begun on another case or engine version has none, and the card says so. The
introduction reads the cost of a hint from `scoring.hint_cost`; without it, it
says hints cost nothing. That in each puzzle only wrong answers after the first
cost marks is a label, not read from the rubric: a case whose rubric says
otherwise needs a new one.

With `hint_cost`, the puzzle says what the next hint takes (`nextHintCost`)
before it is asked for, the report card has a row for the hints even at none,
and the personal record shows the points taken where there are any. A hint
button ignores a second tap for the double-tap time. A run that gets no score,
begun on an older version, is told of no cost.

## Puzzles and notebook

`PuzzleScreen` is the default `HomeScreen.puzzleBuilder`. Unsubmitted answers
live in `GameSession.drafts`, in memory only. A code is submitted as typed; only
where the puzzle accepts any digits are they shown, and submitted, in Persian.
A number pad appears only for such a puzzle whose answers are all digits.

No screen reads a solution, apart from that choice of keyboard. The order starts
as authored. "People met" are those who have sent a message or called.
Conclusions in the notebook are the submitted answers of contradiction, picture
and accusation puzzles.

## Toolchain

Flutter 3.50.4 (Dart 3.14.4), JDK 17.0.16+8 (Temurin), Gradle 9.5.0,
Android Gradle Plugin 9.3.1, Kotlin 2.4.20, compile and target SDK 36,
build tools 36.0.0, NDK 28.2.13676358, minimum Android 7.0 (API 24).
CI installs the NDK first with `tool/install_ndk.sh`, which checks the download.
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
| mock (default) | `flutter run --flavor mock` | `flutter build apk --release --flavor mock --split-per-abi --split-debug-info=build/symbols` |
| Cafe Bazaar | `flutter run --flavor bazaar` | `flutter build apk --release --flavor bazaar --split-per-abi --split-debug-info=build/symbols` |
| Myket | `flutter run --flavor myket` | `flutter build apk --release --flavor myket --split-per-abi --split-debug-info=build/symbols` |

A private test build (`tool/private_cases.py --apk`, see
[private cases](../docs/private-cases.md)) is the mock flavor with the Gradle
property `gameone.privateTest=true`: id `ir.gameone.game_app.mock.privatetest`,
label «بازدید خصوصی», installed next to the public mock app. Its checks need
`--private-test`; no store flavor builds with the property, and no signing tool
accepts the id.

APKs appear in `build/app/outputs/flutter-apk/`. Check one with
`python3 ../tool/check_apk_billing.py <apk>` (no store SDK),
`python3 ../tool/check_apk_manifest.py bazaar <apk>` (id, permissions, not
debuggable; needs `ANDROID_HOME`) and
`python3 ../tool/check_apk_native.py <apk>`.

## APK size

The limit is 20,000,000 bytes per APK. Two settings keep the app under it:

- The native libraries are stored compressed (`useLegacyPackaging` in
  `android/app/build.gradle.kts`). The download is much smaller, but Android
  unpacks the libraries at install, so the installed app takes about the APK
  size plus 14 to 18 MB (the installed limit below covers that).
- Release builds use `--split-debug-info`, which moves the Dart debug symbols
  out of the APK. Stack traces from such a build are addresses, not names.

### Installed size

The APK plus the libraries unpacked from it must not exceed 30,000,000 bytes
(`INSTALLED_LIMIT` in `tool/check_apk_native.py`). This is **proposed and awaits
the reviewer**: about 12% above the largest measured value (26,759,168, myket
`x86_64`; CI run on commit b0fe5d1). Compiled code and app data are not in the
limit; they depend on the Android version and are reported separately.

- The `apk` jobs compute it from each APK, for every ABI.
- The `emulator` jobs (API 24 and 27, `x86_64`) measure it on the device for
  every flavor, next to an uncompressed baseline of the same commit
  (`UNCOMPRESSED_NATIVE_LIBS=1`, built for comparison only, never released).
  They also report the free space used at the peak of an install and of an
  update (at least that much: it is sampled), the free space still used after
  each, and the median of five cold starts. See the `MEASURE` lines in the job
  log, and
  `tool/measure_install.py` for how each number is taken and its limits.

### Measured

CI run on commit b0fe5d1, `x86_64` emulators, bytes unless said otherwise. It
was built before the case 1 pictures were added, so it does not include them,
and before the store SDKs were removed from the bazaar and myket flavors.
Compressed APK plus libraries: mock 26,144,768, bazaar 26,120,192, myket
26,759,168 (the same on API 24 and 27). Myket, the largest:

| myket | Baseline | Compressed |
|---|---|---|
| Download | 19,332,119 | 9,294,575 |
| APK + libraries | 19,341,312 | 26,759,168 |
| Peak use during install, API 24, at least | 20,860,928 | 28,278,784 |
| Peak use during install, API 27, at least | 20,992,000 | 28,188,672 |
| Peak extra use during update, API 24, at least | 20,791,296 | 28,495,872 |
| Peak extra use during update, API 27, at least | 20,672,512 | 28,090,368 |
| Cold start median, API 24, ms | 457 | 453 |
| Cold start median, API 27, ms | 501 | 442 |

| Cold start median, ms (baseline / compressed) | API 24 | API 27 |
|---|---|---|
| mock | 507 / 544 | 533 / 521 |
| bazaar | 473 / 524 | 506 / 497 |

With five starts each the noise is large, and emulators are not phones.

### Space kept after an update

After an update with the same APK:

- API 24: about zero stays in use, and no deleted file is held.
- API 27: about one `base.apk` stays in use. The replaced `base.apk` is deleted
  but still held open by `system_server` and the emulator's launcher
  (`com.android.launcher3`). Nothing is left in `/data/app`.
- When the launcher no longer held the files of earlier installs, about 139 MB
  came back at once. That is why that run shows a negative "kept" for the myket
  compressed update (-138,801,152). The script now reports such a number as
  "distorted".

So this is not a permanent leak by our app. A real phone has not been measured.

### 16 KB page size

`tool/check_apk_native.py` checks every 64-bit library: ELF `LOAD` alignment of
at least 16384 and, if stored uncompressed, the same alignment inside the APK
(compressed libraries are unpacked at install, so that does not apply to them).
Running it on a 16 KB system:
[device checks](../docs/testing/release-devices.md), A.

To read a stack trace, take the `symbols-<flavor>-<commit>` artifact of the CI
run that built that APK (symbols of any other build do not work), save the whole
trace, with its `***` header lines, to a file, and pick the file for the
phone's processor:

    flutter symbolize -i trace.txt -d app.android-arm64.symbols

(`app.android-arm.symbols` for `armeabi-v7a`, `app.android-x64.symbols` for
`x86_64`.) GitHub deletes the artifact after 90 days at most. Before any store
release, keep a permanent copy of its symbols, labelled with the commit SHA,
flavor and ABI (see the release conditions in `docs/roadmap.md`), with
`tool/keep_symbols.py`
([how](../docs/release-signing.md#keep-the-debug-symbols)).

R8 and resource shrinking are on (the Flutter default for release builds).

No flavor has a billing SDK, makes a purchase or holds a store key. Release
builds use the throwaway debug key; a real key never goes in the repository.

CI gives every APK build the version code of its run (`--build-number`, the
workflow's run number; split APKs add 1000, 2000 or 4000 by ABI). On trusted
main builds, if the owner has set it up, CI signs the mock APKs again with one
fixed mock-only key and checks that the new one updates the earlier one without
losing the saved game ([mock signing](../docs/mock-signing.md)).

Golden images: after an intended visual change, run
`flutter test --update-goldens` and look at the PNGs in `test/goldens/`.
`gallery/` holds every component at 320 and 480 dp, at 100% and 130% text, and
`screens/` the game screens with case 1 text, which therefore change when the
case text does.

A date or phone number with hyphens (2026-12-29) after Persian letters is
reversed by the standard Unicode direction rule. Message bubbles fix this only
when drawing (`lib/ui/display_text.dart`); stored text is unchanged. Other screens
must call the same helper.

CI also installs the mock APK on emulators (API 24 and 27), cold starts it five
times and runs the benchmark (`tool/emulator_smoke.py`). The `emulator-api...`
artifact holds the log, screenshots and report. It proves compatibility only,
not performance. The same jobs then measure all three flavors (**APK size**
above).

To run `tool/emulator_smoke.py`, `tool/emulator_play.py` or
`tool/measure_install.py` yourself, name the
emulator: `--serial emulator-5554` (see `adb devices`) or `ANDROID_SERIAL`. They
change settings, install and, for the playthrough and the measurement, uninstall
the app with its saved game (the measurement also restarts adb as root), so they
stop on anything that is not a verified emulator.

Every start after a force stop waits, at most 5 s, until the app has no process,
so it is a true cold start; the step fails if the process stays. A start is good
only if it is `Status: ok` and the started process then logs `STARTUP
first-frame` and `STARTUP library loaded` within 30 s. Otherwise the step fails,
without a retry, after the scripts have printed and saved `start-failure-*`
files (process state, activity and window state, its log lines, a screenshot
and, only with a root adb as in the measuring step, thread stacks). The
measuring step also cold starts the uncompressed myket APK up to 20 more times
(`MEASURE stress` lines). So few starts can show a hang, but cannot rule one out.

What is printed about an ANR is filtered to the started process. The saved
`*-all.txt` file is the whole trace file of the device and can name other
processes and starts. These files come from CI's emulator with made-up data. Do
not publish them from a device or repository that holds real data.

Every flavor writes `STARTUP main`, `runApp`, `first-frame` (rasterized) and
`library loaded` or `failed`, each with the milliseconds since `main`, to logcat
(`lib/startup_log.dart`). The scripts print `first-frame` and `library loaded`
for every start, next to `TotalTime` in the measuring step. The native
stacks are saved whole (`*-native-*-all.txt`) and printed for the raster, main,
ui, RenderThread and emulator graphics threads.

While a chosen emulator does not answer, the scripts ask it again, read-only,
for up to 5 minutes (30 s in later CI steps after that). A definite answer that
it is not an emulator stops them at once. In CI a refusal also prints the end of
the emulator's log and whether its process runs.

CI stamps each build with its commit: `--dart-define=GIT_SHA=<full SHA>`. A
build without it can never report PASS.

## Smoke test on any current phone

This checks that the app works. It does **not** measure whether it is fast
enough: on a newer phone the result is normally `NOT ELIGIBLE`, and that is
expected.

1. Install the app (steps under **Install** below). Most current phones need the
   `arm64-v8a` file.
2. Open **بازدید آزمایشی**. The home screen should appear without a crash.
3. In the mock build, tap «ابزار توسعه», then «باز کردن گفت‌وگو», and read some
   messages. Persian letters should be
   joined, and numbers, times and English words in the right order.
4. Tap «شروع آزمون سرعت» and do not touch the phone for about 35 seconds.
5. On the report screen tap «کپی گزارش», paste it into a message and send it,
   with the phone's exact model and advertised RAM, and anything that looked
   wrong.
6. Go back, reopen the chat and repeat steps 4 and 5 without scrolling, then
   once more after scrolling far up. Say which report is which. The line
   «Before the window» says whether a new list was built first; its times are
   part of no result. These two runs test a guess about a long pause seen in an
   earlier report. Its cause is not known.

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
   If an older copy refuses to update, do not uninstall it: that deletes the
   saved game. See `docs/testing/phone-test.md`.

**Before measuring:** charge above 50%, turn off battery saver, close other
apps and wait a minute.

**Five cold starts** (the app records them itself)

1. Close the app completely: phone Settings, Apps, بازدید آزمایشی, **Force stop**.
2. Open بازدید آزمایشی from its icon in the app list.
3. Wait until the home screen shows the button «ابزار توسعه». Each cold start is
   recorded at that moment.
4. Repeat steps 1 to 3 five times, then tap «ابزار توسعه»: it must show «۵ از ۵»
   recorded starts. Only the last five count. If it shows fewer, do more.

«این بار راه‌اندازی سرد نبود» means the app was not fully closed: force stop
again. «(نامطمئن)» means the phone started the app unusually slowly or in an
unusual way: do more cold starts until the last five have no such mark, and
tell us that it happened.

**Benchmark** (right after the fifth start)

1. On that screen tap «باز کردن گفت‌وگو», then «شروع آزمون سرعت».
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
