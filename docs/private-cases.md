# Private cases

Every case after case 1 lives in a private repository ([ADR 0002](adr/0002-public-repository.md)).
It builds and tests against this repository **unchanged**. Start from
[`tools/private-cases-template/`](../tools/private-cases-template/README.md).

**This repository's Actions logs and artifacts are public. Never build or test a
private case here:** not on a branch, not in a pull request, not in a fork.

## Layout
```
bundled_cases/pubspec.yaml     replaces packages/bundled_cases; lists case 1 and the private cases
pubspec_overrides.yaml         copied to engine/app/ to make that replacement
engine.sha                     the public commit, 40 characters
cases/<name>/                  pubspec.yaml, case.json, locales/, assets/
.github/workflows/cases.yml    from ci/cases.yml.example
engine/                        checkout of the public repository, not committed
```

## What the private side may rely on
| Item | Contract |
|---|---|
| Pinned commit | `engine.sha`. Everything below is as that commit defines it |
| Script | `python3 engine/tool/private_cases.py . [--apk]`: exit 0 passed, 1 failed, 2 usage or IO problem |
| Schema | `schema/scenario.schema.json`, `schema_version` 0.1.0 |
| Engine range | Engine 0.1.0; each case declares `case.engine` `min` and `max_exclusive` |
| Validator | `validate.py --release <case folder>`: exit 0 clean (warnings allowed), 1 errors, 2 usage or IO problem |
| List package | Named `bundled_cases`, depended on by the app |

The script checks the pin, that the public tree has no change before or after
except `app/pubspec_overrides.yaml` and `app/pubspec.lock`, and that the lock
changed only by path packages. It validates each case, has the engine play every
route and reach every ending, loads all cases in the app and, with `--apk`,
builds the mock APK and checks it for store SDKs.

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
- Cost: GitHub Actions minutes for private repositories are limited on the free
  plan. Check [GitHub's billing page](https://docs.github.com/en/billing/concepts/product-billing/github-actions)
  before turning the workflow on; a run builds an APK. Running the script on a
  computer uses no minutes.
- Where large media is stored.
