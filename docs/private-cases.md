# Private cases

Every case after case 1 lives in a private repository ([ADR 0002](adr/0002-public-repository.md)).
It builds and tests against this repository **unchanged**. Start from
[`tools/private-cases-template/`](../tools/private-cases-template/README.md).

**This repository's Actions logs and artifacts are public. Never build or test a
private case here:** not on a branch, not in a pull request, not in a fork.

## Layout
```
bundled_cases/pubspec.yaml     replaces packages/bundled_cases; lists case 1 and the private cases
bundled_cases/access.json      optional: which cases this build locks
engine.sha                     the public commit, 40 characters
cases/<name>/                  pubspec.yaml, case.json, locales/, assets/, published.json
saves/<case id>/               the save sets of the recorded versions
ads.properties                 optional: the ad ids of the stores
.github/workflows/cases.yml    from ci/cases.yml.example
engine/                        checkout of the public repository, not committed
```

## Data only
A private case adds data, never code or build settings. Before it starts any
tool, the script refuses:

- an `ads.properties` with anything but comments and `bazaar.app=`,
  `bazaar.rewarded=`, `myket.app=`, `myket.rewarded=` lines: both of a store or
  neither, two different lower case UUIDs, no Adivery test id;
- any `pubspec_overrides.yaml` on the private side. The script writes the one
  override itself, to `engine/app/`;
- in `bundled_cases/`, anything but `pubspec.yaml` and `access.json`; in the
  pubspec, any key but `name`, `description`, `publish_to`, `environment`,
  `dependencies` and `flutter` (exactly `assets: - access.json`, present if and
  only if the file is), and any dependencies but exactly case 1 (`../engine/scenarios/nilan-folio`) and one
  `../cases/<name>` for every folder in `cases/`;
- in `cases/`, anything but case folders (lower case letters, digits, `_`, `-`);
- in a case, any file but `pubspec.yaml`, `case.json`, `published.json`,
  `locales/*.json` and
  `.webp`, `.png`, `.jpg` or `.jpeg` files (lower case) under `assets/`; audio
  and video cannot ship for now. The
  validator, run before any Flutter or Dart tool, then refuses every file the
  case does not name (`PACKAGE_UNLISTED_FILE`);
- in a case's `pubspec.yaml`, any key but `name`, `description`, `publish_to`,
  `environment` and `flutter.assets`; a name other than `case_<folder>` (`-`
  written `_`); an asset that is not a plain path to data of that case;
- any symlink, and YAML beyond nested `key: value`, `- value` and comments in
  ASCII (no quotes, `{}`, `[]`, anchors, tags or repeated keys).

After `pub get` the lock file is checked again: only `bundled_cases` and those
case packages, at those paths.

The `--apk` build is a **private preview** for testing, never a release of paid
content: how cases are sold and delivered is not decided here.

## A store build
The store versions hold the ad SDK ([ADR 0004](adr/0004-case-unlock.md)). Commit
`ads.properties` with your own ids if the build is to be signed, and `engine.sha`, `cases/`, `bundled_cases/`
(with `access.json`, even if it locks nothing) and `saves/` first. Then:

    python3 engine/tool/private_cases.py . --store bazaar --build-number 5 --out ../bazaar
    python3 engine/tool/private_cases.py . --store myket --build-number 5 --out ../myket --compare ../bazaar

The ids reach Gradle in the environment and are never printed. Without ids of a
store its APKs hold a placeholder: the ad SDK never starts, a locked case cannot
be opened, and signing refuses them.

