# Private cases: template

Copy this folder to the root of the **private** repository. The layout, the
contract and the rules are in `docs/private-cases.md` of the public repository.

1. Move `ci/cases.yml.example` to `.github/workflows/cases.yml`.
2. Put the full SHA of a public commit in `engine.sha` (the zeros are refused).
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

Before running it again, put the public checkout back:
`git -C engine checkout app/pubspec.lock && rm engine/app/pubspec_overrides.yaml`.
