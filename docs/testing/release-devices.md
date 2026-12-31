# Device checks before the first release

Two checks of [store release](../store-release.md): 16 KB memory pages, and a
weak old phone (ADR 0001, check 2). The 16 KB check has passed on emulators and
is repeated for the release commit. **The phone check has not been run.**

## A. 16 KB memory pages

### What CI checks today

`tool/check_apk_native.py` reads every finished APK: each LOAD segment of the
`arm64-v8a` and `x86_64` libraries is aligned to 16384 bytes or more. Our
libraries are stored compressed, which Google's guide gives as a way to avoid
the second requirement, 16 KB alignment inside the APK [1]. This reads files. It
does **not** run the app with 16 KB pages.

### The `page-16k` workflow

`.github/workflows/page-16k.yml` builds the `x86_64` `bazaar` release APK of one
commit and runs it on Google's `google_apis_ps16k` `x86_64` images [2][3], API 35
(revision 5) and API 36 (revision 7), with 4096 MB of memory, on GitHub's
`ubuntu-24.04` runners. Each emulator job:

- compares the APK's SHA-256 with the one the build job made, before installing;
- turns off both compatibility properties as root;
- fails, before the play and again after it, unless the phone itself reports this
  API level, 16384-byte pages and both properties off (`tool/check_page_16k.sh`);
- plays case 1 to the full ending (`tool/emulator_play.py --flavor bazaar`),
  which fails on a `FATAL EXCEPTION`, `SIGSEGV`, `SIGBUS` or `SIGABRT` of the app
  and on a Flutter error;
- on API 36, fails unless `dumpsys package` shows `pageSizeCompat=0`. API 35 does
  not report it;
- prints one `PAGE16K| PASS` line with the facts and keeps logs and screenshots
  as `page-16k-api<level>-<commit>` for 14 days.

**Start it by hand:** Actions > page-16k > Run workflow, and choose the branch
(GitHub offers the button once the file is on `main`). It also runs on a pull
request that changes the workflow file, `tool/check_page_16k.sh`,
`tool/start_emulator.sh` or `tool/install_ndk.sh`, and on no other.

**State:** on 30 December 2026 the `bazaar` app of commit `a93cb77b` played case 1
on both images (14/14 checks) with 16 KB pages and both properties off; API 36
showed `pageSizeCompat=0`. That run had neither the check after the play nor the
SHA-256 comparison yet. Run it again for the release commit.

Limits: this is an emulator running the `x86_64` libraries. The `arm64-v8a`
ones, which players get, are only checked by reading unless a 16 KB arm64 phone
is used (Pixel 8 or later has a developer option for it [1]). The app is closed
with a force stop, not from recent apps. The APK is built by this run, not the
one the owner signs.

### Steps by hand, on your own computer

Needs JDK 17, the Android command line tools
([release signing](../release-signing.md), step 1) and hardware virtualization.
Take `app-x86_64-bazaar-release.apk` from the release commit's run.

`SDK` is the `android-sdk` folder of that guide. The first line also puts a copy
of the tools inside it, which `avdmanager` needs. Answer `no` to the question
about a custom hardware profile.

    sdkmanager --sdk_root=SDK "cmdline-tools;20.0" "platform-tools" "emulator" "system-images;android-35;google_apis_ps16k;x86_64"
    SDK/cmdline-tools/20.0/bin/avdmanager create avd -n page16 -k "system-images;android-35;google_apis_ps16k;x86_64"
    SDK/emulator/emulator -avd page16 -port 5554 -no-snapshot

In a second terminal, after the phone has started (`adb` is in
`SDK/platform-tools`):

    adb -s emulator-5554 shell getconf PAGE_SIZE
    adb -s emulator-5554 root
    adb -s emulator-5554 shell setprop bionic.linker.16kb.app_compat.enabled false
    adb -s emulator-5554 shell setprop pm.16kb.app_compat.disabled true
    adb -s emulator-5554 logcat -c
    adb -s emulator-5554 install app-x86_64-bazaar-release.apk

The two `setprop` lines turn off the compatibility mode that could hide a fault
[1]. Open **آخرین بازدید** on the emulator and play. Afterwards:

    adb -s emulator-5554 logcat -d > page16-log.txt

### Pass only if all of these hold

- `getconf PAGE_SIZE` prints `16384` (anything else: the test did not happen);
- the APK installs and starts, with no page size compatibility warning;
- case 1 is played to an ending;
- closed from recent apps in the middle and reopened, the game continues;
- the log has no `FATAL EXCEPTION`, `SIGSEGV`, `SIGBUS` or `SIGABRT` of the app.

Record the commit, the APK's SHA-256, the image and its revision.

## B. A borrowed 2 GB phone with Android 7 or 8 (15 to 20 minutes)

The phone: Android 7.0 to 8.1 (**Settings > About phone**), 2 GB of memory, a
real ARM phone. Ask the lender first; nothing here touches their data.

**Which file.** Take **apk-mock-** (then the release commit) from the run. Try
`arm64-v8a` first. If the phone says it cannot install it, use `armeabi-v7a`:
many of these phones are 32-bit. Note which one worked.

| Minutes | Step |
|---|---|
| 3 | Install the file. Note model, Android version, advertised memory |
| 5 | Five cold starts, then the benchmark: exactly as in [Measuring on a phone](../../app/README.md#measuring-on-a-phone-no-computer-or-cable-needed) |
| 2 | **Copy report** and send it to yourself |
| 7 | Install the store APK (`bazaar`, same file type; it appears beside the mock one). Play the first chat and first puzzle. Close it from recent apps and reopen. Note anything slow, cut off or lost |
| 1 | Uninstall both apps before returning the phone |

The speed numbers come from the mock app, which has the benchmark; the store app
is only checked by hand here.

### Result

The limits are those of [ADR 0001](../adr/0001-client-technology.md), which also
holds the exact rules. Check 2 is closed only if the report says `PASS`.

| Item | Limit | Measured | Pass? |
|---|---|---|---|
| Commit, file type, APK SHA-256 | the release commit | | |
| Phone model, Android, advertised memory | Android 7.0-8.1, 2 GB | | |
| APK size | at most 20,000,000 bytes per ABI | | |
| Frames over 16.7 ms | at most 5% | | |
| Frames over 33 ms | at most 1% | | |
| Longest frame | none over 100 ms | | |
| Lost refreshes | at most 5% | | |
| Gaps losing two or more | at most 1% | | |
| Longest gap | none over 100 ms | | |
| Cold start, median of last 5 | at most 3 seconds | | |
| Memory (total PSS) after scroll | at most 250 MB | | |
| Report's verdict | PASS | | |
| Store app: install, play, reopen | no crash, nothing lost | | |

## Sources

1. [Support 16 KB page sizes](https://developer.android.com/guide/practices/page-sizes)
2. [SDK catalogue, Google APIs images](https://dl.google.com/android/repository/sys-img/google_apis/sys-img2-3.xml)
3. [sdkmanager](https://developer.android.com/tools/sdkmanager)
