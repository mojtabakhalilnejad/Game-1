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
cases/<name>/                  pubspec.yaml, case.json, locales/, assets/
.github/workflows/cases.yml    from ci/cases.yml.example
engine/                        checkout of the public repository, not committed
```

## Data only
A private case adds data, never code or build settings. Before it starts any
tool, the script refuses:

- any `pubspec_overrides.yaml` on the private side. The script writes the one
  override itself, to `engine/app/`;
- in `bundled_cases/`, anything but `pubspec.yaml` and `access.json`; in the
  pubspec, any key but `name`, `description`, `publish_to`, `environment`,
  `dependencies` and `flutter` (exactly `assets: - access.json`, present if and
  only if the file is), and any dependencies but exactly case 1 (`../engine/scenarios/nilan-folio`) and one
  `../cases/<name>` for every folder in `cases/`;
- in `cases/`, anything but case folders (lower case letters, digits, `_`, `-`);
- in a case, any file but `pubspec.yaml`, `case.json`, `locales/*.json` and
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

The APK is a **private preview** for testing. It is never a release of paid
content: how cases are sold and delivered is not decided here.

## Locking a case
`bundled_cases/access.json` ([ADR 0004](adr/0004-case-unlock.md)):
```json
{"access_version": 1, "locked": {"<case id>": "rewarded_ad"}}
```
No file, or an empty `locked`, locks nothing, so older checkouts work unchanged.
The script refuses a bad file, an id that is not bundled, another kind and
locking case 1. A private preview is a mock build, so its "ad" is a
stand-in screen with two buttons: watched to the end, or closed. No store flavor can lock a case until it has a real
provider (`tool/check_access.py`).

## What the private side may rely on
| Item | Contract |
|---|---|
| Pinned commit | `engine.sha`. Everything below is as that commit defines it |
| Script | `python3 engine/tool/private_cases.py . [--apk]` (`--target-platform android-arm64` builds one ABI): exit 0 passed, 1 failed, 2 usage or IO problem |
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
