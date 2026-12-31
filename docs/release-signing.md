# Sign the store version (for the owner)

You make one secret key, once, and use it to sign every version of the game. Do
all of this on your own computer (Windows, macOS or Linux). Nothing here uploads
or publishes anything.

The application id of both stores is `ir.baazistudio.lastvisit`. It cannot be
changed after the first release.

**The ad SDK is in both store versions** ([ADR 0004](adr/0004-case-unlock.md)),
so only a build that holds your own ad ids can be signed. For that, do sections
1 to 3, then [sign the two store builds](#sign-the-two-store-builds). Sections 4
to 6 sign the APKs of CI, which hold a placeholder: **the script refuses them**.

## 1. Install (once)

| What | Version | From |
|---|---|---|
| Python | 3.13 (3.11 or newer works) | <https://www.python.org/downloads/> |
| Java (Temurin JDK) | 17.0.16+8, as CI uses | <https://adoptium.net/temurin/releases/?version=17> |
| Android command line tools | 20.0 | [Windows](https://dl.google.com/android/repository/commandlinetools-win-14742923_latest.zip), [macOS](https://dl.google.com/android/repository/commandlinetools-mac-14742923_latest.zip), [Linux](https://dl.google.com/android/repository/commandlinetools-linux-14742923_latest.zip) |

While installing Java, let it set `PATH` and `JAVA_HOME` if it offers. Unzip the
Android tools, open a terminal (Windows: **PowerShell**) in their `bin` folder
and run the line below. Answer `y` to the licence. Choose any folder you like for
`android-sdk`, and remember its full path.

    ./sdkmanager --sdk_root=FULL_PATH/android-sdk "build-tools;36.0.0"

## 2. Make the key (once, ever)

Make a new folder for it, for example `game-key` in your home folder. It must not
be inside the game's repository. In a terminal in that folder:

    keytool -J-Duser.language=en -genkeypair -keystore game-release.p12 -storetype PKCS12 -alias release -keyalg RSA -keysize 4096 -validity 10950

(Validity 10950 days is 30 years; Android advises at least 25 [1].)

| It asks | Answer |
|---|---|
| Keystore password, twice | A new, long password (16 characters or more), English letters and digits. Nothing shows while you type |
| First and last name | Your studio's name. **Anyone who has the app can read these answers**, so no private details |
| Organizational unit, organization | The studio's name, or press Enter |
| City, state | Press Enter |
| Two-letter country code | `IR`, or press Enter |
| Is it correct? | `yes` |

Then print the key's fingerprint and write it down (the line `SHA256:`). The
signing script asks for it every time, the first time too:

    keytool -J-Duser.language=en -list -v -keystore game-release.p12

## 3. Back it up, now

- Make **two copies** of `game-release.p12` in **two different places**, at least
  one not on this computer (for example a USB stick kept elsewhere).
- Keep the password in a password manager or on paper, apart from the copies.
- **Test one copy:** copy it from the backup into an empty folder, run the
  `-list -v` command above on it, type the password, and check that the
  fingerprint is the same. Then delete that test copy.

**If you lose the key or its password, the game can never be updated again.** You
would have to publish it as a new app, and players would not get their saved
games, your rating or your users across. If someone else gets the key and the
password, they can make a fake update that phones accept.

**Never** send the key or the password to anyone (not to us, not to support), and
never put them in the repository, a chat, an email, an issue or a screenshot. We
will never ask for them. The mock key of the test builds
([mock signing](mock-signing.md)) is a different key; never use it here.

## Sign the two store builds

On your own computer, with the key of section 2. No download from Actions.

**Install:** Python 3.11 or newer, JDK 17 with `JAVA_HOME` set, Android build
tools 36.0.0 (section 1) and [git](https://git-scm.com/downloads). Flutter is not
needed.

**Put into one folder**, here `release`, that is not inside a git folder, is not
synced or shared (not Dropbox, OneDrive, Google Drive or iCloud, which may
include Desktop and Documents), and is readable by you only: on macOS and Linux
`chmod 700 release`, on Windows as
[described here](private-cases.md#who-can-read-the-output). Name it by its real
path, not through a link.

| Here | What |
|---|---|
| `release/bazaar/`, `release/myket/` | the two builds, each with two APKs, `sums.txt` and `symbols/` |
| `release/private/` | your private folder **with its `.git`**, as committed for that build, `ads.properties` included |
| `release/GAME-KEY/` | your key |

The builds are those of `private_cases.py --store` ([private cases](private-cases.md#a-store-build)).
They can be signed only if case 1 and every private case were
[recorded](scenario-authoring.md#published-versions) before (case 1: in the public
commit of the build), and `access.json` locks every case but case 1.

`COMMIT` below is the 40 characters in `release/private/engine.sha`. In a
terminal in `release` (on Windows use PowerShell, and `python` for `python3`),
replace the CAPITAL words and keep each command on one line. First the public
code of that commit, into `private/engine` (remove that folder first if you got
one with the private folder):

    git clone -c core.autocrlf=false https://github.com/mojtabakhalilnejad/game-1 private/engine
    git -C private/engine checkout COMMIT

Then one command for each store, with the same key:

    python3 -B private/engine/tool/sign_release.py --private private --flavor bazaar --in bazaar --checksums bazaar/sums.txt --out signed-bazaar --keystore GAME-KEY/game-release.p12 --commit COMMIT --package ir.baazistudio.lastvisit --cert-sha256 FINGERPRINT --sdk FULL_PATH/android-sdk

    python3 -B private/engine/tool/sign_release.py --private private --flavor myket --in myket --checksums myket/sums.txt --out signed-myket --keystore GAME-KEY/game-release.p12 --commit COMMIT --package ir.baazistudio.lastvisit --cert-sha256 FINGERPRINT --sdk FULL_PATH/android-sdk

On Windows add `--private-folder-checked` to both, after you have checked
`release` ([who can read the output](private-cases.md#who-can-read-the-output)):
without it the script stops. The same option is needed for
`private_cases.py --store`.

Each asks for the password three times. `FINGERPRINT` and `FAIL` are as in
section 5. The files to upload are the two APKs in `signed-bazaar` and in
`signed-myket`.

If it says the private folder `is not as committed`: a file was changed, added
(macOS adds `.DS_Store`) or got other line ends. `git -C private status` shows
it; if the folder was cloned on Windows, clone it again with
`-c core.autocrlf=false`.

**Keep the debug symbols**, without which crash reports cannot be read. Right
after signing, for each store, into a private folder of your own that you back up
(`BUILD` is the build number). macOS (on Linux `sha256sum` for `shasum -a 256`):

    (umask 077 && mkdir -p ARCHIVE && chmod 700 ARCHIVE && mkdir ARCHIVE/bazaar-BUILD && cp -R bazaar/symbols bazaar/sums.txt signed-bazaar/release-checksums.txt ARCHIVE/bazaar-BUILD/)
    (umask 077 && cd ARCHIVE/bazaar-BUILD && shasum -a 256 symbols/* > symbols.sha256)

`ARCHIVE` is not in a git, synced or shared folder. The second `mkdir` fails
rather than write over an earlier build.

Windows, after `ARCHIVE` is made and checked with `icacls`
([how](private-cases.md#who-can-read-the-output)):

    New-Item -ItemType Directory ARCHIVE\bazaar-BUILD
    Copy-Item -Recurse bazaar\symbols, bazaar\sums.txt, signed-bazaar\release-checksums.txt ARCHIVE\bazaar-BUILD
    Get-FileHash ARCHIVE\bazaar-BUILD\symbols\* | Format-List Path, Hash > ARCHIVE\bazaar-BUILD\symbols.sha256.txt

The same with `myket` for `bazaar`. `release-checksums.txt` names the commit and
the APKs these symbols belong to. To check the files later, compare the hashes
again (`shasum -a 256 -c symbols.sha256`). Reading a trace is as
[below](#keep-the-debug-symbols).

## 4. Get the files of one build

**First the record, then the build.** Before a version of the game goes out, the
exact case in it is written down as published
([published versions](scenario-authoring.md#published-versions)). That record must
be merged **before** the build you download: ask the team to confirm it. The
signing script refuses a build whose case is not recorded, and no option turns
that off.

The script believes the files of the ZIP you downloaded from GitHub (step 5
below). It cannot check that the record in it was reviewed or merged, so take
that ZIP only from GitHub, for the reviewed commit, and do not edit or rename
anything in it. It refuses a folder named after another commit, and, if you use
a git checkout instead, one that is changed or not at that commit.

Use the run for the commit that was reviewed for release.

1. On GitHub, signed in: **Actions**, **android**, that green run.
2. Under **Artifacts**, download **apk-bazaar-** (then the commit). Keep the
   ZIP file, and also unzip it into a folder, here `download`. GitHub keeps it
   **14 days**.
3. Download **symbols-bazaar-** too and keep the ZIP file. Without it crash
   reports cannot be read. GitHub deletes it after 90 days. Keep it as
   [below](#keep-the-debug-symbols). (Safari may unzip downloads itself: turn off
   Settings, General, "Open safe files after downloading", and download again.)
4. In the same run open the job **apk (bazaar)**, then the step **Check sizes,
   store SDKs and checksums**. Near the end are lines of 64 characters followed
   by a file name. Copy the two lines ending in `arm64-v8a-bazaar-release.apk`
   and `armeabi-v7a-bazaar-release.apk` into a text file `sums.txt`.
5. Get the signing script of the **same commit**: open that commit on GitHub,
   **Browse files**, **Code**, **Download ZIP**, and unzip it.

### Keep the debug symbols

First note, from the page of that run:

- **Run id:** the number at the end of the page's address
  (`.../actions/runs/NUMBER`).
- **Digests:** under **Artifacts**, the `sha256:` value shown for
  `symbols-bazaar-` and for `apk-bazaar-` [3]. Copy them from the page; do not
  compute them from your downloaded files.

Then, in the same unzipped repository folder, for every build you publish, one
command:

    python3 tool/keep_symbols.py save --symbols SYMBOLS_ZIP --apks APKS_ZIP --flavor bazaar --commit FULL_COMMIT --run-id RUN_ID --symbols-digest SYMBOLS_DIGEST --apks-digest APKS_DIGEST --archive ARCHIVE --sdk FULL_PATH/android-sdk

- `SYMBOLS_ZIP` and `APKS_ZIP` are the two ZIP files as downloaded, not
  unzipped folders. Do this within the APKs' 14 days.
- `FULL_COMMIT` is as in step 5.
- `ARCHIVE` is a folder of your own, outside every copy of the repository. Keep
  it **private** and **back it up** like the key's copies, in two places. On
  macOS and Linux the script makes it readable by you only, and refuses a folder
  that others can access or that is a link (`chmod 700 ARCHIVE` fixes access).
  On Windows the script cannot restrict or check who reads it.

It checks the digests and that the files fit each other, and copies the symbols
into `ARCHIVE/bazaar-VERSION-BUILD-COMMIT/`, with the run id and digests in
`manifest.json`. It does not contact GitHub, so these are as you typed them. It
never overwrites an entry. Signing does not change what the symbols fit. To check
the kept files later, or a copy:

    python3 tool/keep_symbols.py check --archive ARCHIVE

A copy made without its permissions is refused on macOS and Linux:
`chmod -R go-rwx COPY` fixes that. A USB stick that cannot store permissions
must be copied back to your own disk to be checked.

The check cannot tell two builds apart when only comments or blank lines differ,
so take both artifacts from the same run.

**Reading a crash trace:** save the whole trace, with its `***` header lines, as
`trace.txt`. In the folder of the version that crashed, on a computer with the
same Flutter version:

    flutter symbolize -i trace.txt -d app.android-arm64.symbols

Use `app.android-arm.symbols` for a 32-bit phone (`armeabi-v7a`).

## 5. Sign

In a terminal in the unzipped repository folder. On Windows use PowerShell and
`python`; on macOS and Linux use `python3`. Replace the CAPITAL words, and keep
each command on one line. Put a path with spaces in quotes.

    python3 tool/sign_release.py --in DOWNLOAD --out SIGNED --keystore GAME-KEY/game-release.p12 --checksums sums.txt --commit FULL_COMMIT --package ir.baazistudio.lastvisit --cert-sha256 FINGERPRINT --sdk FULL_PATH/android-sdk

- `FULL_COMMIT` is the 40-character code in the artifact's name. Every APK
  carries the commit it was built from; the script reads it from both files and
  refuses any other.
- `FINGERPRINT` is the `SHA256:` line of step 2, with or without the colons.
  Type it from your own note or from `keytool`, never from a message someone
  sent you. The script refuses any other key, and the mock and Android debug
  keys.
- `SIGNED` is a folder that does not exist yet.

The password is asked **three times**: first by `keytool` ("Enter keystore
password"), so that the certificate is checked before anything is signed, then
by Android's signing tool once per file. Nothing shows while you type. A line
"Certificate stored in file" is normal. The script never puts the password on a
command line, prints it or saves it.

If it says `FAIL`, nothing was written to `SIGNED`. Send us that message (it
holds no password). If it says a case `is not recorded as published` or is not
what was recorded, the record has to be made and merged, and then you download
and sign the files of a **new** build. If it says the two files do not hold the
same cases, or that a case or `access.json` is not that of this copy, download
again: both APKs from the same run, and the script of the same commit. It also
says `FAIL` if the save set of a recorded version is missing or different, or if
`access.json` locks a case while that store has no real ad provider. It also
says `FAIL` if the ad ids of an APK are a placeholder, Adivery's test ids or not
those of your `ads.properties`.

### A build with private cases

[The route above](#sign-the-two-store-builds) signs one. What the option needs:

    --private PRIVATE_FOLDER

The folder is laid out as [private cases](private-cases.md) says, plus `saves/`,
and needs git installed. Its `engine.sha` must be `FULL_COMMIT`, everything in
`cases/`, `bundled_cases/`, `saves/`, `engine.sha` and `ads.properties` must be
committed, and `bundled_cases/access.json` must be there. Each private case has its own
`published.json` in its folder and its save sets in `saves/`, made in this order,
each step committed. From `engine/packages/engine`:

    dart run bin/save_set.dart ../../../cases/NAME ../../../saves

then, from the private folder:

    python3 engine/tools/validator/published.py record cases/NAME

The script then names a private case by its id only, and hides the details of an
error that could name private files. To see them, run these in the private folder
on a computer with Flutter, never where logs are public:

    python3 engine/tool/private_cases.py .
    python3 engine/tools/validator/published.py check cases

`private_cases.py` also restores the sets in `saves/` on the current cases.

## 6. Send back

Only the file `SIGNED/release-checksums.txt`: file names, sizes, versions,
checksums and the certificate fingerprint. Keep the two signed APKs yourself;
they are the files to upload, after the checks in the
[release checklist](store-release.md#checklist-for-the-first-bazaar-release) and
your approval.

## Sources

1. [Sign your app](https://developer.android.com/studio/publish/app-signing)
2. [apksigner](https://developer.android.com/tools/apksigner)
3. [Validating artifacts](https://docs.github.com/en/actions/tutorials/store-and-share-data#validating-artifacts)
