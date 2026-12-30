# Private cases: template

Copy this folder to the root of the **private** repository. The layout, the
contract and the rules are in `docs/private-cases.md` of the public repository.

**Data only.** A case is `pubspec.yaml`, `case.json`, `locales/*.json` and media
under `assets/`: no code, plugins, other dependencies, symlinks or
`pubspec_overrides.yaml`. The script refuses anything else before running any
tool; the full list is in that document. An APK built here is a private preview,
never a release of paid content.

1. Leave `ci/cases.yml.example` where it is. The workflow stays disabled until
   the owner decides on the repository and the budget; only then move it to
   `.github/workflows/cases.yml`.
2. Put the full SHA of a public commit in `engine.sha` (the zeros are refused).
   To lock a case behind a rewarded ad, name it in `bundled_cases/access.json`:
   `{"access_version": 1, "locked": {"<case id>": "rewarded_ad"}}`. Case 1
   cannot be locked.
3. Put each case in `cases/<name>/` with a `pubspec.yaml` like `cases/example`,
   and list it in `bundled_cases/pubspec.yaml`. `cases/example` holds no case:
   replace it.

To run it on a computer, with Flutter and `tools/validator/requirements.txt`
installed:

```
git clone https://github.com/mojtabakhalilnejad/game-1 engine
git -C engine checkout "$(cat engine.sha)"
python3 engine/tool/private_cases.py .
```

With `--apk` it also builds a private test APK. Its id is
`ir.gameone.game_app.mock.privatetest` and its launcher label is «بازدید خصوصی»,
so it installs next to the public mock app and its saved game. It is signed with
the debug key of the computer that built it: an APK built on another computer
(or CI runner) cannot update it without removing it, and its saved game, first.

Before running it again, put the public checkout back:
`git -C engine checkout app/pubspec.lock`.