Each run does every check of the private run, `published.py check` and the store's
rules for `access.json`, builds the two release APKs (ARM 32 and 64 bit) with the
command and APK checks of the public CI, and writes them, `sums.txt` and
`symbols/` to a new folder ([who can read it](#who-can-read-the-output); on
Windows add `--private-folder-checked`) outside `cases/`, `bundled_cases/`, `engine/` and
`saves/`, and outside every git folder. Keep the symbols: they are needed to read a crash report. `--compare`
refuses a build that does not hold the same id, version codes and case files as
the other store's. A store without a real ad provider that locks a case is
refused before anything is built.

### Who can read the output
The APKs, checksums and symbols of a build with private cases are for you alone,
from `--store` here and from `sign_release.py --private`.

- **macOS and Linux:** the script makes the `--out` folder `0700` and its files
  `0600`, whatever your umask. It refuses an existing `--out`, a
  parent that does not exist yet (make it first, `mkdir -p -m 700`), a symlink on the
  way (the system's own `/tmp` and `/var` of macOS are fine), a parent
  that others may write to (even your own: `chmod go-w` fixes it; a sticky one
  like `/tmp` is fine) or that belongs to another user, any git folder, and folders
  named Dropbox, OneDrive, Google Drive, iCloud Drive, Mobile Documents,
  CloudStorage, My Drive, Public or `/Users/Shared`. It **cannot recognise** a
  folder synced under another name, such as Desktop or Documents with iCloud:
  choose a folder that nothing syncs or shares.
- **Windows:** the script protects nothing and reads no access list. It stops
  unless you add `--private-folder-checked`, which states that you checked that
  only your account can read the folder `--out` goes into. In PowerShell, to make
  such a folder and look:

        New-Item -ItemType Directory FOLDER
        icacls FOLDER /inheritance:r /grant:r "${env:USERNAME}:(OI)(CI)F"
        icacls FOLDER

  The last command must list your account and no one else (no `Everyone`,
  `Users` or `Authenticated Users`). Administrators of the computer can still
  take access. Keep the folder out of OneDrive and other synced places.

Copies you make yourself, and what the build leaves in `engine/app/build/`, are
not covered: keep the private folder itself readable by you only
(`chmod 700` on macOS and Linux).

The APKs carry a throwaway signature. Each case must be recorded as below before
[release signing](release-signing.md#a-build-with-private-cases), which takes the
output folder and its `sums.txt`. It also wants every case but case 1 locked.
Nothing here publishes anything.

## Recording a version
Before a version reaches players, make its save set, then record it, committing
each step. In `engine/packages/engine`:

    dart run bin/save_set.dart ../../../cases/NAME ../../../saves

then in the private folder:

    python3 engine/tools/validator/published.py record cases/NAME

A recorded version never changes. Every later run replays all the sets in
`saves/` on the current cases, so a change that breaks an old save fails.

## Locking a case
`bundled_cases/access.json` ([ADR 0004](adr/0004-case-unlock.md)):
```json
{"access_version": 1, "locked": {"<case id>": "rewarded_ad"}}
```
No file, or an empty `locked`, locks nothing, so older checkouts work unchanged.
The script refuses a bad file, an id that is not bundled, another kind and
locking case 1. A private preview is a mock build, so its "ad" is a
stand-in screen with two buttons: watched to the end, or closed. A store flavor
may lock a case only if it has a real provider (`tool/check_access.py`): bazaar
and myket do.

## What the private side may rely on
| Item | Contract |
|---|---|
| Pinned commit | `engine.sha`. Everything below is as that commit defines it |
| Script | `python3 engine/tool/private_cases.py . [--apk]` (`--target-platform android-arm64` builds one ABI), or `--store` as above: exit 0 passed, 1 failed, 2 usage or IO problem |
| Schema | `schema/scenario.schema.json`, `schema_version` 0.1.0 |
| Engine range | Engine 0.1.2; each case declares `case.engine` `min` and `max_exclusive` |
| Validator | `validate.py --release <case folder>`: exit 0 clean (warnings allowed), 1 errors, 2 usage or IO problem |
| List package | Named `bundled_cases`, depended on by the app |

The script checks the data-only rule, the pin, that the public tree has no
change before or after except `app/pubspec_overrides.yaml` and
`app/pubspec.lock`, and that the lock changed only by the cases. It validates
each case, has the engine play every route and reach every ending, loads all
cases in the app and, with `--apk`, builds the mock APKs as private test builds:
their id `ir.gameone.game_app.mock.privatetest` and their name keep them apart
from the public mock app, so both can be installed at once. It applies the public
CI's checks: each at most 20,000,000 bytes to download, no store SDK,
the mock manifest (id, permissions, not debuggable), and
`tool/check_apk_native.py` (installed size, 16 KB alignment). Last,
`tool/check_apk_cases.py` requires the case package assets of each APK to be exactly
the files that case 1 and the private cases name, byte for byte.

Limits: of the app's tests only the loading test runs, because others expect one
case. There is no screen, golden or emulator run of a private case. The engine
play explores every state, so a very large case may exceed its limits.

## What never flows back
No case ids, names, titles, story text, media, screenshots, logs, lock files,
APKs, artifact names or failing test output: not in commits, branches, issues,
pull requests, review requests or agent reports here. Report only **pass or
fail**, with the public commit SHA. A change the engine needs is described and
tested with an invented example. Do not work on private cases in a clone you push
public code from; the public checkout in `engine/` is for building only.

## Updating the pin
1. Choose a commit on `main` whose public CI passed.
2. In the private repository, on a branch, put its full SHA in `engine.sha`.
3. Check whether the schema, engine version, template or contract above changed.
4. Merge only if the private run passes. To go back, restore the old SHA.

## Open decisions for the owner
- Create the private repository (a prerequisite of Phase 2).
- Who gets access: which agents, and whether the reviewer may read future
  stories. Give each the least access needed.
- Whether to enable the example workflow. It stays disabled until the
  repository and a budget are decided.
- Cost: GitHub Actions minutes for private repositories are limited on the free
  plan. Check [GitHub's billing page](https://docs.github.com/en/billing/concepts/product-billing/github-actions)
  before turning the workflow on; a run builds an APK. Running the script on a
  computer uses no minutes.
- Where large media is stored.
